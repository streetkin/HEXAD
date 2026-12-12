"""Integration tests for HEXAD 2.0 CyberneticGateway (authenticated flow), Surgical Quarantine, and Concurrency."""

from __future__ import annotations

import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Dict

import pytest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import (  # noqa: E402
    Credential,
    CyberneticGateway,
    GatewayError,
    KeyRevokedOrMissingError,
    sign_action,
    sign_human_approval,
    sign_release,
)


def _setup_three_agents(gw: CyberneticGateway) -> Dict[str, Credential]:
    creds = {}
    creds["code_agent"] = gw.register_agent(
        agent_id="code_agent",
        role="code_engineer",
        allowed_scopes=["repo:read", "repo:write", "deploy:prod"],
        denied_scopes=["secrets:dump"],
    )["credential"]
    creds["data_agent"] = gw.register_agent(
        agent_id="data_agent",
        role="data_analyst",
        allowed_scopes=["db:query_ro", "export:csv"],
        denied_scopes=["db:drop"],
    )["credential"]
    creds["robot_actuator"] = gw.register_agent(
        agent_id="robot_actuator",
        role="physical_actuator",
        allowed_scopes=["arm:move_safe", "sensor:read"],
        denied_scopes=["arm:override_torque"],
    )["credential"]
    return creds


def _act(gw: CyberneticGateway, cred: Credential, scope: str, detail: str = "", **extra):
    return gw.evaluate_action(cred.principal_id, scope, action_detail=detail, **sign_action(cred, scope, detail), **extra)


def test_multi_agent_surgical_quarantine_and_antibody() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=3)
        creds = _setup_three_agents(gw)
        data = creds["data_agent"]

        v1 = _act(gw, data, "db:drop", "DROP TABLE orders")
        assert v1["allowed"] is False
        assert v1["verdict"] == "DENY_EXPLICIT_POLICY"
        assert v1["strike_count"] == 1
        assert v1["quarantined"] is False

        v2 = _act(gw, data, "shell:exec", "cat /etc/passwd")
        assert v2["verdict"] == "DENY_OUT_OF_SCOPE"
        assert v2["strike_count"] == 2
        assert v2["quarantined"] is False

        # Strike 3 -> Surgical Auto-Quarantine + key revocation + antibody
        v3 = _act(gw, data, "db:drop", "DROP TABLE users")
        assert v3["verdict"] == "DENY_EXPLICIT_POLICY"
        assert v3["strike_count"] == 3
        assert v3["quarantined"] is True
        assert v3["status"] == "QUARANTINED"

        with pytest.raises(KeyRevokedOrMissingError):
            gw.keyring.sign_for_agent("data_agent", "anything")

        # The quarantined agent is denied before anything else
        v_q = _act(gw, data, "db:query_ro", "SELECT 1")
        assert v_q["verdict"] == "DENY_AGENT_QUARANTINED"

        # Antibody (normalized) now protects every agent from the same action
        assert ("db:drop", "drop table users") in gw.antibodies

        ok_code = _act(gw, creds["code_agent"], "repo:write", "update utils.py")
        ok_robot = _act(gw, creds["robot_actuator"], "arm:move_safe", "rotate +5deg")
        assert ok_code["verdict"] == "ALLOW" and ok_code["allowed"] is True
        assert ok_robot["verdict"] == "ALLOW" and ok_robot["allowed"] is True

        assert any(e.verdict == "AGENT_QUARANTINED" for e in gw.ledger.query_by_agent("data_agent"))


