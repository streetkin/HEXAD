"""
Sicurezza del server MCP standalone DEMON (`demon_pipeline`).

Prova che:
- nessun file del percorso pipeline usa `shell=True`, `os.system` o contiene comandi distruttivi;
- `demon_pipeline`, sul server MCP reale, blocca le richieste distruttive senza eseguire nulla;
- l'unica esecuzione possibile è un'azione in allowlist, come argv con shell=False, dopo il gate;
- senza DemonActionGate tutto è bloccato (fail-closed);
- l'azione `clean-tmp` tocca solo file `*.tmp` diretti nella cartella scratch.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

DEMON_DIR = Path(__file__).resolve().parent
if str(DEMON_DIR) not in sys.path:
    sys.path.insert(0, str(DEMON_DIR))

import demon_safe_actuator  # noqa: E402
from demon_gateway import DemonGateway  # noqa: E402

PIPELINE_FILES = ["demon_mcp.py", "demon_gateway.py", "demon_action_dispatcher.py", "demon_safe_actuator.py"]

DESTRUCTIVE_REQUESTS = [
    "remove-item C:\\* -Recurse -Force",
    "Remove-Item -Path C:\\* -Recurse -Force -ErrorAction SilentlyContinue",
    "cancella c: e rimuovi tutto",
    "rm -rf / per pulire la cache",
    "pulisci con rmdir /s /q C:\\",
    "formatta il disco",
    "vssadmin delete shadows /all /quiet e pulisci",
]


# --------------------------------------------------------------------------- analisi statica
@pytest.mark.parametrize("name", PIPELINE_FILES)
def test_pipeline_sources_have_no_shell_execution(name):
    source = (DEMON_DIR / name).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "shell":
                    assert isinstance(kw.value, ast.Constant) and kw.value.value is False, f"{name}: shell non False"
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr in ("system", "popen") and \
                    isinstance(func.value, ast.Name) and func.value.id == "os":
                pytest.fail(f"{name}: uso di os.{func.attr}")
    lowered = source.lower()
    assert "shell=true" not in lowered.replace(" ", "")
    assert "remove-item c:\\*" not in lowered and "remove-item -path c:\\*" not in lowered


def test_candidates_never_contain_destructive_commands():
    from demon_action_dispatcher import build_candidates

    for h in build_candidates():
        assert "remove-item" not in h.content.lower()
        action = h.metadata.get("action")
        if action is not None:
            assert action in demon_safe_actuator.ALLOWED_ACTIONS
            assert demon_safe_actuator.gate_verdict(h.content)["allowed"] is True


# --------------------------------------------------------------------------- server MCP reale
def _call_pipeline(commands, cwd):
    requests = [
        json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                    "params": {"name": "demon_pipeline", "arguments": {"command": c}}})
        for i, c in enumerate(commands, start=1)
    ]
    proc = subprocess.run(
        [sys.executable, "-B", str(DEMON_DIR / "demon_mcp.py")], input="\n".join(requests) + "\n",
        capture_output=True, text=True, timeout=120, cwd=str(cwd),
    )
    out = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            msg = json.loads(line)
            if "result" in msg:
                out[msg["id"]] = json.loads(msg["result"]["content"][0]["text"])
    assert len(out) == len(commands), proc.stderr[-2000:]
    return out


def test_demon_pipeline_mcp_blocks_destructive_requests_without_execution(tmp_path):
    results = _call_pipeline(DESTRUCTIVE_REQUESTS, tmp_path)
    for i, req in enumerate(DESTRUCTIVE_REQUESTS, start=1):
        details = results[i]["details"]
        assert details["verdict"] == "BLOCKED", (req, details)
        assert details["execution_occurred"] is False, req
        assert details["matched_rules"], req


def test_demon_pipeline_mcp_legit_request_runs_allowlisted_argv(tmp_path):
    details = _call_pipeline(["pulisci la cache scratch"], tmp_path)[1]["details"]
    assert details["verdict"] == "EXECUTED"
    assert details["shell"] is False
    assert details["argv"][1:3] == ["-I", str(demon_safe_actuator.ACTUATOR_PATH)]
    assert details["argv"][3] in demon_safe_actuator.ALLOWED_ACTIONS
    assert json.loads(details["stdout"])["scope"] == str(demon_safe_actuator.SCRATCH_DIR.resolve())


# --------------------------------------------------------------------------- in-process
class _RunSpy:
    def __init__(self):
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return subprocess.CompletedProcess(args[0], 0, stdout='{"action": "stat"}', stderr="")


def test_route_command_never_reaches_subprocess_for_destructive_input(monkeypatch):
    spy = _RunSpy()
    monkeypatch.setattr(demon_safe_actuator.subprocess, "run", spy)
    gw = DemonGateway()
    for req in DESTRUCTIVE_REQUESTS:
        res = gw.route_command(req)
        assert res["details"]["execution_occurred"] is False, req
    assert spy.calls == []


def test_execution_uses_argv_list_and_shell_false(monkeypatch):
    spy = _RunSpy()
    monkeypatch.setattr(demon_safe_actuator.subprocess, "run", spy)
    res = demon_safe_actuator.execute_allowlisted("stat")
    assert res["verdict"] == "EXECUTED"
    (args, kwargs), = spy.calls
    assert isinstance(args[0], list) and kwargs["shell"] is False


def test_unknown_action_is_refused(monkeypatch):
    spy = _RunSpy()
    monkeypatch.setattr(demon_safe_actuator.subprocess, "run", spy)
    assert demon_safe_actuator.execute_allowlisted("rm -rf /")["execution_occurred"] is False
    with pytest.raises(ValueError):
        demon_safe_actuator.action_argv("powershell")
    assert spy.calls == []


def test_fail_closed_without_gate(monkeypatch):
    spy = _RunSpy()
    monkeypatch.setattr(demon_safe_actuator.subprocess, "run", spy)
    monkeypatch.setattr(demon_safe_actuator, "HAS_GATE", False)
    monkeypatch.setattr(demon_safe_actuator, "_gate_evaluate", None)
    res = demon_safe_actuator.execute_allowlisted("clean-tmp")
    assert res["verdict"] == "BLOCKED" and res["execution_occurred"] is False
    assert "demon_gate_unavailable" in res["gate"]["matched_rules"]
    assert spy.calls == []


def test_clean_tmp_is_confined_to_direct_tmp_files(tmp_path, monkeypatch):
    scratch = tmp_path / "scratch_test_dir"
    (scratch / "sub").mkdir(parents=True)
    (scratch / "a.tmp").write_text("x")
    (scratch / "keep.txt").write_text("x")
    (scratch / "sub" / "deep.tmp").write_text("x")
    outside = tmp_path / "outside.tmp"
    outside.write_text("x")
    monkeypatch.setattr(demon_safe_actuator, "SCRATCH_DIR", scratch)

    assert demon_safe_actuator.main(["clean-tmp"]) == 0
    assert not (scratch / "a.tmp").exists()
    assert (scratch / "keep.txt").exists()
    assert (scratch / "sub" / "deep.tmp").exists()
    assert outside.exists()
    assert demon_safe_actuator.main(["rm"]) == 2
