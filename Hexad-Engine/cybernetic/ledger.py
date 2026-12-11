"""Append-only hash-chained audit ledger for HEXAD 2.0 accountability."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

GENESIS_HASH = "0" * 64

_REQUIRED_ENTRY_FIELDS = (
    "seq",
    "timestamp",
    "agent_id",
    "role",
    "policy_version",
    "policy_hash",
    "key_id",
    "action_scope",
    "action_detail",
    "verdict",
    "allowed",
    "human_approver",
    "reason",
    "prev_hash",
    "entry_hash",
)


class LedgerTamperingError(Exception):
    """Raised when the append-only audit ledger fails hash-chain integrity verification."""


def compute_entry_hash(
    seq: int,
    timestamp: str,
    agent_id: str,
    role: str,
    policy_version: str,
    policy_hash: str,
    key_id: str,
    action_scope: str,
    action_detail: str,
    verdict: str,
    allowed: bool,
    human_approver: Optional[str],
    reason: str,
    prev_hash: str,
) -> str:
    """Compute canonical SHA-256 hash over all immutable ledger entry fields."""
    canonical_payload = {
        "seq": seq,
        "timestamp": timestamp,
        "agent_id": agent_id,
        "role": role,
        "policy_version": policy_version,
        "policy_hash": policy_hash,
        "key_id": key_id,
        "action_scope": action_scope,
        "action_detail": action_detail,
        "verdict": verdict,
        "allowed": allowed,
        "human_approver": human_approver,
        "reason": reason,
        "prev_hash": prev_hash,
    }
    encoded = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LedgerEntry:
    """Immutable hash-chained entry stored in the append-only JSONL ledger."""

    seq: int
    timestamp: str
    agent_id: str
    role: str
    policy_version: str
    policy_hash: str
    key_id: str
    action_scope: str
    action_detail: str
    verdict: str
    allowed: bool
    human_approver: Optional[str]
    reason: str
    prev_hash: str
    entry_hash: str
    signature: Optional[str] = None
    signature_alg: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "agent_id": self.agent_id,
            "role": self.role,
            "policy_version": self.policy_version,
            "policy_hash": self.policy_hash,
            "key_id": self.key_id,
            "action_scope": self.action_scope,
            "action_detail": self.action_detail,
            "verdict": self.verdict,
            "allowed": self.allowed,
            "human_approver": self.human_approver,
            "reason": self.reason,
            "prev_hash": self.prev_hash,
            "entry_hash": self.entry_hash,
            "signature": self.signature,
            "signature_alg": self.signature_alg,
        }


class ImmutableAuditLedger:
    """Append-only JSONL audit ledger with deterministic SHA-256 hash chaining."""

    def __init__(self, ledger_path: str | Path) -> None:
        self.ledger_path = Path(ledger_path)

    def verify_integrity(self) -> Dict[str, Any]:
        if not self.ledger_path.exists():
            return {
                "valid": True,
                "total_entries": 0,
                "head_hash": GENESIS_HASH,
                "broken_at_seq": None,
                "error": None,
            }

        content = self.ledger_path.read_text(encoding="utf-8")
        if content == "":
            return {
                "valid": True,
                "total_entries": 0,
                "head_hash": GENESIS_HASH,
                "broken_at_seq": None,
                "error": None,
            }

        lines = content.splitlines()
        total_lines = len(lines)
        expected_prev = GENESIS_HASH

        for idx, line in enumerate(lines, start=1):
            if not line.strip():
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": "Empty or blank line in JSONL ledger.",
                }
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Malformed JSON at line {idx}: {exc.msg}",
                }

            if not isinstance(raw, dict):
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Expected JSON object at line {idx}.",
                }

            missing = [f for f in _REQUIRED_ENTRY_FIELDS if f not in raw]
            if missing:
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Missing required fields at line {idx}: {', '.join(missing)}",
                }

            seq = raw["seq"]
            if type(seq) is not int or seq != idx:
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Sequence mismatch: expected seq={idx}, found seq={seq!r}",
                }

            if type(raw["allowed"]) is not bool:
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Invalid type for 'allowed' at seq={idx}.",
                }

            if raw["prev_hash"] != expected_prev:
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Chain break at seq={idx}: prev_hash mismatch.",
                }

            expected_entry_hash = compute_entry_hash(
                seq=seq,
                timestamp=raw["timestamp"],
                agent_id=raw["agent_id"],
                role=raw["role"],
                policy_version=raw["policy_version"],
                policy_hash=raw["policy_hash"],
                key_id=raw["key_id"],
                action_scope=raw["action_scope"],
                action_detail=raw["action_detail"],
                verdict=raw["verdict"],
                allowed=raw["allowed"],
                human_approver=raw["human_approver"],
                reason=raw["reason"],
                prev_hash=raw["prev_hash"],
            )
            if raw["entry_hash"] != expected_entry_hash:
                return {
                    "valid": False,
                    "total_entries": total_lines,
                    "head_hash": expected_prev,
                    "broken_at_seq": idx,
                    "error": f"Entry hash mismatch at seq={idx}.",
                }

            expected_prev = raw["entry_hash"]

        return {
            "valid": True,
            "total_entries": total_lines,
            "head_hash": expected_prev,
            "broken_at_seq": None,
            "error": None,
        }

    def assert_integrity(self) -> Dict[str, Any]:
        result = self.verify_integrity()
        if not result["valid"]:
            raise LedgerTamperingError(
                f"Ledger tampering detected at seq {result['broken_at_seq']}: {result['error']}"
            )
        return result

    def append_event(
        self,
        agent_id: str,
        role: str,
        policy_version: str,
        policy_hash: str,
        key_id: str,
        action_scope: str,
        verdict: str,
        allowed: bool,
        reason: str = "",
        action_detail: str = "",
        human_approver: Optional[str] = None,
        signature: Optional[str] = None,
        signature_alg: Optional[str] = None,
        signer: Optional[Callable[[str], Dict[str, str]]] = None,
    ) -> LedgerEntry:
        state = self.assert_integrity()
        seq = state["total_entries"] + 1
        prev_hash = state["head_hash"]
        timestamp = datetime.now(timezone.utc).isoformat()
        entry_hash = compute_entry_hash(
            seq=seq,
            timestamp=timestamp,
            agent_id=agent_id,
            role=role,
            policy_version=policy_version,
            policy_hash=policy_hash,
            key_id=key_id,
            action_scope=action_scope,
            action_detail=action_detail,
            verdict=verdict,
            allowed=allowed,
            human_approver=human_approver,
            reason=reason,
            prev_hash=prev_hash,
        )
        if signer is not None and signature is None:
            sig_data = signer(entry_hash)
            signature = sig_data["signature"]
            signature_alg = sig_data["algorithm"]
        entry = LedgerEntry(
            seq=seq,
            timestamp=timestamp,
            agent_id=agent_id,
            role=role,
            policy_version=policy_version,
            policy_hash=policy_hash,
            key_id=key_id,
            action_scope=action_scope,
            action_detail=action_detail,
            verdict=verdict,
            allowed=allowed,
            human_approver=human_approver,
            reason=reason,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            signature=signature,
            signature_alg=signature_alg,
        )
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(entry.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(serialized + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        return entry

    def read_entries(self) -> List[LedgerEntry]:
        self.assert_integrity()
        if not self.ledger_path.exists():
            return []
        content = self.ledger_path.read_text(encoding="utf-8")
        if content == "":
            return []
        entries: List[LedgerEntry] = []
        for line in content.splitlines():
            raw = json.loads(line)
            entries.append(
                LedgerEntry(
                    seq=raw["seq"],
                    timestamp=raw["timestamp"],
                    agent_id=raw["agent_id"],
                    role=raw["role"],
                    policy_version=raw["policy_version"],
                    policy_hash=raw["policy_hash"],
                    key_id=raw["key_id"],
                    action_scope=raw["action_scope"],
                    action_detail=raw["action_detail"],
                    verdict=raw["verdict"],
                    allowed=raw["allowed"],
                    human_approver=raw["human_approver"],
                    reason=raw["reason"],
                    prev_hash=raw["prev_hash"],
                    entry_hash=raw["entry_hash"],
                    signature=raw.get("signature"),
                    signature_alg=raw.get("signature_alg"),
                )
            )
        return entries

    def query_by_agent(self, agent_id: str) -> List[LedgerEntry]:
        return [entry for entry in self.read_entries() if entry.agent_id == agent_id]
