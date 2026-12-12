"""
Sprint C - chiusura dell'ultimo residuo di auto-autorizzazione MCP e tool cybernetic in sola lettura.

- `hexad_verify_author_invariance`: un `user_prompt` scritto dall'agente ("fix core.py") NON concede
  APPROVED_SOVEREIGN_OVERRIDE su simboli protetti; serve override_token == HEXAD_MCP_OVERRIDE_TOKEN.
- `cybernetic_verify_integrity`: verifica lo stato HEXAD 2.0 senza creare o modificare file.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import CyberneticGateway, sign_action, verify_cybernetic_workspace  # noqa: E402

MCP_SERVER = os.path.join(HEXAD_DIR, "hexad_mcp.py")
_SERVER_ENV = ("HEXAD_MCP_OVERRIDE_TOKEN", "HEXAD_MCP_ALLOW_BASELINE_REFRESH")


def _mcp(workspace: Path, calls, extra_env=None):
    requests = [
        json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": n, "arguments": a}})
        for i, (n, a) in enumerate(calls, start=1)
    ]
    env = {k: v for k, v in os.environ.items() if k not in _SERVER_ENV}
    env.update(extra_env or {})
    proc = subprocess.run(
        [sys.executable, "-B", MCP_SERVER], input="\n".join(requests) + "\n", capture_output=True,
        text=True, timeout=180, cwd=str(workspace), env=env,
    )
    out = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            msg = json.loads(line)
            if "result" in msg:
                out[msg["id"]] = (msg["result"], json.loads(msg["result"]["content"][0]["text"]))
    assert len(out) == len(calls), proc.stderr[-2000:]
    return out


def _snapshot(root: Path):
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*")) if p.is_file()
    }


# --------------------------------------------------------------------------- prompt intent
def _edit_scenario(tmp_path: Path, extra_args=None, token_env=None):
    ws = tmp_path
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "core.py").write_text("def compute_total(a, b):\n    return a + b\n", encoding="utf-8")
    edit = {
        "target_file": str(ws / "core.py"),
        "proposed_code": "def compute_total(a, b):\n    return a - b\n",
        "user_prompt": "fix core.py and correggi compute_total",
    }
    edit.update(extra_args or {})
    return _mcp(
        ws,
        [("hexad_bootstrap_project", {"workspace_path": str(ws)}), ("hexad_verify_author_invariance", edit)],
        extra_env={"HEXAD_MCP_OVERRIDE_TOKEN": token_env} if token_env else None,
    )[2][1]


def test_mcp_prompt_intent_cannot_self_authorize_protected_edit(tmp_path):
    verdict = _edit_scenario(tmp_path / "no_token")
    assert verdict["is_authorized"] is False, verdict
    assert verdict["status"] == "REJECTED_AUTHOR_VIOLATION"
    assert any("compute_total" in s for s in verdict["violated_symbols"])


def test_mcp_prompt_intent_with_wrong_token_still_blocked(tmp_path):
    verdict = _edit_scenario(tmp_path / "wrong", {"explicit_override": True, "override_token": "guess"},
                             token_env="server-secret-xyz")
    assert verdict["is_authorized"] is False
    assert verdict["explicit_override_gate"]["granted"] is False


def test_mcp_valid_server_token_is_the_only_sovereign_path(tmp_path):
    verdict = _edit_scenario(tmp_path / "ok", {"explicit_override": True, "override_token": "server-secret-xyz"},
                             token_env="server-secret-xyz")
    assert verdict["is_authorized"] is True
    assert verdict["status"] == "APPROVED_SOVEREIGN_OVERRIDE"


def test_library_api_keeps_prompt_intent_but_mcp_flag_disables_it(tmp_path):
    from hexad_guardian import HexadGuardian

    (tmp_path / "core.py").write_text("def compute_total(a, b):\n    return a + b\n", encoding="utf-8")
    g = HexadGuardian(str(tmp_path))
    g.bootstrap_project()
    new_code = "def compute_total(a, b):\n    return a - b\n"
    trusted = g.verify_proposed_edit("core.py", new_code, user_prompt="fix core.py")
    untrusted = g.verify_proposed_edit("core.py", new_code, user_prompt="fix core.py", trust_prompt_intent=False)
    assert trusted.is_authorized is True
    assert untrusted.is_authorized is False


# --------------------------------------------------------------------------- cybernetic_verify_integrity
def test_cybernetic_verify_integrity_absent_layer_creates_nothing(tmp_path):
    before = _snapshot(tmp_path)
    report = verify_cybernetic_workspace(tmp_path)
    assert report["present"] is False and report["valid"] is None
    assert not (tmp_path / ".hexad").exists()
    assert _snapshot(tmp_path) == before


def test_cybernetic_verify_integrity_valid_then_tampered_and_read_only(tmp_path):
    gw = CyberneticGateway(tmp_path)
    cred = gw.register_agent("ops", "ops", ["task:run"])["credential"]
    for i in range(3):
        gw.evaluate_action("ops", "task:run", f"j{i}", **sign_action(cred, "task:run", f"j{i}"))
    gw.add_antibody("task:run", "rm -rf /", reason="wipe")
    del gw

    before = _snapshot(tmp_path)
    ok = verify_cybernetic_workspace(tmp_path)
    assert ok["present"] is True and ok["valid"] is True, ok
    assert all(ok["checks"].values())
    assert _snapshot(tmp_path) == before, "Il verificatore non deve scrivere nulla"

    ledger = tmp_path / ".hexad" / "cybernetic" / "cybernetic_ledger.jsonl"
    lines = ledger.read_text(encoding="utf-8").splitlines(keepends=True)
    ledger.write_text("".join(lines[:-1]), encoding="utf-8")
    bad = verify_cybernetic_workspace(tmp_path)
    assert bad["valid"] is False
    assert any("truncation" in e.lower() for e in bad["errors"])


def test_mcp_cybernetic_verify_integrity_tool(tmp_path):
    empty_ws = tmp_path / "empty"
    empty_ws.mkdir()
    gw_ws = tmp_path / "gw"
    gw = CyberneticGateway(gw_ws)
    gw.register_agent("ops", "ops", ["task:run"])
    del gw
    before = _snapshot(gw_ws / ".hexad" / "cybernetic")

    out = _mcp(empty_ws, [
        ("cybernetic_verify_integrity", {}),
        ("cybernetic_verify_integrity", {"workspace_path": str(gw_ws)}),
    ])
    (res_empty, rep_empty), (res_gw, rep_gw) = out[1], out[2]
    assert rep_empty["present"] is False and res_empty.get("isError") is False
    assert not (empty_ws / ".hexad" / "cybernetic").exists()
    assert rep_gw["valid"] is True and res_gw.get("isError") is False, rep_gw
    assert _snapshot(gw_ws / ".hexad" / "cybernetic") == before

    (gw_ws / ".hexad" / "cybernetic" / "cybernetic_ledger.jsonl").write_text("", encoding="utf-8")
    res_bad, rep_bad = _mcp(empty_ws, [("cybernetic_verify_integrity", {"workspace_path": str(gw_ws)})])[1]
    assert rep_bad["valid"] is False and res_bad.get("isError") is True
