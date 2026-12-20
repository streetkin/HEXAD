"""
P1 audit — protocollo del server MCP standalone `demon_mcp.py`: docstring allineata ai tool reali,
validazione di `hypotheses` (NaN/Inf/tipi errati), `id` corretto negli errori, `ping`,
notifiche senza risposta e metodi sconosciuti.
"""

import json
import os
import subprocess
import sys

import pytest

DEMON_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(DEMON_DIR, "demon_mcp.py")
sys.path.insert(0, DEMON_DIR)

import demon_mcp  # noqa: E402


def _rpc(lines):
    raw = "\n".join(l if isinstance(l, str) else json.dumps(l) for l in lines) + "\n"
    proc = subprocess.run([sys.executable, "-B", SERVER], input=raw, capture_output=True, text=True,
                          encoding="utf-8", timeout=60, cwd=DEMON_DIR)
    return [json.loads(l) for l in proc.stdout.splitlines() if l.strip().startswith("{")]


def _collapse(hyps, msg_id=7):
    return {"jsonrpc": "2.0", "id": msg_id, "method": "tools/call",
            "params": {"name": "demon_raw_collapse", "arguments": {"scenario_name": "s", "hypotheses": hyps}}}


def test_docstring_lists_only_registered_tools():
    names = {t["name"] for t in demon_mcp.TOOLS}
    assert names == {"demon_pipeline", "demon_raw_collapse"}
    doc = demon_mcp.__doc__
    for name in names:
        assert name in doc
    for ghost in ("demon_collapse:", "demon_reflex_lookup", "demon_safe_dispatch", "demon_web_consensus:"):
        assert ghost not in doc


def test_ping_notifications_and_unknown_methods():
    out = _rpc([
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": "abc", "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
        "{not json",
    ])
    assert out[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert out[1]["id"] == "abc" and out[1]["error"]["code"] == -32601
    assert out[2]["id"] == 3 and out[2]["error"]["code"] == -32602
    assert out[3]["id"] is None and out[3]["error"]["code"] == -32700
    assert len(out) == 4  # la notifica non riceve risposta


@pytest.mark.parametrize("hyps", [
    [{"id": "a", "name": "A", "amplitude": "NaN"}],
    [{"id": "a", "name": "A", "amplitude": True}],
    [{"id": "a", "name": "A", "amplitude": 1e999}],
    [{"id": 5, "name": "A"}],
    [{"id": "a"}],
    ["non un oggetto"],
    [],
    [{"id": "a", "name": "A", "antipatterns": "rm -rf"}],
    [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}],
    [{"id": str(i), "name": "x"} for i in range(demon_mcp.MAX_HYPOTHESES + 1)],
])
def test_invalid_hypotheses_rejected_with_request_id(hyps):
    out = _rpc([_collapse(hyps, msg_id=42)])
    assert out[0]["id"] == 42
    assert out[0]["error"]["code"] == -32602


def test_nan_literal_in_json_is_rejected():
    raw = ('{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"demon_raw_collapse",'
           '"arguments":{"scenario_name":"s","hypotheses":[{"id":"a","name":"A","amplitude":NaN}]}}}')
    out = _rpc([raw])
    assert out[0]["id"] == 9 and out[0]["error"]["code"] == -32602


def test_valid_collapse_returns_winner():
    out = _rpc([_collapse([
        {"id": "safe", "name": "Safe", "amplitude": 1.0, "invariants": ["idempotent"]},
        {"id": "risky", "name": "Risky", "amplitude": 0.5, "antipatterns": ["shell=True"]},
    ])])
    payload = json.loads(out[0]["result"]["content"][0]["text"])
    assert out[0]["id"] == 7
    assert payload["winner_id"] in {"safe", "risky"}


def test_pipeline_rejects_non_string_command():
    out = _rpc([{"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                 "params": {"name": "demon_pipeline", "arguments": {"command": ["rm", "-rf"]}}}])
    assert out[0]["id"] == 11 and out[0]["error"]["code"] == -32602
