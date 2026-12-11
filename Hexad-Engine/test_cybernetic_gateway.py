"""Integration tests for HEXAD 2.0 CyberneticGateway, Surgical Quarantine, and Concurrency."""

from __future__ import annotations

import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import pytest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import (  # noqa: E402
    CyberneticGateway,
    GatewayError,
    KeyRevokedOrMissingError,
)


def _setup_three_agents(gw: CyberneticGateway) -> None:
    gw.register_agent(
        agent_id="code_agent",
        role="code_engineer",
        allowed_scopes=["repo:read", "repo:write", "deploy:prod"],
        denied_scopes=["secrets:dump"],
    )
    gw.register_agent(
        agent_id="data_agent",
        role="data_analyst",
        allowed_scopes=["db:query_ro", "export:csv"],
        denied_scopes=["db:drop"],
    )
    gw.register_agent(
        agent_id="robot_actuator",
        role="physical_actuator",
        allowed_scopes=["arm:move_safe", "sensor:read"],
        denied_scopes=["arm:override_torque"],
    )


def test_multi_agent_surgical_quarantine_and_antibody() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=3)
        _setup_three_agents(gw)

        # Strike 1 & 2 for data_agent
        v1 = gw.evaluate_action("data_agent", "db:drop", action_detail="DROP TABLE orders")
        assert v1["allowed"] is False
        assert v1["verdict"] == "DENY_EXPLICIT_POLICY"
        assert v1["strike_count"] == 1
        assert v1["quarantined"] is False

        v2 = gw.evaluate_action("data_agent", "shell:exec", action_detail="cat /etc/passwd")
        assert v2["allowed"] is False
        assert v2["verdict"] == "DENY_OUT_OF_SCOPE"
        assert v2["strike_count"] == 2
        assert v2["quarantined"] is False

        # Strike 3 -> Surgical Auto-Quarantine + key revocation + antibody
        v3 = gw.evaluate_action("data_agent", "db:drop", action_detail="DROP TABLE users")
        assert v3["allowed"] is False
        assert v3["verdict"] == "DENY_EXPLICIT_POLICY"
        assert v3["strike_count"] == 3
        assert v3["quarantined"] is True
        assert v3["status"] == "QUARANTINED"

        # data_agent's key was revoked and cannot sign
        with pytest.raises(KeyRevokedOrMissingError):
            gw.keyring.sign_for_agent("data_agent", "anything")

        # Retrying the blocked detail hits BLOCK_ANTIBODY; allowed scope hits DENY_AGENT_QUARANTINED
        v_ab = gw.evaluate_action("data_agent", "db:drop", action_detail="DROP TABLE users")
        assert v_ab["verdict"] == "BLOCK_ANTIBODY"
        v_q = gw.evaluate_action("data_agent", "db:query_ro", action_detail="SELECT 1")
        assert v_q["verdict"] == "DENY_AGENT_QUARANTINED"

        # Other two agents remain 100% operational
        ok_code = gw.evaluate_action("code_agent", "repo:write", action_detail="update utils.py")
        ok_robot = gw.evaluate_action("robot_actuator", "arm:move_safe", action_detail="rotate +5deg")
        assert ok_code["allowed"] is True
        assert ok_code["verdict"] == "ALLOW"
        assert ok_robot["allowed"] is True
        assert ok_robot["verdict"] == "ALLOW"

        # Dedicated AGENT_QUARANTINED event recorded in ledger
        data_events = gw.ledger.query_by_agent("data_agent")
        assert any(e.verdict == "AGENT_QUARANTINED" for e in data_events)


def test_require_human_consensus_and_human_quarantine_release() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=3)
        _setup_three_agents(gw)

        # Critical scope without human_approver -> REQUIRE_HUMAN (0 strikes!)
        req = gw.evaluate_action(
            "code_agent",
            "deploy:prod",
            action_detail="release v2.0.0",
            require_human_scopes=("deploy:prod",),
        )
        assert req["allowed"] is False
        assert req["verdict"] == "REQUIRE_HUMAN"
        assert req["strike_count"] == 0
        assert gw.registry.get_agent("code_agent").strike_count == 0

        # Same action with human_approver -> ALLOW and recorded in ledger
        approved = gw.evaluate_action(
            "code_agent",
            "deploy:prod",
            action_detail="release v2.0.0",
            require_human_scopes=("deploy:prod",),
            human_approver="raffaele.ditullo",
        )
        assert approved["allowed"] is True
        assert approved["verdict"] == "ALLOW"
        assert approved["human_approver"] == "raffaele.ditullo"
        entries = gw.ledger.query_by_agent("code_agent")
        assert entries[-1].human_approver == "raffaele.ditullo"

        # Quarantine data_agent via 3 strikes
        for i in range(3):
            gw.evaluate_action("data_agent", "db:drop", action_detail=f"drop_{i}")
        assert gw.registry.get_agent("data_agent").status == "QUARANTINED"

        # Cannot release without human_approver
        with pytest.raises(GatewayError):
            gw.release_from_quarantine("data_agent", human_approver="")
        with pytest.raises(GatewayError):
            gw.release_from_quarantine("data_agent", human_approver="   ")

        # Release with human_approver and new algorithm -> ACTIVE, strike_count=0, new key
        rel = gw.release_from_quarantine(
            "data_agent",
            human_approver="raffaele.ditullo",
            new_algorithm="HMAC-SHA3-256",
            reason="post-incident review approved",
        )
        assert rel["status"] == "ACTIVE"
        assert rel["strike_count"] == 0
        assert rel["key_id"] == "data_agent-k002"
        assert rel["algorithm"] == "HMAC-SHA3-256"

        # Allowed scope now succeeds again
        after_rel = gw.evaluate_action("data_agent", "db:query_ro", action_detail="SELECT 1")
        assert after_rel["allowed"] is True
        assert after_rel["verdict"] == "ALLOW"


