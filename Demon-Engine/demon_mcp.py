"""
DEMON Phase 5: Model Context Protocol (MCP) Server (stdio JSON-RPC 2.0).

Strumenti esposti (gli unici registrati in `tools/list`):
1. demon_pipeline: pipeline unificata DemonGateway (intento, reflex cache, consensus web,
   safe dispatch). Ogni esecuzione reale passa da `demon_safe_actuator` (allowlist + gate).
2. demon_raw_collapse: valuta e collassa un elenco di ipotesi con penalità antipattern
   (punteggio euristico, non un controllo di sicurezza).

Protocollo: `initialize`, `ping`, `tools/list`, `tools/call`; le notifiche (senza `id`) non
ricevono risposta; metodi sconosciuti -> -32601; JSON malformato -> -32700 con id null;
parametri non validi -> -32602 con l'id della richiesta.
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from demon_gateway import DemonGateway  # noqa: E402
from demon_engine import DemonEngine, DemonHypothesis  # noqa: E402

MAX_COMMAND_CHARS = 4000
MAX_HYPOTHESES = 256
MAX_TEXT_CHARS = 500
MAX_SET_ITEMS = 64

TOOLS = [
    {
        "name": "demon_pipeline",
        "description": "Esegue la pipeline unificata DEMON (Intento, Reflex Cache, Live Consensus o Safe Dispatcher).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Comando vocale o testuale dell'utente",
                            "maxLength": MAX_COMMAND_CHARS},
            },
            "required": ["command"],
        },
    },
    {
        "name": "demon_raw_collapse",
        "description": "Esegue l'equazione di interferenza ondulatoria su un elenco di ipotesi.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario_name": {"type": "string", "maxLength": MAX_TEXT_CHARS},
                "hypotheses": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": MAX_HYPOTHESES,
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "name": {"type": "string"},
                            "content": {"type": "string"},
                            "amplitude": {"type": "number"},
                            "antipatterns": {"type": "array", "items": {"type": "string"}},
                            "invariants": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["id", "name"],
                    },
                },
            },
            "required": ["scenario_name", "hypotheses"],
        },
    },
]


class InvalidParams(ValueError):
    """Parametri della richiesta non validi (JSON-RPC -32602)."""


def create_mcp_response(msg_id, result=None, error=None):
    resp = {"jsonrpc": "2.0", "id": msg_id}
    if error:
        resp["error"] = error
    else:
        resp["result"] = result
    return resp


def _text(value, field, required=True, max_len=MAX_TEXT_CHARS):
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise InvalidParams(f"'{field}' deve essere una stringa non vuota.")
    if len(value) > max_len:
        raise InvalidParams(f"'{field}' supera {max_len} caratteri.")
    return value


def _string_set(value, field):
    if value is None:
        return set()
    if not isinstance(value, list) or len(value) > MAX_SET_ITEMS:
        raise InvalidParams(f"'{field}' deve essere una lista di al massimo {MAX_SET_ITEMS} stringhe.")
    return {_text(v, field) for v in value}


def parse_hypotheses(raw):
    """Valida rigorosamente le ipotesi: tipi, lunghezze, ampiezza finita (niente NaN/Inf/bool)."""
    if not isinstance(raw, list) or not raw:
        raise InvalidParams("'hypotheses' deve essere una lista non vuota.")
    if len(raw) > MAX_HYPOTHESES:
        raise InvalidParams(f"'hypotheses' supera {MAX_HYPOTHESES} elementi.")
    hyps, seen = [], set()
    for idx, h in enumerate(raw):
        if not isinstance(h, dict):
            raise InvalidParams(f"hypotheses[{idx}] deve essere un oggetto.")
        hid = _text(h.get("id"), f"hypotheses[{idx}].id")
        if hid in seen:
            raise InvalidParams(f"hypotheses[{idx}].id duplicato: {hid!r}.")
        seen.add(hid)
        name = _text(h.get("name"), f"hypotheses[{idx}].name")
        amplitude = h.get("amplitude", 1.0)
        if isinstance(amplitude, bool) or not isinstance(amplitude, (int, float)) or not math.isfinite(amplitude):
            raise InvalidParams(f"hypotheses[{idx}].amplitude deve essere un numero finito.")
        hyps.append(DemonHypothesis(
            id=hid,
            name=name,
            content=_text(h.get("content"), f"hypotheses[{idx}].content", required=False) or name,
            amplitude=float(amplitude),
            antipatterns=_string_set(h.get("antipatterns"), f"hypotheses[{idx}].antipatterns"),
            invariants=_string_set(h.get("invariants"), f"hypotheses[{idx}].invariants"),
        ))
    return hyps


def handle_request(request, gateway, engine):
    """Risposta JSON-RPC per una richiesta già decodificata; None per le notifiche."""
    if not isinstance(request, dict):
        return create_mcp_response(None, error={"code": -32600, "message": "Invalid Request"})
    msg_id = request.get("id")
    is_notification = "id" not in request
    method = request.get("method")
    params = request.get("params", {})
    if params is None:
        params = {}

    try:
        if not isinstance(method, str) or not isinstance(params, dict):
            raise InvalidParams("'method' deve essere una stringa e 'params' un oggetto.")
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "demon-engine-mcp", "version": "2.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            tool_name = params.get("name")
            tool_args = params.get("arguments", {})
            if tool_args is None:
                tool_args = {}
            if not isinstance(tool_args, dict):
                raise InvalidParams("'arguments' deve essere un oggetto.")
            if tool_name == "demon_pipeline":
                cmd = _text(tool_args.get("command"), "command", max_len=MAX_COMMAND_CHARS)
                payload = gateway.route_command(cmd)
            elif tool_name == "demon_raw_collapse":
                scenario = _text(tool_args.get("scenario_name"), "scenario_name")
                res = engine.collapse(scenario, parse_hypotheses(tool_args.get("hypotheses")))
                payload = {"winner_id": res.eigenstate.id, "winner_name": res.eigenstate.name,
                           "coherence_percentage": res.coherence_percentage,
                           "latency_ms": res.execution_time_ms}
            else:
                if is_notification:
                    return None
                return create_mcp_response(msg_id, error={"code": -32602, "message": f"Unknown tool: {tool_name!r}"})
            result = {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2, default=str)}]}
        else:
            if is_notification:
                return None
            return create_mcp_response(msg_id, error={"code": -32601, "message": f"Method not found: {method!r}"})
    except InvalidParams as exc:
        return None if is_notification else create_mcp_response(
            msg_id, error={"code": -32602, "message": f"Invalid params: {exc}"})
    except Exception as exc:  # noqa: BLE001 - mai crash del server, mai dettagli interni oltre al tipo
        return None if is_notification else create_mcp_response(
            msg_id, error={"code": -32603, "message": f"Internal error: {type(exc).__name__}"})
    return None if is_notification else create_mcp_response(msg_id, result)


def main():
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    gateway = DemonGateway()
    engine = DemonEngine()

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            response = create_mcp_response(None, error={"code": -32700, "message": "Parse error"})
        else:
            response = handle_request(request, gateway, engine)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
