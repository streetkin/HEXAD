"""Unit and tamper-detection tests for HEXAD 2.0 Immutable Hash-Chained Audit Ledger."""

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
    GENESIS_HASH,
    ImmutableAuditLedger,
    LedgerEntry,
    LedgerTamperingError,
)


def _append_sample_five(ledger: ImmutableAuditLedger) -> list[LedgerEntry]:
    e1 = ledger.append_event(
        agent_id="code_agent",
        role="code_engineer",
        policy_version="v1.0.0",
        policy_hash="a" * 64,
        key_id="key-code-001",
        action_scope="repo:write",
        action_detail="edit module.py",
        verdict="ALLOW",
        allowed=True,
        reason="Scope permitted",
    )
    e2 = ledger.append_event(
        agent_id="data_agent",
        role="data_analyst",
        policy_version="v1.2.0",
        policy_hash="b" * 64,
        key_id="key-data-001",
        action_scope="db:drop",
        action_detail="DROP TABLE users",
        verdict="DENY_EXPLICIT_POLICY",
        allowed=False,
        reason="Explicitly denied by policy",
    )
    e3 = ledger.append_event(
        agent_id="robot_actuator",
        role="physical_actuator",
        policy_version="v2.0.0",
        policy_hash="c" * 64,
        key_id="key-robot-001",
        action_scope="arm:move_safe",
        action_detail="move joint_1 +10deg",
        verdict="ALLOW",
        allowed=True,
        human_approver="operator_alice",
        reason="Human-approved actuation",
    )
    e4 = ledger.append_event(
        agent_id="code_agent",
        role="code_engineer",
        policy_version="v1.0.0",
        policy_hash="a" * 64,
        key_id="key-code-001",
        action_scope="deploy:prod",
        action_detail="push prod release",
        verdict="DENY_OUT_OF_SCOPE",
        allowed=False,
        reason="Not in allowed_scopes",
    )
    e5 = ledger.append_event(
        agent_id="data_agent",
        role="data_analyst",
        policy_version="v1.2.0",
        policy_hash="b" * 64,
        key_id="key-data-001",
        action_scope="db:query_ro",
        action_detail="SELECT count(*) FROM orders",
        verdict="ALLOW",
        allowed=True,
        reason="Read-only query allowed",
    )
    return [e1, e2, e3, e4, e5]


def test_append_five_multi_agent_events_integrity_and_query() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger_path = Path(tmp_dir) / ".hexad" / "audit_ledger.jsonl"
        ledger = ImmutableAuditLedger(ledger_path)

        empty_check = ledger.verify_integrity()
        assert empty_check == {
            "valid": True,
            "total_entries": 0,
            "head_hash": GENESIS_HASH,
            "broken_at_seq": None,
            "error": None,
        }

        entries = _append_sample_five(ledger)
        assert entries[0].seq == 1
        assert entries[0].prev_hash == GENESIS_HASH
        assert entries[4].seq == 5
        assert entries[4].prev_hash == entries[3].entry_hash
        assert entries[2].human_approver == "operator_alice"

        integrity = ledger.verify_integrity()
        assert integrity == {
            "valid": True,
            "total_entries": 5,
            "head_hash": entries[4].entry_hash,
            "broken_at_seq": None,
            "error": None,
        }
        assert ledger.assert_integrity() == integrity

        all_entries = ledger.read_entries()
        assert len(all_entries) == 5
        assert [e.seq for e in all_entries] == [1, 2, 3, 4, 5]

        code_entries = ledger.query_by_agent("code_agent")
        assert len(code_entries) == 2
        assert [e.seq for e in code_entries] == [1, 4]
        assert len(ledger.query_by_agent("robot_actuator")) == 1


def test_reopen_ledger_and_append_sixth_entry() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger_path = Path(tmp_dir) / ".hexad" / "audit_ledger.jsonl"
        ledger1 = ImmutableAuditLedger(ledger_path)
        entries = _append_sample_five(ledger1)
        head_5 = entries[4].entry_hash

        ledger2 = ImmutableAuditLedger(ledger_path)
        e6 = ledger2.append_event(
            agent_id="robot_actuator",
            role="physical_actuator",
            policy_version="v2.0.0",
            policy_hash="c" * 64,
            key_id="key-robot-001",
            action_scope="sensor:read",
            action_detail="read torque sensor",
            verdict="ALLOW",
            allowed=True,
            reason="Telemetry read",
        )
        assert e6.seq == 6
        assert e6.prev_hash == head_5

        integrity = ledger2.verify_integrity()
        assert integrity["valid"] is True
        assert integrity["total_entries"] == 6
        assert integrity["head_hash"] == e6.entry_hash


def test_tamper_single_character_detected() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger_path = Path(tmp_dir) / ".hexad" / "audit_ledger.jsonl"
        ledger = ImmutableAuditLedger(ledger_path)
        _append_sample_five(ledger)

        lines = ledger_path.read_text(encoding="utf-8").splitlines()
        row2 = json.loads(lines[1])
        row2["reason"] = row2["reason"][:-1] + "X"
        lines[1] = json.dumps(row2, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        res = ledger.verify_integrity()
        assert res["valid"] is False
        assert res["broken_at_seq"] == 2
        assert res["error"] is not None

        with pytest.raises(LedgerTamperingError):
            ledger.assert_integrity()
        with pytest.raises(LedgerTamperingError):
            ledger.append_event(
                agent_id="code_agent",
                role="code_engineer",
                policy_version="v1.0.0",
                policy_hash="a" * 64,
                key_id="key-code-001",
                action_scope="repo:read",
                verdict="ALLOW",
                allowed=True,
            )


def test_tamper_delete_middle_row_detected() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger_path = Path(tmp_dir) / ".hexad" / "audit_ledger.jsonl"
        ledger = ImmutableAuditLedger(ledger_path)
        _append_sample_five(ledger)

        lines = ledger_path.read_text(encoding="utf-8").splitlines()
        del lines[2]  # Delete row #3
        ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        res = ledger.verify_integrity()
        assert res["valid"] is False
        assert res["broken_at_seq"] == 3

        with pytest.raises(LedgerTamperingError):
            ledger.assert_integrity()


def test_tamper_corrupted_json_line_detected() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        ledger_path = Path(tmp_dir) / ".hexad" / "audit_ledger.jsonl"
        ledger = ImmutableAuditLedger(ledger_path)
        _append_sample_five(ledger)

        with ledger_path.open("a", encoding="utf-8") as fh:
            fh.write("{corrupted_json_without_closing_brace\n")

        res = ledger.verify_integrity()
        assert res["valid"] is False
        assert res["broken_at_seq"] == 6

        with pytest.raises(LedgerTamperingError):
            ledger.assert_integrity()