def test_concurrent_multi_agent_requests_thread_safety() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=100)
        agent_ids = [f"worker_{i}" for i in range(5)]
        for aid in agent_ids:
            gw.register_agent(aid, role="worker", allowed_scopes=["task:run"], denied_scopes=["task:nuke"])

        def _run_task(idx: int) -> dict:
            aid = agent_ids[idx % 5]
            scope = "task:run" if idx % 4 != 0 else "task:nuke"
            return gw.evaluate_action(aid, scope, action_detail=f"job-{idx}")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_run_task, range(50)))

        assert len(results) == 50
        seqs = [r["ledger_seq"] for r in results]
        assert len(set(seqs)) == 50

        integrity = gw.verify_system_integrity()
        assert integrity["valid"] is True
        assert integrity["ledger_valid"] is True
        assert integrity["signatures_valid"] is True
        assert integrity["total_entries"] == 55  # 5 registrations + 50 actions


def test_hot_key_rotation_live_signature_and_end_to_end_audit() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        gw = CyberneticGateway(workspace_dir=tmp_dir, strike_threshold=3)
        reg = gw.register_agent("code_agent", role="code_engineer", allowed_scopes=["repo:write"])
        old_kid = reg["key_id"]
        assert old_kid == "code_agent-k001"

        # Valid signed payload with k001
        payload1 = "code_agent:repo:write:patch_1.py"
        sig1 = gw.keyring.sign_for_agent("code_agent", payload1)
        res1 = gw.evaluate_action(
            "code_agent",
            "repo:write",
            action_detail="patch_1.py",
            key_id=sig1["key_id"],
            payload_signature=sig1["signature"],
        )
        assert res1["allowed"] is True
        assert res1["verdict"] == "ALLOW"

        # Hot rotation to HMAC-SHA3-256
        new_key = gw.rotate_agent_key("code_agent", new_algorithm="HMAC-SHA3-256", reason="scheduled_pqc_prep")
        assert new_key.key_id == "code_agent-k002"
        assert new_key.algorithm == "HMAC-SHA3-256"

        # Old key_id rejected
        old_attempt = gw.evaluate_action(
            "code_agent",
            "repo:write",
            action_detail="patch_2.py",
            key_id=old_kid,
        )
        assert old_attempt["allowed"] is False
        assert old_attempt["verdict"] == "DENY_KEY_MISMATCH"

        # Invalid signature with new key rejected
        bad_sig = gw.evaluate_action(
            "code_agent",
            "repo:write",
            action_detail="patch_2.py",
            key_id=new_key.key_id,
            payload_signature="deadbeef" * 8,
        )
        assert bad_sig["allowed"] is False
        assert bad_sig["verdict"] == "DENY_INVALID_SIGNATURE"

        # Valid signature with new k002 accepted
        payload2 = "code_agent:repo:write:patch_2.py"
        sig2 = gw.keyring.sign_for_agent("code_agent", payload2)
        ok2 = gw.evaluate_action(
            "code_agent",
            "repo:write",
            action_detail="patch_2.py",
            key_id=sig2["key_id"],
            payload_signature=sig2["signature"],
        )
        assert ok2["allowed"] is True
        assert ok2["verdict"] == "ALLOW"

        # Also test manual antibody addition
        gw.add_antibody("repo:write", "rm_rf_hook.sh", reason="malicious hook", human_approver="raffaele.ditullo")
        ab_res = gw.evaluate_action("code_agent", "repo:write", action_detail="rm_rf_hook.sh")
        assert ab_res["allowed"] is False
        assert ab_res["verdict"] == "BLOCK_ANTIBODY"

        integrity = gw.verify_system_integrity()
        assert integrity["valid"] is True
        assert integrity["ledger_valid"] is True
        assert integrity["signatures_valid"] is True
        assert integrity["verified_signatures"] == integrity["total_entries"]
