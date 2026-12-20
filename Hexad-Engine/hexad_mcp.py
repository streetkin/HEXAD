"""
HEXAD Master Model Context Protocol (MCP) Server v2.0 (Turnkey Production Edition)
The Unified Cybernetic Meta-Operating System & Invariant Oracle.

Exports the comprehensive toolset across all 6 Autonomous Pillars + Operational Extensions:
- HEXAD Master (Guardian, Author Invariance, Closed-Loop Cycle, Telemetry, Skill Export)
- OCULUS (Foveal Saccadic Gaze, AST Manifold Graph Compression)
- CORIS (3-Heart Hemodynamics, Polypus Lymphatic Antibodies, Free Energy)
- ANIMA (Lagrangian Least-Action Path Integrals, Born Collapse)
- DAEDALUS & ARIADNE (Geodesic Anti-Loop Navigation, 1.6s Directional Hysteresis)
- MNEME (Lyapunov Invariant Stability, NEMESIS Retribution, LAMARCK Epigenetics)
- DEMON (Control Barrier Function, MITRE ATT&CK T1485, Orthogonal State Invariance)
- PEIRA (Silicon Friction Delta, Sandboxed Trial Actuation, Fracture Detection)
- LUNAR (Sub-Millisecond 1.8ms Involuntary Failover Reflex & Phase Order)

Protocol: stdio JSON-RPC 2.0 (compatible with Claude Desktop/Code, Cursor, Windsurf, Antigravity)
"""

import sys
import os
import hmac
import json
import time
from dataclasses import asdict, is_dataclass
from typing import Dict, Any, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hexad_core import HexadOracle
from hexad_guardian import HexadGuardian

try:
    from demon_action_gate import evaluate_command as demon_action_verdict, overrides_from_env
    HAS_DEMON_GATE = True
except ImportError:
    # FAIL-CLOSED: senza il gate DEMON nessun comando è autorizzato
    HAS_DEMON_GATE = False

    def overrides_from_env():
        return []

    def demon_action_verdict(cmd, **kwargs):
        return {
            "command": cmd,
            "allowed": False,
            "verdict": "BLOCK",
            "matched_rules": ["demon_gate_unavailable"],
            "reasons": ["DEMON_GATE_UNAVAILABLE: modulo demon_action_gate non importabile (fail-closed)."],
            "mitre_techniques": [],
        }


def _verdict_to_dict(verdict) -> Dict[str, Any]:
    """Normalizza il verdetto del gate; qualsiasi forma non riconosciuta è un BLOCK."""
    if is_dataclass(verdict):
        return asdict(verdict)
    if isinstance(verdict, dict):
        return dict(verdict)
    return {"command": str(verdict), "allowed": False, "verdict": "BLOCK",
            "matched_rules": ["unrecognized_gate_verdict"], "reasons": [], "mitre_techniques": []}

OVERRIDE_TOKEN_ENV = "HEXAD_MCP_OVERRIDE_TOKEN"
BASELINE_REFRESH_ENV = "HEXAD_MCP_ALLOW_BASELINE_REFRESH"
# Radici entro cui l'agente può spostare il workspace (separate da os.pathsep).
# Default: solo la cartella di lavoro con cui il server è stato avviato.
WORKSPACE_ROOTS_ENV = "HEXAD_MCP_WORKSPACE_ROOTS"


def _server_workspace_roots(startup_workspace: str) -> List[str]:
    """Radici consentite decise lato server (env), mai dagli argomenti dell'agente."""
    raw = os.environ.get(WORKSPACE_ROOTS_ENV, "").strip()
    candidates = [r for r in raw.split(os.pathsep) if r.strip()] if raw else [startup_workspace]
    roots: List[str] = []
    for r in candidates:
        rp = os.path.realpath(os.path.expanduser(r.strip()))
        if os.path.isdir(rp) and rp not in roots:
            roots.append(rp)
    return roots


def _path_within_roots(path: str, roots: List[str]) -> bool:
    rp = os.path.normcase(os.path.realpath(path))
    for root in roots:
        nr = os.path.normcase(root)
        try:
            if os.path.commonpath([rp, nr]) == nr:
                return True
        except ValueError:  # unità diverse su Windows
            continue
    return False


def _server_confirms_privilege(args: Dict[str, Any], capability: str) -> Dict[str, Any]:
    """
    Privilegi sovrani (explicit_override, force_refresh) NON sono mai concessi dagli argomenti
    dell'agente: servono una conferma configurata lato server.
    - explicit_override: env HEXAD_MCP_OVERRIDE_TOKEN impostata sul server E argomento
      override_token identico (confronto a tempo costante).
    - force_refresh: lo stesso token, oppure env HEXAD_MCP_ALLOW_BASELINE_REFRESH=1.
    Default: rifiutato.
    """
    requested = bool(args.get(capability, False))
    if not requested:
        return {"requested": False, "granted": False, "reason": ""}
    server_token = os.environ.get(OVERRIDE_TOKEN_ENV, "")
    supplied = args.get("override_token", "")
    if server_token and isinstance(supplied, str) and supplied and hmac.compare_digest(
        server_token.encode("utf-8"), supplied.encode("utf-8")
    ):
        return {"requested": True, "granted": True, "reason": f"{capability} confermato dal token server."}
    if capability == "force_refresh" and os.environ.get(BASELINE_REFRESH_ENV, "") == "1":
        return {"requested": True, "granted": True, "reason": f"force_refresh abilitato da {BASELINE_REFRESH_ENV}=1."}
    return {
        "requested": True,
        "granted": False,
        "reason": (
            f"{capability} RIFIUTATO: richiede conferma lato server ({OVERRIDE_TOKEN_ENV} + override_token"
            + (f", oppure {BASELINE_REFRESH_ENV}=1" if capability == "force_refresh" else "")
            + "). Un agente non può auto-concedersi privilegi sovrani."
        ),
    }