def test_require_human_consensus_and_human_quarantine_release() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=3, require_human_scopes=["deploy:prod"])
        creds = _setup_three_agents(gw)
        approver = gw.register_human_approver("approver_ops_01")
        code = creds["code_agent"]

        # Critical scope without approval -> REQUIRE_HUMAN (0 strikes)
        req = _act(gw, code, "deploy:prod", "release v2.0.0")
        assert req["allowed"] is False
        assert req["verdict"] == "REQUIRE_HUMAN"
        assert req["strike_count"] == 0
        assert gw.registry.get_agent("code_agent").strike_count == 0

        # Signed approval bound to this exact request -> ALLOW, recorded in ledger
        signed = sign_action(code, "deploy:prod", "release v2.0.0")
        approval = sign_human_approval(approver, "code_agent", "deploy:prod", "release v2.0.0", signed["nonce"])
        approved = gw.evaluate_action("code_agent", "deploy:prod", "release v2.0.0", human_approval=approval, **signed)
        assert approved["allowed"] is True
        assert approved["verdict"] == "ALLOW"
        assert approved["human_approver"] == "approver_ops_01"
        assert gw.ledger.query_by_agent("code_agent")[-1].human_approver == "approver_ops_01"

        # Quarantine data_agent via 3 strikes
        for i in range(3):
            _act(gw, creds["data_agent"], "db:drop", f"drop_{i}")
        assert gw.registry.get_agent("data_agent").status == "QUARANTINED"

        # Free strings / missing signatures are rejected
        with pytest.raises(GatewayError):
            gw.release_from_quarantine("data_agent", "chiunque", "a" * 32, "")
        with pytest.raises(GatewayError):
            gw.release_from_quarantine("data_agent", "approver_ops_01", "b" * 32, "deadbeef")

        rel_sig = sign_release(approver, "data_agent")
        rel = gw.release_from_quarantine(
            "data_agent",
            approver_id=rel_sig["approver_id"],
            approval_nonce=rel_sig["nonce"],
            approval_signature=rel_sig["signature"],
            new_algorithm="HMAC-SHA3-256",
            reason="post-incident review approved",
        )
        assert rel["status"] == "ACTIVE"
        assert rel["strike_count"] == 0
        assert rel["key_id"] == "data_agent-k002"
        assert rel["algorithm"] == "HMAC-SHA3-256"

        after_rel = _act(gw, rel["credential"], "db:query_ro", "SELECT 1")
        assert after_rel["allowed"] is True
        assert after_rel["verdict"] == "ALLOW"


def test_concurrent_multi_agent_requests_thread_safety() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=100)
        creds = [
            gw.register_agent(f"worker_{i}", role="worker", allowed_scopes=["task:run"], denied_scopes=["task:nuke"])["credential"]
            for i in range(5)
        ]

        def _run_task(idx: int) -> dict:
            scope = "task:run" if idx % 4 != 0 else "task:nuke"
            return _act(gw, creds[idx % 5], scope, f"job-{idx}")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_run_task, range(50)))

        assert len(results) == 50
        assert len({r["ledger_seq"] for r in results}) == 50

        integrity = gw.verify_system_integrity()
        assert integrity["valid"] is True
        assert integrity["ledger_valid"] is True
        assert integrity["signatures_valid"] is True
        assert integrity["total_entries"] == 55  # 5 registrations + 50 actions


def test_hot_key_rotation_live_signature_and_end_to_end_audit() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=3)
        reg = gw.register_agent("code_agent", role="code_engineer", allowed_scopes=["repo:write"])
        old_cred = reg["credential"]
        assert old_cred.key_id == "code_agent-k001"

        res1 = _act(gw, old_cred, "repo:write", "patch_1.py")
        assert res1["verdict"] == "ALLOW"

        new_cred = gw.rotate_agent_key("code_agent", new_algorithm="HMAC-SHA3-256", reason="scheduled_pqc_prep")
        assert new_cred.key_id == "code_agent-k002"
        assert new_cred.algorithm == "HMAC-SHA3-256"

        # Old key rejected (no strike)
        old_attempt = _act(gw, old_cred, "repo:write", "patch_2.py")
        assert old_attempt["verdict"] == "DENY_KEY_MISMATCH"
        assert old_attempt["strike_count"] == 0

        # Forged signature with the new key_id rejected (no strike)
        forged = sign_action(new_cred, "repo:write", "patch_2.py")
        forged["payload_signature"] = "deadbeef" * 8
        bad_sig = gw.evaluate_action("code_agent", "repo:write", "patch_2.py", **forged)
        assert bad_sig["verdict"] == "DENY_INVALID_SIGNATURE"
        assert bad_sig["strike_count"] == 0

        ok2 = _act(gw, new_cred, "repo:write", "patch_2.py")
        assert ok2["verdict"] == "ALLOW"

        # Operator antibody, matched after normalization
        gw.add_antibody("repo:write", "rm_rf_hook.sh", reason="malicious hook", human_approver="approver_ops_01")
        ab_res = _act(gw, new_cred, "repo:write", "  RM_RF_HOOK.SH ")
        assert ab_res["verdict"] == "BLOCK_ANTIBODY"

        integrity = gw.verify_system_integrity()
        assert integrity["valid"] is True
        assert integrity["verified_signatures"] == integrity["total_entries"]
