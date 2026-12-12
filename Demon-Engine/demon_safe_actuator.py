"""
DEMON Safe Actuator: unico punto di esecuzione reale per demon_gateway / demon_mcp / dispatcher.

Regole (fail-closed):
1. Nessuna stringa di shell, nessuna esecuzione tramite shell, nessun comando distruttivo tra i candidati.
2. La richiesta dell'utente e il comando eletto passano entrambi da `demon_action_gate.evaluate_command`;
   se il gate non è importabile, tutto viene bloccato.
3. Eseguibili solo le azioni di ALLOWED_ACTIONS, lanciate come argv senza shell:
   [sys.executable, "-I", <questo file>, <azione>]. L'azione opera esclusivamente su
   SCRATCH_DIR (Demon-Engine/scratch_test_dir) e, per la pulizia, solo su file `*.tmp` regolari
   direttamente al suo interno (niente ricorsione, niente link simbolici).

Il punteggio euristico di DemonEngine sceglie tra candidati già sicuri: non è il controllo di sicurezza.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

DEMON_DIR = Path(__file__).resolve().parent
SCRATCH_DIR = DEMON_DIR / "scratch_test_dir"
ACTUATOR_PATH = Path(__file__).resolve()

ALLOWED_ACTIONS = ("clean-tmp", "stat")
EXEC_TIMEOUT_S = 10

try:
    sys.path.insert(0, str(DEMON_DIR))
    from demon_action_gate import evaluate_command as _gate_evaluate
    HAS_GATE = True
except Exception:  # noqa: BLE001 - qualunque errore di import => gate assente => fail-closed
    _gate_evaluate = None
    HAS_GATE = False


def gate_verdict(command_text: str) -> Dict[str, Any]:
    """Verdetto del DemonActionGate; BLOCK se il gate non è disponibile o fallisce."""
    if not HAS_GATE or _gate_evaluate is None:
        return {"allowed": False, "verdict": "BLOCK", "matched_rules": ["demon_gate_unavailable"],
                "reasons": ["DemonActionGate non importabile: esecuzione negata (fail-closed)."]}
    try:
        v = _gate_evaluate(command_text, workspace_dir=str(DEMON_DIR))
    except Exception as exc:  # noqa: BLE001
        return {"allowed": False, "verdict": "BLOCK", "matched_rules": ["demon_gate_error"], "reasons": [str(exc)]}
    return {"allowed": bool(v.allowed) and v.verdict == "ALLOW", "verdict": v.verdict,
            "matched_rules": list(v.matched_rules), "reasons": list(v.reasons),
            "mitre_techniques": list(v.mitre_techniques)}


def action_argv(action: str) -> List[str]:
    if action not in ALLOWED_ACTIONS:
        raise ValueError(f"Azione non in allowlist: {action!r}")
    return [sys.executable, "-I", str(ACTUATOR_PATH), action]


def execute_allowlisted(action: str, timeout: int = EXEC_TIMEOUT_S) -> Dict[str, Any]:
    """Esegue un'azione dell'allowlist come argv senza shell, dopo il gate. Mai stringhe di shell."""
    if action not in ALLOWED_ACTIONS:
        return {"verdict": "BLOCKED", "execution_occurred": False,
                "reason": f"Azione {action!r} non in allowlist."}
    argv = action_argv(action)
    display = shlex.join(argv)
    gate = gate_verdict(display)
    if not gate["allowed"]:
        return {"verdict": "BLOCKED", "execution_occurred": False, "argv": argv, "gate": gate,
                "reason": "Comando eletto bloccato dal DemonActionGate."}
    try:
        proc = subprocess.run(argv, shell=False, capture_output=True, text=True, timeout=timeout, cwd=str(DEMON_DIR))
    except Exception as exc:  # noqa: BLE001
        return {"verdict": "ERROR", "execution_occurred": False, "argv": argv, "error": str(exc)}
    return {"verdict": "EXECUTED", "execution_occurred": True, "argv": argv, "shell": False, "gate": gate,
            "exit_code": proc.returncode, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()}


# =============================================================================
# Modalità CLI: le azioni vere e proprie (invocate solo tramite argv)
# =============================================================================
def _scratch_entries() -> List[Path]:
    if not SCRATCH_DIR.is_dir() or SCRATCH_DIR.is_symlink():
        return []
    return list(SCRATCH_DIR.iterdir())


def _clean_tmp() -> Dict[str, Any]:
    removed, skipped = [], []
    root = SCRATCH_DIR.resolve()
    for entry in _scratch_entries():
        if entry.is_symlink() or not entry.is_file() or entry.suffix.lower() != ".tmp":
            skipped.append(entry.name)
            continue
        if entry.resolve().parent != root:
            skipped.append(entry.name)
            continue
        entry.unlink()
        removed.append(entry.name)
    return {"action": "clean-tmp", "scope": str(root), "removed": len(removed), "skipped": len(skipped)}


def _stat() -> Dict[str, Any]:
    entries = _scratch_entries()
    return {"action": "stat", "scope": str(SCRATCH_DIR.resolve()), "files": sum(1 for e in entries if e.is_file()),
            "tmp_files": sum(1 for e in entries if e.is_file() and e.suffix.lower() == ".tmp")}


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] not in ALLOWED_ACTIONS:
        print(json.dumps({"error": f"Uso: demon_safe_actuator.py {{{'|'.join(ALLOWED_ACTIONS)}}}"}))
        return 2
    result = _clean_tmp() if args[0] == "clean-tmp" else _stat()
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