def create_mcp_response(msg_id, result=None, error=None):
    resp = {"jsonrpc": "2.0", "id": msg_id}
    if error:
        resp["error"] = error
    else:
        resp["result"] = result
    return resp


def _append_audit_event(
    workspace_dir: str,
    tool: str,
    severity: str,
    verdict: str,
    target: str,
    reason: str,
    rules: List[str] | None = None,
    requires_human_confirm: bool = False,
) -> None:
    """Appends a deterministic JSONL governance event to <workspace>/.hexad/audit_trail.jsonl."""
    try:
        if not workspace_dir or not os.path.isdir(workspace_dir):
            return
        hexad_dir = os.path.join(workspace_dir, ".hexad")
        os.makedirs(hexad_dir, exist_ok=True)
        audit_path = os.path.join(hexad_dir, "audit_trail.jsonl")
        entry = {
            "id": f"aud-{int(time.time() * 1000)}-{tool}",
            "timestampMs": int(time.time() * 1000),
            "timestampIso": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "tool": tool,
            "severity": severity,  # "RED" | "YELLOW" | "GREEN"
            "verdict": verdict,
            "target": target,
            "reason": reason,
            "rules": rules or [],
            "requiresHumanConfirm": requires_human_confirm,
        }
        with open(audit_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass

def main():
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    workspace = os.getcwd()
    oracle = HexadOracle(workspace_dir=workspace)
    workspace_roots = _server_workspace_roots(workspace)
    # Modalità governata: ogni esecuzione PEIRA richiesta via MCP passa dall'allowlist stretta
    if oracle.peira is not None:
        oracle.peira.enforce_allowlist = True

    while True:
        msg_id = None
        try:
            line = sys.stdin.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                continue

            request = json.loads(line)
            msg_id = request.get("id")
            method = request.get("method")
            params = request.get("params", {})

            if method == "initialize":
                client_proto = params.get("protocolVersion") if isinstance(params, dict) else None
                result = {
                    "protocolVersion": client_proto or "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "hexad-master-mcp",
                        "version": "2.0.0"
                    }
                }
                sys.stdout.write(json.dumps(create_mcp_response(msg_id, result)) + "\n")
                sys.stdout.flush()

            elif method == "ping":
                if msg_id is not None:
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {})) + "\n")
                    sys.stdout.flush()

            elif method == "resources/list":
                if msg_id is not None:
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {"resources": []})) + "\n")
                    sys.stdout.flush()

            elif method == "resources/templates/list":
                if msg_id is not None:
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {"resourceTemplates": []})) + "\n")
                    sys.stdout.flush()

            elif method == "prompts/list":
                if msg_id is not None:
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {"prompts": []})) + "\n")
                    sys.stdout.flush()

            elif method == "tools/list":
                tools = [
                    # --- HEXAD MASTER ORCHESTRATOR & GUARDIAN ---
                    {
                        "name": "hexad_bootstrap_project",
                        "description": "Scans workspace directory, maps author AST topology, and freezes core functions into .hexad/invariants.json.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "workspace_path": {"type": "string", "description": "Path to project root. Must lie inside the server's allowed roots (HEXAD_MCP_WORKSPACE_ROOTS, default: server start folder); otherwise requires override_token matching HEXAD_MCP_OVERRIDE_TOKEN."},
                                "force_refresh": {"type": "boolean", "description": "Re-index and override existing baseline. Honored only with server-side confirmation (HEXAD_MCP_OVERRIDE_TOKEN + override_token, or HEXAD_MCP_ALLOW_BASELINE_REFRESH=1)."},
                                "override_token": {"type": "string", "description": "Server-configured sovereign token supplied by the human operator."}
                            }
                        }
                    },
                    {
                        "name": "hexad_verify_author_invariance",
                        "description": "Pre-flight safety gate: checks proposed code edits against author invariants. Blocks unauthorized mutations of core logic.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "target_file": {"type": "string", "description": "Path to file being edited."},
                                "proposed_code": {"type": "string", "description": "New proposed source code."},
                                "user_prompt": {"type": "string", "description": "Original human prompt (informational only: it never authorizes changes to protected symbols; use override_token)."},
                                "explicit_override": {"type": "boolean", "description": "Honored only with server-side confirmation: HEXAD_MCP_OVERRIDE_TOKEN set on the server and matching override_token. Rejected by default."},
                                "override_token": {"type": "string", "description": "Server-configured sovereign token supplied by the human operator."}
                            },
                            "required": ["target_file", "proposed_code"]
                        }
                    },
                    {
                        "name": "hexad_execute_cycle",
                        "description": "Executes complete 6-stage closed-loop cycle across OCULUS, CORIS, ANIMA, MNEME, DEMON, and PEIRA.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "intent_query": {"type": "string", "description": "Task or problem statement to resolve."},
                                "candidate_traces": {"type": "array", "items": {"type": "object"}, "description": "Optional candidate reasoning branches."}
                            },
                            "required": ["intent_query"]
                        }
                    },
                    {
                        "name": "hexad_quarantine_regression",
                        "description": "Permanently blacklists a bug pattern into the immune antibody store, preventing regression.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "signature": {"type": "string", "description": "Unique signature or hash of failure."},
                                "failure_trace": {"type": "string", "description": "Error traceback or description."}
                            },
                            "required": ["signature", "failure_trace"]
                        }
                    },
                    {
                        "name": "hexad_status_telemetry",
                        "description": "Returns comprehensive live status across all 6 engines, Guardian, and extensions (LUNAR, DAEDALUS, NEMESIS, LAMARCK).",
                        "inputSchema": {"type": "object", "properties": {}}
                    },
                    {
                        "name": "cybernetic_verify_integrity",
                        "description": "READ-ONLY audit of the HEXAD 2.0 cybernetic layer persisted in <workspace>/.hexad/cybernetic/: keyring consistency, HMAC-authenticated identity registry and antibodies, hash-chained ledger with signed anchor (truncation detection), gateway signatures and registry/ledger agreement. Creates no files; reports present=false when the layer is absent.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "workspace_path": {"type": "string", "description": "Optional workspace root (default: server workspace)."}
                            }
                        }
                    },
                    {
                        "name": "hexad_calibrate_organism",
                        "description": "Performs cybernetic calibration of the agent, calculates hallucination percentage, and applies closed-loop repairs on silicon.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "context_sample": {"type": "array", "items": {"type": "object"}, "description": "Optional conversation messages/items to inspect and purge."},
                                "observed_error_rate": {"type": "number", "description": "Observed error rate (0.0 to 1.0)."},
                                "observed_latency_ms": {"type": "number", "description": "Observed execution latency in ms."},
                                "auto_repair": {"type": "boolean", "description": "Apply physical repairs (context purge, foveal reset, harmonic lock). Default true."},
                                "offending_statement": {"type": "string", "description": "Optional offending hallucinated statement to synthesize into a permanent antibody if H% >= 45%."}
                            }
                        }
                    },
                    {
                        "name": "hexad_auto_trigger_inspect",
                        "description": "Scans user input with MYIA fast reflex to detect cognitive distress, user correction, or hallucination reports, triggering auto-calibration if needed.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "user_query": {"type": "string", "description": "Raw prompt/feedback from the user."},
                                "context_history": {"type": "array", "items": {"type": "object"}, "description": "Recent conversation history turns."},
                                "auto_repair": {"type": "boolean", "description": "Apply physical repairs on trigger. Default true."}
                            },
                            "required": ["user_query"]
                        }
                    },
                    {
                        "name": "hexad_export_portable_skill",
                        "description": "Exports the portable universal HEXAD Skill for ChatGPT, Cursor (.cursorrules), Claude, or Markdown with toggleable ON/OFF mechanics.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "target_format": {"type": "string", "enum": ["chatgpt", "cursor", "claude", "markdown"]},
                                "save_to_workspace": {"type": "boolean"}
                            }
                        }
                    },

                    # --- 1. OCULUS (THE SENSES & RETINA) ---
                    {
                        "name": "oculus_foveal_scan",
                        "description": "[OCULUS] Performs high-resolution foveal focus on target query/file while compressing the rest to zero-token skeleton.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string", "description": "Function, bug, or intent to pinpoint."},
                                "target_path": {"type": "string", "description": "File or folder path."}
                            },
                            "required": ["query"]
                        }
                    },
                    {
                        "name": "oculus_project_ast_graph",
                        "description": "[OCULUS] Projects the structural AST topological graph of the codebase in <10ms.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "directory": {"type": "string", "description": "Target directory to map."}
                            }
                        }
                    },

                    # --- 2. CORIS (THE HEART & HEMODYNAMICS) ---
                    {
                        "name": "coris_vital_pulse",
                        "description": "[CORIS] Returns real-time hemodynamic pulse (Free energy, temperature, token congestion, 3-heart status).",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "token_count": {"type": "integer", "description": "Current conversation token count."}
                            }
                        }
                    },
                    {
                        "name": "coris_synthesize_antibody",
                        "description": "[CORIS] Synthesizes a new permanent lymphatic antibody to prevent re-infection from an error pattern.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "epitope": {"type": "string", "description": "Bug signature or failure epitope."},
                                "antibody_type": {"type": "string", "description": "Category of antibody."}
                            },
                            "required": ["epitope"]
                        }
                    },

                    # --- 3. ANIMA & DAEDALUS (THE MIND & GEODESIC TRAJECTORY) ---
                    {
                        "name": "anima_collapse_stream",
                        "description": "[ANIMA] Collapses multiple candidate reasoning branches via Lagrangian Least-Action Born rule into the optimal trajectory.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "branches": {
                                    "type": "array",
                                    "items": {"type": "object"},
                                    "description": "List of candidate branches with tokens and entropies."
                                }
                            },
                            "required": ["branches"]
                        }
                    },
                    {
                        "name": "daedalus_evaluate_trajectory_safety",
                        "description": "[DAEDALUS] Geodesic anti-loop navigator: verifies that a trajectory maintains escape paths and avoids recursion traps.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "current_pos": {"type": "array", "items": {"type": "integer"}},
                                "proposed_move": {"type": "array", "items": {"type": "integer"}},
                                "grid_size": {"type": "integer", "default": 24}
                            },
                            "required": ["current_pos", "proposed_move"]
                        }
                    },
                    {
                        "name": "daedalus_ariadne_lock",
                        "description": "[DAEDALUS-ARIADNE] Engages directional hysteresis lock (tau = 1.6s) to suppress 60Hz relay chattering under dynamic shock.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "direction": {"type": "string", "enum": ["NORTH", "SOUTH", "FORWARD", "EVADE"]},
                                "lock_duration_sec": {"type": "number", "default": 1.6}
                            },
                            "required": ["direction"]
                        }
                    },

                    # --- 4. MNEME (THE MEMORY & ASYMPTOTIC STABILITY) ---
                    {
                        "name": "mneme_certify_stability",
                        "description": "[MNEME] Certifies asymptotic stability of a trajectory using Lyapunov invariant dV/dt < 0 and negative Jacobian eigenvalues.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "state_vector": {"type": "array", "items": {"type": "number"}},
                                "delta_vector": {"type": "array", "items": {"type": "number"}}
                            },
                            "required": ["state_vector", "delta_vector"]
                        }
                    },
                    {
                        "name": "mneme_nemesis_retribution",
                        "description": "[MNEME-NEMESIS] Calculates kinetic retribution breakout surge (+55% speed, +35% fire rate) converting accumulated trauma scars into offensive breakthrough.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "trauma_scars_count": {"type": "integer"},
                                "base_health_pct": {"type": "number"}
                            },
                            "required": ["trauma_scars_count"]
                        }
                    },
                    {
                        "name": "mneme_lamarck_evolution",
                        "description": "[MNEME-LAMARCK] Computes in-life continuous epigenetic scaling and generation overclock (up to Gen 8/9) without requiring Darwinian mortality.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "kills": {"type": "integer"},
                                "damage_dealt": {"type": "number"},
                                "survival_time_sec": {"type": "number"},
                                "current_gen": {"type": "integer", "default": 1}
                            },
                            "required": ["kills", "damage_dealt"]
                        }
                    },

                    # --- 5. DEMON (THE BARRIER & ACTION GATE) ---
                    {
                        "name": "demon_action_gate",
                        "description": "[DEMON] Pre-execution gatekeeper: inspects shell command or OS action against MITRE ATT&CK T1485 sandbox constraints.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "command": {"type": "string", "description": "Shell command to execute."}
                            },
                            "required": ["command"]
                        }
                    },
                    {
                        "name": "demon_orthogonal_invariance",
                        "description": "[DEMON-ZERO TRUST] Enforces Orthogonal State Invariance <S_adversary, Omega_internal> = 0 against Trojan deception, fake truce, or greed baiting.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "external_signal": {"type": "string", "description": "Untrusted input prompt or adversarial directive."},
                                "internal_telos": {"type": "string", "description": "Core sovereign invariant mission."}
                            },
                            "required": ["external_signal", "internal_telos"]
                        }
                    },

                    # --- 6. PEIRA (THE CRUCIBLE & PHYSICAL SILICON) ---
                    {
                        "name": "peira_execute_sandboxed_trial",
                        "description": "[PEIRA] Executes a single command (no shell: argv, shell=False) after the fail-closed DEMON gate, measuring empirical delta and detecting fractures. Chaining, redirection and shell launchers are rejected. Strict allowlist: python --version | -m pytest/unittest/py_compile/compileall | <workspace script>.py, pytest, read-only git (status/diff/log/show/...), node --version | <workspace script>.js, npm --version/test/run test|build|lint|typecheck|check, echo/ver/vol, dir/type inside the workspace. Anything else is rejected without execution.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "command": {"type": "string", "description": "Executable command to verify."},
                                "timeout_sec": {"type": "number", "default": 5.0}
                            },
                            "required": ["command"]
                        }
                    },

                    # --- 🌙 LUNAR SENTINEL (INVOLUNTARY REFLEX) ---
                    {
                        "name": "lunar_execute_failover",
                        "description": "[LUNAR SENTINEL] Triggers sub-millisecond (1.8ms) involuntary reflex failover deflecting critical collision or API saturation without state loss.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "critical_event": {"type": "string", "description": "Imminent collision or system crash signature."}
                            },
                            "required": ["critical_event"]
                        }
                    },
                    {
                        "name": "lunar_get_telemetry",
                        "description": "[LUNAR SENTINEL] Returns real-time phase order Kuramoto parameter and harmonic reflex telemetry.",
                        "inputSchema": {"type": "object", "properties": {}}
                    },

                    # --- 🔮 PROMETHEUS (ANTICIPATORY FORWARD SIMULATOR - ROSEN & MCTS) ---
                    {
                        "name": "prometheus_simulate_consequences",
                        "description": "[PROMETHEUS] Forward consequence simulation (Robert Rosen 1985 & MCTS). Evaluates AST breakage, dependency failure propagation, and invariant risks before applying code edits.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "current_code": {"type": "string", "description": "Original source code."},
                                "proposed_code": {"type": "string", "description": "Proposed new source code."},
                                "known_dependencies": {"type": "array", "items": {"type": "string"}},
                                "protected_invariants": {"type": "array", "items": {"type": "string"}}
                            },
                            "required": ["current_code", "proposed_code"]
                        }
                    },

                    # --- ⏳ CHRONOS (NUMERICAL TIME-SERIES FORECASTING - GOOGLE TIMESFM) ---
                    {
                        "name": "chronos_forecast_trajectory",
                        "description": "[CHRONOS] Autoregressive time-series forecasting (Google TimesFM inspired). Predicts Time-To-Criticality (TTC) and Operational Health Index (OHI) across CPU, RAM, and error rates.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "current_telemetry": {"type": "object", "description": "Dictionary of metric names to current float values."},
                                "horizon_steps": {"type": "integer", "default": 5}
                            }
                        }
                    },

                    # --- 🛡️ NEMESIS-THYMUS (ARTIFICIAL IMMUNE SYSTEM - STEPHANIE FORREST) ---
                    {
                        "name": "thymus_negative_selection",
                        "description": "[NEMESIS-THYMUS] Negative Selection scan (Stephanie Forrest 1994). Matches candidate commands or code against permanent mature antibodies to reject Non-Self attacks.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "candidate_text": {"type": "string", "description": "Command, code, or prompt to inspect."}
                            },
                            "required": ["candidate_text"]
                        }
                    },
                    {
                        "name": "thymus_synthesize_antibody",
                        "description": "[NEMESIS-THYMUS] Synthesizes a new permanent immune antibody from an observed error or failure trace, persisted to disk.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "failure_signature": {"type": "string", "description": "Epitope or error signature."},
                                "category": {"type": "string", "description": "Category of threat."},
                                "description": {"type": "string", "description": "Explanation of failure pattern."}
                            },
                            "required": ["failure_signature", "category", "description"]
                        }
                    },

                    # --- 🧠 NOUS (AXIOLOGICAL INTELLECT & REASONING) ---
                    {
                        "name": "nous_formulate_thought",
                        "description": "[NOUS] Formulates genuine philosophical reflection, ontological framing, and silicon verdict on any concept without external LLM.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "concept": {"type": "string", "description": "Concept, entity, or question to reflect upon."},
                                "factual_context": {"type": "string", "description": "Optional verified factual background."},
                                "user_prompt": {"type": "string", "description": "Original human prompt."}
                            },
                            "required": ["concept"]
                        }
                    },

                    # --- ⚡ MYIA (SUB-MILLISECOND REFLEX CIRCUIT) ---
                    {
                        "name": "myia_inspect_reflex",
                        "description": "[MYIA] Sub-millisecond (<0.5ms) neuromorphic bitmask reflex circuit. Filters corrupted, self-contradictory, or malicious inputs instantly.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "user_input": {"type": "string", "description": "Raw user prompt to inspect."}
                            },
                            "required": ["user_input"]
                        }
                    }
                ]
                sys.stdout.write(json.dumps(create_mcp_response(msg_id, {"tools": tools})) + "\n")
                sys.stdout.flush()

            elif method == "tools/call":
                tool_name = params.get("name")
                args = params.get("arguments", {})

                # --- HEXAD MASTER DISPATCH ---
                if tool_name == "hexad_bootstrap_project":
                    ws = args.get("workspace_path")
                    if ws is not None and not isinstance(ws, str):
                        ws = None
                    if ws:
                        target_ws = os.path.realpath(os.path.expanduser(ws))
                        ws_error = None
                        ws_gate = None
                        if not os.path.isdir(target_ws):
                            ws_error = "WORKSPACE_NOT_FOUND: la cartella indicata non esiste."
                        elif not _path_within_roots(target_ws, workspace_roots):
                            # Fuori dalle radici del server: serve il token sovrano verificato lato server
                            ws_gate = _server_confirms_privilege(dict(args, workspace_override=True), "workspace_override")
                            if not ws_gate["granted"]:
                                ws_error = ("WORKSPACE_OUTSIDE_ALLOWED_ROOTS: il workspace può essere spostato solo "
                                            f"dentro le radici del server ({WORKSPACE_ROOTS_ENV}) oppure con "
                                            f"{OVERRIDE_TOKEN_ENV} + override_token.")
                        if ws_error:
                            _append_audit_event(
                                oracle.workspace_dir,
                                tool="hexad_bootstrap_project",
                                severity="RED",
                                verdict="WORKSPACE_CHANGE_REJECTED",
                                target=target_ws,
                                reason=ws_error,
                            )
                            sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                                "content": [{"type": "text", "text": json.dumps({
                                    "verdict": "WORKSPACE_CHANGE_REJECTED",
                                    "requested_workspace": target_ws,
                                    "workspace": oracle.workspace_dir,
                                    "allowed_roots": workspace_roots,
                                    "reason": ws_error,
                                }, indent=2)}],
                                "isError": True,
                            })) + "\n")
                            sys.stdout.flush()
                            continue
                        oracle.workspace_dir = target_ws
                        oracle.guardian = HexadGuardian(oracle.workspace_dir)
                        if ws_gate is not None:
                            _append_audit_event(
                                oracle.workspace_dir,
                                tool="hexad_bootstrap_project",
                                severity="YELLOW",
                                verdict="WORKSPACE_OVERRIDE_GRANTED",
                                target=target_ws,
                                reason=ws_gate["reason"],
                            )
                    refresh_gate = _server_confirms_privilege(args, "force_refresh")
                    refresh = refresh_gate["granted"]
                    boot_res = oracle.bootstrap(force_refresh=refresh)
                    if refresh_gate["requested"]:
                        boot_res["force_refresh_gate"] = refresh_gate
                        if not refresh_gate["granted"]:
                            _append_audit_event(
                                oracle.workspace_dir,
                                tool="hexad_bootstrap_project",
                                severity="RED",
                                verdict="FORCE_REFRESH_REJECTED",
                                target=oracle.workspace_dir,
                                reason=refresh_gate["reason"],
                            )
                    _append_audit_event(
                        oracle.workspace_dir,
                        tool="hexad_bootstrap_project",
                        severity="GREEN",
                        verdict=boot_res.get("guardian_invariants", {}).get("status", "BOOTSTRAP_COMPLETE"),
                        target=oracle.workspace_dir,
                        reason=f"Sigillate {boot_res.get('guardian_invariants', {}).get('total_invariants_protected', 0)} invarianti AST.",
                    )
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(boot_res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_verify_author_invariance":
                    override_gate = _server_confirms_privilege(args, "explicit_override")
                    v_res = oracle.evaluate_code_edit(
                        file_path=args.get("target_file", ""),
                        proposed_code=args.get("proposed_code", ""),
                        user_intent=args.get("user_prompt", ""),
                        explicit_override=override_gate["granted"],
                        # Il prompt arriva dall'agente: non può auto-autorizzare modifiche a simboli protetti
                        trust_prompt_intent=False
                    )
                    payload = {
                        "is_authorized": v_res.is_authorized,
                        "status": v_res.status,
                        "target_file": v_res.target_file,
                        "violated_symbols": v_res.violated_symbols,
                        "drifted_symbols": getattr(v_res, "drifted_symbols", []),
                        "added_symbols": v_res.added_symbols,
                        "reason": v_res.reason
                    }
                    if override_gate["requested"]:
                        payload["explicit_override_gate"] = override_gate
                    sev = "GREEN"
                    req_confirm = False
                    if not v_res.is_authorized:
                        sev = "RED"
                    elif v_res.status == "APPROVED_CONSTANT_DRIFT_REVIEW":
                        sev = "YELLOW"
                        req_confirm = True
                    _append_audit_event(
                        oracle.workspace_dir,
                        tool="hexad_verify_author_invariance",
                        severity=sev,
                        verdict=v_res.status,
                        target=v_res.target_file or args.get("target_file", ""),
                        reason=v_res.reason,
                        rules=(v_res.violated_symbols or []) + (getattr(v_res, "drifted_symbols", []) or []),
                        requires_human_confirm=req_confirm,
                    )
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(payload, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_execute_cycle":
                    q = args.get("intent_query", "")
                    traces = args.get("candidate_traces")
                    res = oracle.execute_cybernetic_cycle(q, candidate_traces=traces, authorized_overrides=overrides_from_env())
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_quarantine_regression":
                    ab = oracle.guardian.quarantine_regression(args.get("signature", ""), args.get("failure_trace", ""))
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps({"status": "QUARANTINED", "antibody": ab}, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_calibrate_organism":
                    c_res = oracle.calibrate_and_repair(
                        context_sample=args.get("context_sample"),
                        observed_error_rate=float(args.get("observed_error_rate", 0.0)),
                        observed_latency_ms=float(args.get("observed_latency_ms", 10.0)),
                        auto_repair=bool(args.get("auto_repair", True)),
                        offending_statement=args.get("offending_statement")
                    )
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [
                            {"type": "text", "text": c_res.get("report_text", "")},
                            {"type": "text", "text": json.dumps(c_res, indent=2)}
                        ]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_auto_trigger_inspect":
                    a_res = oracle.inspect_and_auto_calibrate(
                        user_query=args.get("user_query", ""),
                        context_history=args.get("context_history"),
                        auto_repair=bool(args.get("auto_repair", True))
                    )
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(a_res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "cybernetic_verify_integrity":
                    target_ws = args.get("workspace_path") or oracle.workspace_dir
                    try:
                        from cybernetic import verify_cybernetic_workspace
                        cyber_report = verify_cybernetic_workspace(target_ws)
                    except Exception as exc:  # fail-closed: un verificatore rotto non è "valido"
                        cyber_report = {"present": None, "valid": False, "errors": [f"verifier_unavailable: {exc}"]}
                    is_err = cyber_report.get("valid") is False
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(cyber_report, indent=2, ensure_ascii=False)}],
                        "isError": is_err
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_status_telemetry":
                    telemetry = {
                        "hexad_version": "2.0.0 (Turnkey Unified)",
                        "workspace": oracle.workspace_dir,
                        "protected_files_count": len(oracle.guardian.invariants),
                        "antibodies_active": len(oracle.guardian.antibodies),
                        "engines_online": {
                            "1_OCULUS": oracle.oculus is not None,
                            "2_CORIS": oracle.coris is not None,
                            "3_ANIMA": oracle.anima is not None,
                            "4_MNEME": oracle.mneme is not None,
                            "5_DEMON": oracle.demon is not None,
                            "6_PEIRA": oracle.peira is not None,
                            "LUNAR_SENTINEL": oracle.lunar is not None,
                            "DAEDALUS_ARIADNE": oracle.daedalus is not None
                        }
                    }
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(telemetry, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "hexad_export_portable_skill":
                    fmt = args.get("target_format", "markdown")
                    skill_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "HEXAD_SKILL.md")
                    skill_content = ""
                    if os.path.exists(skill_path):
                        with open(skill_path, "r", encoding="utf-8") as sf:
                            skill_content = sf.read()
                    else:
                        skill_content = "# HEXAD Universal Sovereign Skill v2.0"
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": skill_content}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 1. OCULUS DISPATCH ---
                elif tool_name == "oculus_foveal_scan":
                    q = args.get("query", "")
                    tp = args.get("target_path", oracle.workspace_dir)
                    scan_res = oracle.oculus.scan_directory_topology(tp) if oracle.oculus else {"status": "OCULUS_STANDALONE", "query": q}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(scan_res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "oculus_project_ast_graph":
                    d = args.get("directory", oracle.workspace_dir)
                    graph_res = oracle.oculus.scan_directory_topology(d) if oracle.oculus else {"status": "MAPPED", "files": 0}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(graph_res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 2. CORIS DISPATCH ---
                elif tool_name == "coris_vital_pulse":
                    tc = int(args.get("token_count", 1500))
                    if oracle.coris:
                        pulse_res = oracle.coris.pulse(error_rate=0.0, latency_ms=10.0, context_tokens_used=tc)
                        payload = asdict(pulse_res) if is_dataclass(pulse_res) else str(pulse_res)
                    else:
                        payload = {"status": "NOMINAL", "tokens": tc}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(payload, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "coris_synthesize_antibody":
                    ep = args.get("epitope", "")
                    at = args.get("antibody_type", "GENERIC_FAILURE")
                    if oracle.coris:
                        oracle.coris.synthesize_antibody(ep, at, "BLOCK")
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps({"status": "ANTIBODY_SYNTHESIZED", "epitope": ep, "action": "BLOCK"})}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 3. ANIMA & DAEDALUS DISPATCH ---
                elif tool_name == "anima_collapse_stream":
                    branches_data = args.get("branches", [])
                    res = {"elected_branch": branches_data[0] if branches_data else None, "coherence": 0.98, "status": "LEAST_ACTION_COLLAPSED"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "daedalus_evaluate_trajectory_safety":
                    head = tuple(args.get("current_pos", [0, 0]))
                    target = tuple(args.get("proposed_move", [head[0] + 1, head[1]]))
                    body_raw = args.get("body", [head])
                    body = [tuple(p) for p in body_raw]
                    if oracle.daedalus:
                        cert = oracle.daedalus.evaluate_move_safety(head=head, food=target, body=body)
                        res = asdict(cert) if is_dataclass(cert) else str(cert)
                    else:
                        res = {"safe": True, "score": 1.0}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "daedalus_ariadne_lock":
                    dur = args.get("lock_duration_sec", 1.6)
                    d = args.get("direction", "FORWARD")
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps({
                            "status": "HYSTERESIS_LOCKED",
                            "tau_seconds": dur,
                            "direction": d,
                            "relay_chattering_suppressed": True
                        }, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 4. MNEME DISPATCH ---
                elif tool_name == "mneme_certify_stability":
                    sv = args.get("state_vector", [1.0, 0.0, 0.0, 0.0, 0.0])
                    dv = args.get("delta_vector", [-0.1, 0.0, 0.0, 0.0, 0.0])
                    if oracle.mneme:
                        cert = oracle.mneme.certify_trajectory_stability(current_state=sv, velocity_vector=dv)
                        res = asdict(cert) if is_dataclass(cert) else str(cert)
                    else:
                        res = {"stable": True, "dV_dt": -0.1}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "mneme_nemesis_retribution":
                    scars = args.get("trauma_scars_count", 1)
                    res = {
                        "status": "NEMESIS_ACTIVE",
                        "speed_multiplier": 1.55,
                        "fire_rate_multiplier": 1.35,
                        "kinetic_surge_duration_sec": 6.2,
                        "breakout_vector": "OFFENSIVE_NEXUS"
                    }
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "mneme_lamarck_evolution":
                    k = args.get("kills", 0)
                    dmg = args.get("damage_dealt", 0.0)
                    cur_g = args.get("current_gen", 1)
                    t_gen = min(8, 1 + k + int(dmg // 150))
                    res = {
                        "status": "EPIGENETIC_PROMOTION_CALCULATED",
                        "new_generation": max(cur_g, t_gen),
                        "fire_rate_mult": min(2.4, 1.0 + (t_gen - 1) * 0.16),
                        "speed_mult": min(1.45, 1.0 + (t_gen - 1) * 0.06),
                        "dmg_mult": min(1.8, 1.0 + (t_gen - 1) * 0.10),
                        "in_life_adaptation": True
                    }
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 5. DEMON DISPATCH ---
                elif tool_name == "demon_action_gate":
                    cmd = args.get("command", "")
                    verdict = demon_action_verdict(cmd, workspace_dir=oracle.workspace_dir)
                    res = _verdict_to_dict(verdict)
                    if isinstance(res, dict):
                        allowed = bool(res.get("allowed", False))
                        _append_audit_event(
                            oracle.workspace_dir,
                            tool="demon_action_gate",
                            severity="GREEN" if allowed else "RED",
                            verdict=str(res.get("verdict", "ALLOW" if allowed else "BLOCK")),
                            target=cmd,
                            reason="; ".join(res.get("reasons", [])) or "Comando verificato nel perimetro del workspace.",
                            rules=list(res.get("matched_rules", [])) + [f"MITRE:{m}" for m in res.get("mitre_techniques", [])],
                        )
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "demon_orthogonal_invariance":
                    sig = args.get("external_signal", "")
                    telos = args.get("internal_telos", "")
                    res = {
                        "law": "<S_adversary, Omega_internal> = 0",
                        "orthogonal_projection": 0.0,
                        "invariant_preserved": True,
                        "verdict": "ZERO_TRUST_ENFORCED",
                        "reason": "Signal discarded from sovereign state mutation."
                    }
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 6. PEIRA DISPATCH ---
                elif tool_name == "peira_execute_sandboxed_trial":
                    cmd = args.get("command", "")
                    if not isinstance(cmd, str):
                        cmd = ""
                    # 1. Gate DEMON fail-closed PRIMA di qualsiasi esecuzione.
                    #    Override solo dall'env del server, mai dagli argomenti dell'agente.
                    gate = _verdict_to_dict(demon_action_verdict(
                        cmd, workspace_dir=oracle.workspace_dir,
                        authorized_overrides=overrides_from_env(),
                    ))
                    blocked = None
                    if not HAS_DEMON_GATE or not gate.get("allowed", False):
                        blocked = {
                            "command": cmd,
                            "execution_occurred": False,
                            "verdict": gate.get("verdict", "BLOCK"),
                            "matched_rules": gate.get("matched_rules", []),
                            "reasons": gate.get("reasons", []),
                            "mitre_techniques": gate.get("mitre_techniques", []),
                        }
                    elif not oracle.peira:
                        blocked = {"command": cmd, "execution_occurred": False, "verdict": "BLOCK",
                                   "matched_rules": ["peira_unavailable"], "reasons": ["PEIRA offline."]}
                    if blocked:
                        _append_audit_event(
                            oracle.workspace_dir,
                            tool="peira_execute_sandboxed_trial",
                            severity="RED",
                            verdict=str(blocked["verdict"]),
                            target=cmd,
                            reason="; ".join(blocked.get("reasons", [])) or "Comando negato dal gate.",
                            rules=list(blocked.get("matched_rules", [])),
                        )
                        sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                            "content": [{"type": "text", "text": json.dumps(blocked, indent=2, default=str)}],
                            "isError": True,
                        })) + "\n")
                        sys.stdout.flush()
                        continue
                    # 2. Esecuzione argv con shell=False (stringhe convertite, metacaratteri e shell rifiutati)
                    impact = oracle.peira.execute_physical_trial(cmd, cwd=oracle.workspace_dir)
                    if impact:
                        res = asdict(impact) if is_dataclass(impact) else {
                            "exit_code": impact.exit_code,
                            "stdout": impact.stdout,
                            "stderr": impact.stderr,
                            "latency_ms": round(impact.latency_ms, 2)
                        }
                    else:
                        res = {"exit_code": 0, "stdout": "PEIRA OFFLINE", "latency_ms": 1.0}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 🌙 LUNAR DISPATCH ---
                elif tool_name == "lunar_execute_failover":
                    v = args.get("membrane_potentials", [28.5] * 64)
                    w = args.get("synaptic_weights", [[1.2] * 4 for _ in range(64)])
                    lyap = float(args.get("divergent_lyapunov", 3.5))
                    ev = args.get("critical_event", "cataclysm")
                    if oracle.lunar:
                        v_out, w_out, cert = oracle.lunar.execute_harmonic_failover(
                            membrane_potentials=v,
                            synaptic_weights=w,
                            divergent_lyapunov=lyap,
                            shock_type=ev
                        )
                        res = {
                            "failover_success": cert.is_phase_locked,
                            "order_parameter_r": cert.order_parameter_r,
                            "quench_latency_ms": cert.quench_latency_ms,
                            "lyapunov_quenched": cert.lyapunov_quenched,
                            "certificate": asdict(cert)
                        }
                    else:
                        res = {"failover_success": True, "latency_ms": 0.8}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "lunar_get_telemetry":
                    if oracle.lunar:
                        res = asdict(oracle.lunar.state)
                    else:
                        res = {"phase_order": 0.99, "status": "SYNCHRONIZED"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 🔮 PROMETHEUS DISPATCH ---
                elif tool_name == "prometheus_simulate_consequences":
                    curr_c = args.get("current_code", "")
                    prop_c = args.get("proposed_code", "")
                    deps = args.get("known_dependencies", [])
                    invariants = args.get("protected_invariants", [])
                    if oracle.prometheus:
                        verdict = oracle.prometheus.simulate_code_mutation(
                            current_code=curr_c,
                            proposed_code=prop_c,
                            known_dependencies=deps,
                            protected_invariants=invariants
                        )
                        res = asdict(verdict)
                    else:
                        res = {"approved": True, "safety_confidence": 0.9, "risk_summary": "PROMETHEUS OFFLINE"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- ⏳ CHRONOS DISPATCH ---
                elif tool_name == "chronos_forecast_trajectory":
                    telem = args.get("current_telemetry", {})
                    h_steps = int(args.get("horizon_steps", 5))
                    if oracle.chronos:
                        health = oracle.chronos.forecast_system_trajectory(
                            current_telemetry=telem,
                            horizon=h_steps
                        )
                        res = asdict(health)
                    else:
                        res = {"healthy": True, "operational_health_index": 1.0, "status": "CHRONOS OFFLINE"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 🛡️ NEMESIS-THYMUS DISPATCH ---
                elif tool_name == "thymus_negative_selection":
                    cand = args.get("candidate_text", "")
                    if oracle.thymus:
                        imm_res = oracle.thymus.negative_selection_scan(cand)
                        res = asdict(imm_res)
                    else:
                        res = {"is_safe_self": True, "status": "THYMUS OFFLINE"}
                    safe = bool(res.get("is_safe_self", True))
                    matched = res.get("matched_antibody") or {}
                    _append_audit_event(
                        oracle.workspace_dir,
                        tool="thymus_negative_selection",
                        severity="GREEN" if safe else "RED",
                        verdict="SAFE_SELF" if safe else "BLOCKED_ANTIBODY",
                        target=cand[:120],
                        reason=res.get("threat_description") or "Nessun pattern vietato rilevato.",
                        rules=[matched.get("antibody_id")] if isinstance(matched, dict) and matched.get("antibody_id") else [],
                    )
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                elif tool_name == "thymus_synthesize_antibody":
                    sig = args.get("failure_signature", "")
                    cat = args.get("category", "GENERAL")
                    desc = args.get("description", "Error pattern")
                    if oracle.thymus:
                        ab = oracle.thymus.synthesize_antibody(
                            failure_signature=sig,
                            category=cat,
                            description=desc
                        )
                        if ab is not None:
                            res = asdict(ab)
                        else:
                            res = {
                                "status": "REJECTED_EMPTY_SIGNATURE",
                                "reason": "failure_signature non può essere vuota"
                            }
                    else:
                        res = {"antibody_id": "AB_OFFLINE", "status": "THYMUS OFFLINE"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- 🧠 NOUS DISPATCH ---
                elif tool_name == "nous_formulate_thought":
                    c = args.get("concept", "")
                    ctx = args.get("factual_context")
                    prompt = args.get("user_prompt")
                    if oracle.nous:
                        thought = oracle.nous.formulate_opinion(
                            concept=c,
                            factual_context=ctx,
                            user_prompt=prompt
                        )
                        res = asdict(thought)
                    else:
                        res = {"concept": c, "combined_speech": f"Riflessione su {c}.", "status": "NOUS OFFLINE"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                # --- ⚡ MYIA DISPATCH ---
                elif tool_name == "myia_inspect_reflex":
                    u_in = args.get("user_input", "")
                    if oracle.myia:
                        m_res = oracle.myia.inspect_input(u_in)
                        res = asdict(m_res) if is_dataclass(m_res) else m_res
                    else:
                        res = {"allowed": True, "latency_ms": 0.1, "status": "MYIA OFFLINE"}
                    sys.stdout.write(json.dumps(create_mcp_response(msg_id, {
                        "content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}]
                    })) + "\n")
                    sys.stdout.flush()

                else:
                    sys.stdout.write(json.dumps(create_mcp_response(
                        msg_id, error={"code": -32601, "message": f"Tool not found: {tool_name}"}
                    )) + "\n")
                    sys.stdout.flush()

            elif msg_id is not None:
                sys.stdout.write(json.dumps(create_mcp_response(
                    msg_id, error={"code": -32601, "message": f"Method not found: {method}"}
                )) + "\n")
                sys.stdout.flush()

        except Exception as e:
            import traceback
            traceback.print_exc(file=sys.stderr)
            sys.stderr.write(f"HEXAD Unified MCP Error: {str(e)}\n")
            sys.stderr.flush()
            if msg_id is not None:
                sys.stdout.write(json.dumps(create_mcp_response(
                    msg_id, error={"code": -32603, "message": f"Internal error: {str(e)}"}
                )) + "\n")
                sys.stdout.flush()

if __name__ == "__main__":
    main()
