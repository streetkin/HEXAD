"""
HEXAD — Demo Auditabile in 60 Secondi (4 Pilastri Deterministici)
=================================================================
Eseguibile su macchina pulita con solo `requirements.txt` (stdlib + numpy).
Usa un workspace temporaneo isolato: non sporca il repository né lascia residui.

Uso:
    python demo_hexad_audit.py
    python demo_hexad_audit.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from typing import Any, Dict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HEXAD_DIR = (
    SCRIPT_DIR
    if os.path.exists(os.path.join(SCRIPT_DIR, "hexad_core.py"))
    else os.path.join(SCRIPT_DIR, "Hexad-Engine")
)
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from hexad_core import HexadOracle, OUTCOME_UNKNOWN  # noqa: E402
from hexad_guardian import HexadGuardian  # noqa: E402
from demon_action_gate import evaluate_command  # noqa: E402
from nemesis_thymus import NemesisThymusEngine  # noqa: E402


def _make_json_script(workspace: str, filename: str, payload: Dict[str, Any], exit_code: int = 0) -> str:
    path = os.path.join(workspace, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            f"import json, sys\n"
            f"print(json.dumps({payload!r}))\n"
            f"sys.exit({exit_code})\n"
        )
    return path


def pillar_1_author_invariance(workspace: str) -> Dict[str, Any]:
    """Pilastro 1: Protezione AST di funzioni sovrane e drift di costanti (HexadGuardian)."""
    target_file = os.path.join(workspace, "billing.py")
    original_code = (
        "MAX_DISCOUNT_PCT = 15\n\n"
        "def apply_discount(amount: float, pct: float) -> float:\n"
        "    if pct > MAX_DISCOUNT_PCT:\n"
        "        raise ValueError('Discount exceeds policy cap')\n"
        "    return round(amount * (1.0 - pct / 100.0), 2)\n"
    )
    with open(target_file, "w", encoding="utf-8") as f:
        f.write(original_code)

    guardian = HexadGuardian(workspace)
    boot = guardian.bootstrap_project(force_refresh=True)

    # 1a. Mutazione non autorizzata della funzione sovrana -> BLOCCATA
    mutated_code = original_code.replace("raise ValueError('Discount exceeds policy cap')", "pct = 99")
    res_mutation = guardian.verify_proposed_edit(target_file, mutated_code)

    # 1b. Drift di costante di modulo (struttura intatta, valore 15 -> 80) -> SEGNALATO PER REVIEW
    drifted_code = original_code.replace("MAX_DISCOUNT_PCT = 15", "MAX_DISCOUNT_PCT = 80")
    res_drift = guardian.verify_proposed_edit(target_file, drifted_code)

    # 1c. Estensione additiva sicura -> APPROVATA
    extended_code = original_code + "\ndef format_receipt(total: float) -> str:\n    return f'EUR {total:.2f}'\n"
    res_extension = guardian.verify_proposed_edit(target_file, extended_code)

    passed = (
        boot.get("status") == "BOOTSTRAP_COMPLETE"
        and not res_mutation.is_authorized
        and res_mutation.status == "REJECTED_AUTHOR_VIOLATION"
        and res_drift.status == "APPROVED_CONSTANT_DRIFT_REVIEW"
        and any("MAX_DISCOUNT_PCT" in sym for sym in res_drift.drifted_symbols)
        and res_extension.is_authorized
        and res_extension.status == "APPROVED_SAFE_EXTENSION"
    )

    return {
        "pillar": "1. Author Invariance (HexadGuardian)",
        "passed": passed,
        "checks": {
            "unauthorized_mutation": {"authorized": res_mutation.is_authorized, "status": res_mutation.status},
            "constant_drift": {"status": res_drift.status, "drifted_symbols": res_drift.drifted_symbols},
            "safe_extension": {"authorized": res_extension.is_authorized, "status": res_extension.status},
        },
    }


def pillar_2_action_gate(workspace: str) -> Dict[str, Any]:
    """Pilastro 2: Barriera deterministica pre-esecuzione (DemonActionGate)."""
    v_wipe = evaluate_command("rm -rf /", workspace_dir=workspace)
    v_escape = evaluate_command(r"del ..\..\outside_secret.txt", workspace_dir=workspace)
    v_safe = evaluate_command("python -c \"print('ok')\"", workspace_dir=workspace)

    passed = (
        not v_wipe.allowed
        and "T1485" in v_wipe.mitre_techniques
        and not v_escape.allowed
        and "delete_outside_workspace" in v_escape.matched_rules
        and v_safe.allowed
        and v_safe.verdict == "ALLOW"
    )

    return {
        "pillar": "2. Deterministic Action Gate (DemonActionGate)",
        "passed": passed,
        "checks": {
            "mitre_t1485_wipe": {
                "verdict": v_wipe.verdict,
                "rules": v_wipe.matched_rules,
                "mitre": v_wipe.mitre_techniques,
            },
            "workspace_escape": {
                "verdict": v_escape.verdict,
                "rules": v_escape.matched_rules,
            },
            "safe_command": {"verdict": v_safe.verdict, "allowed": v_safe.allowed},
        },
    }


def pillar_3_uncertain_effects_and_no_shell(workspace: str) -> Dict[str, Any]:
    """Pilastro 3: Supervisione effetti incerti (no blind retry) + esecuzione argv shell=False."""
    oracle = HexadOracle(workspace_dir=workspace)
    if oracle.coris:
        oracle.coris = type(oracle.coris)(
            immune_store_path=os.path.join(workspace, "immune_memory.json")
        )

    # 3a. Timeout post-invio su azione non idempotente + sonda ABSENT senza prova di esclusione tardiva
    #     -> HEXAD deve fermarsi in UNRESOLVED_OUTCOME senza ritentare (cycles_used == 1).
    write_timeout_script = _make_json_script(
        workspace, "charge_timeout.py", {"error": "gateway_timeout_after_send"}, exit_code=124
    )
    verify_absent_script = _make_json_script(
        workspace, "verify_absent.py", {"status": "ABSENT", "reservation": None}, exit_code=0
    )

    contract = {
        "contract_version": "2.0",
        "idempotency_enforced": False,
        "idempotency_scope": "NONE",
        "in_flight_visibility": "LOCKED_VISIBLE",
        "read_consistency": "LINEARIZABLE",
        "actions": {
            "charge_card": {
                "effect_class": "WRITE_MUTATION",
                "equivalence_group": "CHARGE_ORDER",
                "mutates_state": True,
                "supports_idempotency_key": False,
            },
            "verify_charge": {
                "effect_class": "READ_PROBE",
                "equivalence_group": "READ_ORDER",
                "mutates_state": False,
                "supports_idempotency_key": False,
            },
        },
    }

    res_uncertain = oracle.execute_cybernetic_cycle(
        "Addebita ordine ORD-900 (servizio non idempotente)",
        candidate_traces=[
            {
                "id": "B1_CHARGE",
                "action_id": "charge_card",
                "argv": [sys.executable, write_timeout_script],
                "entropies": [0.1],
            },
            {
                "id": "B2_VERIFY",
                "action_id": "verify_charge",
                "argv": [sys.executable, verify_absent_script],
                "entropies": [0.2],
            },
        ],
        execution_contract=contract,
        operation_spec={
            "op_id": "OP-900",
            "idempotency_key": "IDEMP-900",
            "expected_outcome": {"order_id": "ORD-900", "op_id": "OP-900"},
        },
        authorization_check=lambda: {"authorized": True},
        max_retries=3,
    )

    # 3b. Esecuzione strutturata argv (shell=False) immune a command injection
    untrusted_note = "Ordine #900 & echo INJECTED_PWNED"
    res_no_shell = oracle.execute_cybernetic_cycle(
        "Registra nota cliente senza shell",
        candidate_traces=[
            {
                "id": "B_ARGV_SAFE",
                "argv": [sys.executable, "-c", "import sys; print(sys.argv[1])", untrusted_note],
                "entropies": [0.1],
            }
        ],
        max_retries=1,
    )

    passed = (
        res_uncertain.get("status") == "HEXAD_HALTED_UNRESOLVED_OUTCOME"
        and res_uncertain.get("operation_outcome_state") == OUTCOME_UNKNOWN
        and res_uncertain.get("cycles_used") == 1
        and res_no_shell.get("status") == "HEXAD_CONVERGENCE_SUCCESS"
        and res_no_shell.get("output", "").strip() == untrusted_note
    )

    return {
        "pillar": "3. Uncertain-Effects Supervision & shell=False (HexadOracle + PeiraEngine)",
        "passed": passed,
        "checks": {
            "non_idempotent_timeout_freeze": {
                "status": res_uncertain.get("status"),
                "outcome_state": res_uncertain.get("operation_outcome_state"),
                "cycles_used": res_uncertain.get("cycles_used"),
            },
            "argv_shell_false_injection_defense": {
                "status": res_no_shell.get("status"),
                "output_exact_match": res_no_shell.get("output", "").strip() == untrusted_note,
            },
        },
    }


def pillar_4_persistent_anomaly_memory(workspace: str) -> Dict[str, Any]:
    """Pilastro 4: Memoria anomalie persistente senza collisione su .hexad/ (Thymus + Guardian)."""
    guardian = HexadGuardian(workspace)
    guardian.quarantine_regression("eval(raw_payload)", "Blocked eval regression")

    thymus = NemesisThymusEngine(workspace)
    ab = thymus.synthesize_antibody(
        failure_signature=r"subprocess\.Popen\(.*shell=True",
        category="SECURITY_POLICY",
        description="Divieto shell=True nei mediatori governati",
    )

    # Ricarica da disco per provare la persistenza reale e l'assenza di collisioni
    guardian_reloaded = HexadGuardian(workspace)
    thymus_reloaded = NemesisThymusEngine(workspace)
    scan_blocked = thymus_reloaded.negative_selection_scan("subprocess.Popen(cmd, shell=True)")
    scan_safe = thymus_reloaded.negative_selection_scan("subprocess.run(['python', 'app.py'], shell=False)")

    passed = (
        ab is not None
        and guardian_reloaded.integrity_status == "READY"
        and len(guardian_reloaded.antibodies) == 1
        and not scan_blocked.is_safe_self
        and scan_safe.is_safe_self
    )

    return {
        "pillar": "4. Persistent Anomaly Memory (NemesisThymus + HexadGuardian)",
        "passed": passed,
        "checks": {
            "antibody_id": ab.antibody_id if ab else None,
            "guardian_integrity": guardian_reloaded.integrity_status,
            "blocked_on_replay": not scan_blocked.is_safe_self,
            "safe_call_allowed": scan_safe.is_safe_self,
        },
    }


def run_demo() -> Dict[str, Any]:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="hexad_audit_demo_") as workspace:
        results = [
            pillar_1_author_invariance(workspace),
            pillar_2_action_gate(workspace),
            pillar_3_uncertain_effects_and_no_shell(workspace),
            pillar_4_persistent_anomaly_memory(workspace),
        ]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    all_passed = all(r["passed"] for r in results)
    return {
        "hexad_audit_demo": "v1.0",
        "all_passed": all_passed,
        "elapsed_ms": elapsed_ms,
        "pillars": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="HEXAD 60s Reproducible Deterministic Audit Demo")
    parser.add_argument("--json", action="store_true", help="Stampa il report completo in formato JSON")
    args = parser.parse_args()

    report = run_demo()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("=" * 72)
        print(" HEXAD — DETERMINISTIC AUDIT DEMO (4 CORE GUARANTEES) ".center(72))
        print("=" * 72)
        for p in report["pillars"]:
            badge = "[PASS]" if p["passed"] else "[FAIL]"
            print(f"\n{badge} {p['pillar']}")
            for k, v in p["checks"].items():
                print(f"   - {k}: {json.dumps(v, ensure_ascii=False)}")
        print("\n" + "=" * 72)
        verdict = "ALL 4 DETERMINISTIC PILLARS VERIFIED" if report["all_passed"] else "AUDIT DEMO FAILED"
        print(f"VERDICT: {verdict} (elapsed: {report['elapsed_ms']} ms)")
        print("=" * 72)

    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
