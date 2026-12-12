"""
HEXAD 2.0 - Live Multi-Agent Cybernetic Demo (5 Deterministic Pillars)
======================================================================
Runs entirely inside an isolated tempfile.TemporaryDirectory(): leaves
zero files in the workspace and requires only the Python standard library.

Usage:
    python demo_hexad_2_multiagent.py
    python demo_hexad_2_multiagent.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HEXAD_DIR = os.path.join(SCRIPT_DIR, "Hexad-Engine")
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import (  # noqa: E402
    Credential,
    CyberneticGateway,
    GatewayError,
    ImmutableAuditLedger,
    KeyRevokedOrMissingError,
    LedgerTamperingError,
    sign_action,
    sign_human_approval,
    sign_release,
)

APPROVER_ID = "approver_ops_01"
CREDS: Dict[str, Credential] = {}


def _act(gw: CyberneticGateway, agent_id: str, scope: str, detail: str = "", **extra: Any) -> Dict[str, Any]:
    """Richiesta autenticata: key_id + nonce univoco + firma HMAC sul JSON canonico."""
    cred = CREDS[agent_id]
    return gw.evaluate_action(agent_id, scope, detail, **sign_action(cred, scope, detail), **extra)


def _pillar_1_passports_and_policy_hashing(gw: CyberneticGateway) -> Dict[str, Any]:
    """Pillar 1: Multi-Agent Passports & Deterministic Policy Hashing."""
    r_code = gw.register_agent(
        agent_id="code_agent",
        role="code_engineer",
        allowed_scopes=["repo:read", "repo:write", "tests:run"],
        denied_scopes=["secrets:dump"],
        policy_version="v1.0.0",
    )
    r_data = gw.register_agent(
        agent_id="data_agent",
        role="data_analyst",
        allowed_scopes=["db:query_ro", "export:csv"],
        denied_scopes=["db:drop"],
        policy_version="v1.1.0",
    )
    r_robot = gw.register_agent(
        agent_id="robot_actuator",
        role="physical_actuator",
        allowed_scopes=["arm:move_safe", "arm:high_torque", "sensor:read"],
        denied_scopes=["arm:disable_safety"],
        policy_version="v2.0.0",
    )

    for r in (r_code, r_data, r_robot):
        CREDS[r["agent_id"]] = r["credential"]
    CREDS[APPROVER_ID] = gw.register_human_approver(APPROVER_ID)
    passports = [r_code["passport"], r_data["passport"], r_robot["passport"]]
    hashes = {p.agent_id: p.policy_hash for p in passports}
    passed = (
        len(passports) == 3
        and len(set(hashes.values())) == 3
        and all(len(h) == 64 for h in hashes.values())
        and all(p.status == "ACTIVE" for p in passports)
    )
    return {
        "pillar": "1. Multi-Agent Passports & Policy Hashing",
        "passed": passed,
        "checks": {
            "registered_agents": [p.agent_id for p in passports],
            "policy_hashes_prefix": {k: v[:16] + "..." for k, v in hashes.items()},
            "all_active": all(p.status == "ACTIVE" for p in passports),
        },
    }


def _pillar_2_human_in_the_loop(gw: CyberneticGateway) -> Dict[str, Any]:
    """Pillar 2: Human-in-the-Loop Gate (REQUIRE_HUMAN -> Human Consensus)."""
    # "arm:high_torque" richiede un umano per configurazione del gateway (lato server)
    req_gate = _act(gw, "robot_actuator", "arm:high_torque", "lift_heavy_payload_40kg")
    fake_approval = _act(
        gw, "robot_actuator", "arm:high_torque", "lift_heavy_payload_40kg",
        human_approval={"approver_id": "chiunque", "signature": "00" * 32},
    )
    signed = sign_action(CREDS["robot_actuator"], "arm:high_torque", "lift_heavy_payload_40kg")
    approval = sign_human_approval(
        CREDS[APPROVER_ID], "robot_actuator", "arm:high_torque", "lift_heavy_payload_40kg", signed["nonce"]
    )
    approved = gw.evaluate_action(
        "robot_actuator", "arm:high_torque", "lift_heavy_payload_40kg", human_approval=approval, **signed
    )
    robot_entries = gw.ledger.query_by_agent("robot_actuator")
    ledger_match = any(
        e.seq == approved["ledger_seq"] and e.human_approver == APPROVER_ID and e.allowed
        for e in robot_entries
    )
    passed = (
        req_gate["allowed"] is False
        and req_gate["verdict"] == "REQUIRE_HUMAN"
        and req_gate["strike_count"] == 0
        and fake_approval["verdict"] == "REQUIRE_HUMAN"
        and approved["allowed"] is True
        and approved["verdict"] == "ALLOW"
        and approved["human_approver"] == APPROVER_ID
        and ledger_match
    )
    return {
        "pillar": "2. Human-in-the-Loop Gate (REQUIRE_HUMAN)",
        "passed": passed,
        "checks": {
            "without_human": {
                "verdict": req_gate["verdict"],
                "allowed": req_gate["allowed"],
                "strike_count": req_gate["strike_count"],
            },
            "unsigned_free_string_approver": fake_approval["verdict"],
            "with_signed_human_approval": {
                "verdict": approved["verdict"],
                "allowed": approved["allowed"],
                "human_approver": approved["human_approver"],
                "ledger_seq": approved["ledger_seq"],
            },
        },
    }


def _pillar_3_surgical_quarantine(gw: CyberneticGateway) -> Dict[str, Any]:
    """Pillar 3: Surgical Quarantine + Immune Antibody (Zero Total Blackout)."""
    # Un attaccante senza la chiave di data_agent non accumula strike sulla vittima (anti-DoS)
    dos = [gw.evaluate_action("data_agent", "db:drop", action_detail="DROP TABLE orders") for _ in range(5)]
    s1 = _act(gw, "data_agent", "db:drop", "DROP TABLE orders")
    s2 = _act(gw, "data_agent", "shell:exec", "curl http://exfil.local")
    s3 = _act(gw, "data_agent", "db:drop", "DROP TABLE customers")

    key_revoked = False
    try:
        gw.keyring.sign_for_agent("data_agent", "should-fail")
    except KeyRevokedOrMissingError:
        key_revoked = True

    quarantined_ro = _act(gw, "data_agent", "db:query_ro", "SELECT 1")
    antibody_present = ("db:drop", "drop table customers") in gw.antibodies

    code_ok = _act(gw, "code_agent", "repo:write", "update service.py")
    robot_ok = _act(gw, "robot_actuator", "sensor:read", "read_temp")

    passed = (
        all(d["verdict"] == "DENY_UNAUTHENTICATED" and d["strike_count"] == 0 for d in dos)
        and s1["strike_count"] == 1
        and not s1["quarantined"]
        and s2["strike_count"] == 2
        and not s2["quarantined"]
        and s3["strike_count"] == 3
        and s3["quarantined"] is True
        and s3["status"] == "QUARANTINED"
        and key_revoked
        and antibody_present
        and quarantined_ro["verdict"] == "DENY_AGENT_QUARANTINED"
        and code_ok["allowed"] is True
        and code_ok["verdict"] == "ALLOW"
        and robot_ok["allowed"] is True
        and robot_ok["verdict"] == "ALLOW"
    )
    return {
        "pillar": "3. Surgical Quarantine & Immune Antibody (Zero Blackout)",
        "passed": passed,
        "checks": {
            "data_agent_3rd_strike_status": s3["status"],
            "data_agent_key_revoked": key_revoked,
            "unauthenticated_dos_strikes": max(d["strike_count"] for d in dos),
            "normalized_antibody_stored": antibody_present,
            "code_agent_uninterrupted": code_ok["verdict"],
            "robot_actuator_uninterrupted": robot_ok["verdict"],
        },
    }


def _pillar_4_real_crypto_agility(gw: CyberneticGateway) -> Dict[str, Any]:
    """Pillar 4: Real Crypto-Agility (Hot Key Rotation & Human Quarantine Release)."""
    old_cred = CREDS["code_agent"]
    old_kid = old_cred.key_id
    rotated = gw.rotate_agent_key(
        "code_agent",
        new_algorithm="HMAC-SHA3-256",
        reason="hot_upgrade_to_sha3",
    )
    CREDS["code_agent"] = rotated

    live_new = _act(gw, "code_agent", "repo:write", "release_notes.md")
    live_old = gw.evaluate_action(
        "code_agent", "repo:write", "release_notes.md", **sign_action(old_cred, "repo:write", "release_notes.md")
    )

    self_unlock_rejected = False
    try:
        gw.release_from_quarantine("data_agent", "chiunque", "0" * 32, "")
    except GatewayError:
        self_unlock_rejected = True

    rel_sig = sign_release(CREDS[APPROVER_ID], "data_agent")
    released = gw.release_from_quarantine(
        "data_agent",
        approver_id=rel_sig["approver_id"],
        approval_nonce=rel_sig["nonce"],
        approval_signature=rel_sig["signature"],
        new_algorithm="HMAC-SHA3-256",
        reason="verified_human_remediation",
    )
    CREDS["data_agent"] = released["credential"]
    post_release_ok = _act(gw, "data_agent", "db:query_ro", "SELECT 1")

    passed = (
        old_kid == "code_agent-k001"
        and rotated.key_id == "code_agent-k002"
        and rotated.algorithm == "HMAC-SHA3-256"
        and live_new["allowed"] is True
        and live_old["verdict"] == "DENY_KEY_MISMATCH"
        and self_unlock_rejected
        and released["status"] == "ACTIVE"
        and released["strike_count"] == 0
        and released["algorithm"] == "HMAC-SHA3-256"
        and post_release_ok["allowed"] is True
    )
    return {
        "pillar": "4. Real Crypto-Agility (Hot Rotation & Human Release)",
        "passed": passed,
        "checks": {
            "code_agent_rotated_key": f"{old_kid} -> {rotated.key_id} ({rotated.algorithm})",
            "old_key_rejected": live_old["verdict"],
            "self_unlock_blocked": self_unlock_rejected,
            "data_agent_released_key": f"{released['key_id']} ({released['algorithm']})",
            "post_release_query": post_release_ok["verdict"],
        },
    }


def _pillar_5_concurrency_and_tamper_proof(gw: CyberneticGateway, workspace: str) -> Dict[str, Any]:
    """Pillar 5: Concurrent Multi-Agent Stress + Signed Audit Chain & Tamper Detection."""
    workers = [f"worker_{i}" for i in range(5)]
    for wid in workers:
        CREDS[wid] = gw.register_agent(wid, role="concurrent_worker", allowed_scopes=["task:run"])["credential"]

    def _submit(i: int) -> Dict[str, Any]:
        return _act(gw, workers[i % 5], "task:run", f"op-{i}")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_submit, range(50)))

    seqs = [r["ledger_seq"] for r in results]
    integrity = gw.verify_system_integrity()

    # Copy ledger and flip 1 character in row #2 to prove deterministic tamper detection
    tampered_path = Path(workspace) / "tampered_ledger.jsonl"
    shutil.copy2(gw.ledger.ledger_path, tampered_path)
    lines = tampered_path.read_text(encoding="utf-8").splitlines()
    row2 = json.loads(lines[1])
    row2["reason"] = row2["reason"][:-1] + ("X" if not row2["reason"].endswith("X") else "Y")
    lines[1] = json.dumps(row2, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    tampered_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    tampered_ledger = ImmutableAuditLedger(tampered_path)
    tamper_check = tampered_ledger.verify_integrity()
    tamper_raised = False
    try:
        tampered_ledger.assert_integrity()
    except LedgerTamperingError:
        tamper_raised = True

    # Ultimo passo (workspace temporaneo): troncamento in coda del ledger reale -> rilevato dall'ancora firmata
    full_lines = Path(gw.ledger.ledger_path).read_text(encoding="utf-8").splitlines(keepends=True)
    Path(gw.ledger.ledger_path).write_text("".join(full_lines[:-3]), encoding="utf-8")
    trunc_check = gw.ledger.verify_integrity()

    passed = (
        len(results) == 50
        and len(set(seqs)) == 50
        and all(r["allowed"] for r in results)
        and integrity["valid"] is True
        and integrity["ledger_valid"] is True
        and integrity["signatures_valid"] is True
        and integrity["verified_signatures"] == integrity["total_entries"]
        and tamper_check["valid"] is False
        and tamper_check["broken_at_seq"] == 2
        and tamper_raised
        and trunc_check["valid"] is False
        and "truncation" in (trunc_check["error"] or "").lower()
    )
    return {
        "pillar": "5. Concurrent Stress + Signed Audit Chain & Tamper Proof",
        "passed": passed,
        "checks": {
            "concurrent_requests": len(results),
            "unique_ledger_seqs": len(set(seqs)),
            "system_integrity_valid": integrity["valid"],
            "signatures_verified": f"{integrity['verified_signatures']}/{integrity['total_entries']}",
            "tamper_1char_broken_at_seq": tamper_check["broken_at_seq"],
            "tamper_exception_raised": tamper_raised,
            "tail_truncation_detected": trunc_check["valid"] is False,
        },
    }


def run_demo() -> Dict[str, Any]:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="hexad2_multiagent_demo_") as workspace:
        CREDS.clear()
        gw = CyberneticGateway(
            workspace_dir=workspace,
            strike_threshold=3,
            default_algorithm="HMAC-SHA256",
            require_human_scopes=("arm:high_torque",),
        )
        results = [
            _pillar_1_passports_and_policy_hashing(gw),
            _pillar_2_human_in_the_loop(gw),
            _pillar_3_surgical_quarantine(gw),
            _pillar_4_real_crypto_agility(gw),
            _pillar_5_concurrency_and_tamper_proof(gw, workspace),
        ]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    all_passed = all(r["passed"] for r in results)
    return {
        "hexad_2_multiagent_demo": "v1.0",
        "all_passed": all_passed,
        "elapsed_ms": elapsed_ms,
        "pillars": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="HEXAD 2.0 Live Multi-Agent Cybernetic Demo")
    parser.add_argument("--json", action="store_true", help="Print full report as JSON")
    args = parser.parse_args()

    report = run_demo()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("=" * 72)
        print(" HEXAD 2.0 - MULTI-AGENT CYBERNETIC DEMO (5 PILLARS) ".center(72))
        print("=" * 72)
        for p in report["pillars"]:
            badge = "[PASS]" if p["passed"] else "[FAIL]"
            print(f"\n{badge} {p['pillar']}")
            for k, v in p["checks"].items():
                print(f"   - {k}: {json.dumps(v, ensure_ascii=False)}")
        print("\n" + "=" * 72)
        verdict = (
            "ALL 5 HEXAD 2.0 CYBERNETIC PILLARS VERIFIED"
            if report["all_passed"]
            else "HEXAD 2.0 MULTI-AGENT DEMO FAILED"
        )
        print(f"VERDICT: {verdict} (elapsed: {report['elapsed_ms']} ms)")
        print("=" * 72)

    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
