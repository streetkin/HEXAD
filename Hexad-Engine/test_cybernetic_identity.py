"""Unit and regression tests for HEXAD 2.0 Multi-Agent Identity & Passport Registry."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import (  # noqa: E402
    AgentIdentityRegistry,
    AgentPassport,
    IdentityError,
    PolicyTamperingError,
)

EXPECTED_DECISION_KEYS = {
    "allowed",
    "verdict",
    "reason",
    "agent_id",
    "role",
    "policy_version",
    "policy_hash",
    "key_id",
    "status",
    "action_scope",
}


def _register_three_agents(registry: AgentIdentityRegistry) -> tuple[AgentPassport, AgentPassport, AgentPassport]:
    code_agent = registry.register_agent(
        agent_id="code_agent",
        role="code_engineer",
        allowed_scopes=["repo:write", "repo:read", "repo:read", "tests:run"],
        denied_scopes=["deploy:prod"],
        policy_version="v1.0.0",
        key_id="key-code-001",
    )
    data_agent = registry.register_agent(
        agent_id="data_agent",
        role="data_analyst",
        allowed_scopes=["db:query_ro", "export:csv"],
        denied_scopes=["db:drop"],
        policy_version="v1.2.0",
        key_id="key-data-001",
    )
    robot_actuator = registry.register_agent(
        agent_id="robot_actuator",
        role="physical_actuator",
        allowed_scopes=["arm:move_safe", "sensor:read"],
        denied_scopes=["arm:override_torque"],
        policy_version="v2.0.0",
        key_id="key-robot-001",
    )
    return code_agent, data_agent, robot_actuator


_KEY = b"k" * 32


def test_register_three_distinct_agents_and_reject_invalid() -> None:
    registry = AgentIdentityRegistry()
    code_agent, data_agent, robot_actuator = _register_three_agents(registry)

    assert len(registry.list_agents()) == 3
    assert registry.get_agent("code_agent") == code_agent
    assert registry.get_agent("data_agent") == data_agent
    assert registry.get_agent("robot_actuator") == robot_actuator

    # Canonical normalization: sorted, deduplicated tuples & 64-char SHA-256 policy_hash
    assert code_agent.allowed_scopes == ("repo:read", "repo:write", "tests:run")
    assert len(code_agent.policy_hash) == 64
    assert code_agent.status == "ACTIVE"
    assert code_agent.strike_count == 0

    # Empty or whitespace agent_id rejected
    with pytest.raises(IdentityError):
        registry.register_agent("", "role", ["scope:a"])
    with pytest.raises(IdentityError):
        registry.register_agent("   ", "role", ["scope:a"])

    # Duplicate agent_id rejected
    with pytest.raises(IdentityError):
        registry.register_agent("code_agent", "duplicate", ["repo:read"])


def test_all_seven_authorize_action_verdicts() -> None:
    registry = AgentIdentityRegistry()
    # Register an agent with an explicit overlap in allowed and denied to verify deny-overrides
    registry.register_agent(
        agent_id="overlap_agent",
        role="hybrid",
        allowed_scopes=["fs:read", "shell:exec"],
        denied_scopes=["shell:exec"],
        policy_version="v1.0.0",
        key_id="key-007",
    )

    # 1. DENY_UNKNOWN_AGENT
    d1 = registry.authorize_action("ghost_agent", "fs:read")
    assert set(d1.keys()) == EXPECTED_DECISION_KEYS
    assert d1["allowed"] is False
    assert d1["verdict"] == "DENY_UNKNOWN_AGENT"

    # 6. ALLOW (matching active agent, matching key_id, allowed & not denied)
    d6 = registry.authorize_action("overlap_agent", "fs:read", key_id="key-007")
    assert set(d6.keys()) == EXPECTED_DECISION_KEYS
    assert d6["allowed"] is True
    assert d6["verdict"] == "ALLOW"

    # 5. DENY_EXPLICIT_POLICY (deny-overrides wins even when scope is also in allowed_scopes)
    d5 = registry.authorize_action("overlap_agent", "shell:exec", key_id="key-007")
    assert set(d5.keys()) == EXPECTED_DECISION_KEYS
    assert d5["allowed"] is False
    assert d5["verdict"] == "DENY_EXPLICIT_POLICY"

    # 7. DENY_OUT_OF_SCOPE (default-deny)
    d7 = registry.authorize_action("overlap_agent", "db:migrate", key_id="key-007")
    assert set(d7.keys()) == EXPECTED_DECISION_KEYS
    assert d7["allowed"] is False
    assert d7["verdict"] == "DENY_OUT_OF_SCOPE"

    # 4. DENY_KEY_MISMATCH
    d4 = registry.authorize_action("overlap_agent", "fs:read", key_id="wrong-key")
    assert set(d4.keys()) == EXPECTED_DECISION_KEYS
    assert d4["allowed"] is False
    assert d4["verdict"] == "DENY_KEY_MISMATCH"

    # 3. DENY_AGENT_QUARANTINED (evaluated before key_id & scope checks)
    registry.update_status("overlap_agent", "QUARANTINED", reason="anomaly detected")
    d3 = registry.authorize_action("overlap_agent", "fs:read", key_id="wrong-key")
    assert set(d3.keys()) == EXPECTED_DECISION_KEYS
    assert d3["allowed"] is False
    assert d3["verdict"] == "DENY_AGENT_QUARANTINED"
    assert d3["status"] == "QUARANTINED"

    # 2. DENY_AGENT_REVOKED (evaluated before everything else for registered agents)
    registry.update_status("overlap_agent", "REVOKED", reason="permanent ban")
    d2 = registry.authorize_action("overlap_agent", "fs:read", key_id="key-007")
    assert set(d2.keys()) == EXPECTED_DECISION_KEYS
    assert d2["allowed"] is False
    assert d2["verdict"] == "DENY_AGENT_REVOKED"
    assert d2["status"] == "REVOKED"

    # Invalid status update rejected
    with pytest.raises(IdentityError):
        registry.update_status("overlap_agent", "SUSPENDED")


def test_multi_agent_isolation_on_quarantine_and_revoke() -> None:
    registry = AgentIdentityRegistry()
    _register_three_agents(registry)

    registry.update_status("code_agent", "QUARANTINED", reason="strike threshold")
    assert registry.authorize_action("code_agent", "repo:write")["verdict"] == "DENY_AGENT_QUARANTINED"
    assert registry.authorize_action("data_agent", "db:query_ro")["verdict"] == "ALLOW"
    assert registry.authorize_action("robot_actuator", "arm:move_safe")["verdict"] == "ALLOW"

    registry.update_status("data_agent", "REVOKED", reason="exfiltration attempt")
    assert registry.authorize_action("data_agent", "db:query_ro")["verdict"] == "DENY_AGENT_REVOKED"
    assert registry.authorize_action("robot_actuator", "sensor:read")["verdict"] == "ALLOW"


def test_persistence_reload_and_tamper_detection() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        store_path = Path(tmp_dir) / ".hexad" / "agent_passports.json"
        registry = AgentIdentityRegistry(storage_path=store_path, integrity_key=_KEY)
        p_code, p_data, p_robot = _register_three_agents(registry)
        registry.update_status("robot_actuator", "QUARANTINED", reason="calibration drift")

        assert store_path.exists()

        # Clean reload preserves all passports and exact hashes
        reloaded = AgentIdentityRegistry(storage_path=store_path, integrity_key=_KEY)
        assert reloaded.get_agent("code_agent") == p_code
        assert reloaded.get_agent("data_agent") == p_data
        assert reloaded.get_agent("robot_actuator").status == "QUARANTINED"
        assert reloaded.authorize_action("code_agent", "repo:write", key_id="key-code-001")["verdict"] == "ALLOW"
        assert reloaded.authorize_action("robot_actuator", "arm:move_safe")["verdict"] == "DENY_AGENT_QUARANTINED"

        # Tamper allowed_scopes directly in persisted JSON -> must raise PolicyTamperingError
        raw = json.loads(store_path.read_text(encoding="utf-8"))
        raw["agents"]["data_agent"]["allowed_scopes"].append("admin:root")
        store_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")

        with pytest.raises(PolicyTamperingError):
            AgentIdentityRegistry(storage_path=store_path, integrity_key=_KEY)
