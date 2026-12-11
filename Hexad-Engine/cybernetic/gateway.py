"""Unified thread-safe multi-agent cybernetic gateway with surgical quarantine."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .crypto import CryptoAgileKeyring, KeyRecord, get_provider
from .identity import AgentIdentityRegistry, IdentityError
from .ledger import ImmutableAuditLedger

GATEWAY_SIGNER_ID = "__hexad_gateway__"

VIOLATION_VERDICTS = frozenset(
    {
        "DENY_EXPLICIT_POLICY",
        "DENY_OUT_OF_SCOPE",
        "DENY_KEY_MISMATCH",
        "DENY_INVALID_SIGNATURE",
        "BLOCK_ANTIBODY",
    }
)


class GatewayError(Exception):
    """Raised on invalid CyberneticGateway configuration or human-gate violations."""


class CyberneticGateway:
    """Thread-safe governance gateway uniting Identity, Keyring, Quarantine, Antibodies, and Signed Ledger."""

    def __init__(
        self,
        workspace_dir: str | Path,
        strike_threshold: int = 3,
        default_algorithm: str = "HMAC-SHA256",
    ) -> None:
        if strike_threshold < 1:
            raise GatewayError("strike_threshold must be >= 1.")
        get_provider(default_algorithm)

        self.workspace_dir = Path(workspace_dir).resolve()
        self.cybernetic_dir = self.workspace_dir / ".hexad" / "cybernetic"
        self.cybernetic_dir.mkdir(parents=True, exist_ok=True)

        self.strike_threshold = strike_threshold
        self.default_algorithm = default_algorithm
        self.lock = threading.RLock()

        self.registry = AgentIdentityRegistry(
            storage_path=self.cybernetic_dir / "agent_identities.json"
        )
        self.ledger = ImmutableAuditLedger(
            ledger_path=self.cybernetic_dir / "cybernetic_ledger.jsonl"
        )
        self.keyring = CryptoAgileKeyring()
        gw_key = self.keyring.issue_key(GATEWAY_SIGNER_ID, algorithm=default_algorithm)
        self._gateway_key_ids: List[str] = [gw_key.key_id]
        self._antibodies: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def _sign_entry_hash(self, entry_hash: str) -> Dict[str, str]:
        return self.keyring.sign_for_agent(GATEWAY_SIGNER_ID, entry_hash)

    def register_agent(
        self,
        agent_id: str,
        role: str,
        allowed_scopes: Iterable[str],
        denied_scopes: Iterable[str] = (),
        policy_version: str = "v1.0.0",
        algorithm: Optional[str] = None,
        ttl_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        target_alg = algorithm or self.default_algorithm
        get_provider(target_alg)

        with self.lock:
            passport = self.registry.register_agent(
                agent_id=agent_id,
                role=role,
                allowed_scopes=allowed_scopes,
                denied_scopes=denied_scopes,
                policy_version=policy_version,
            )
            key_rec = self.keyring.issue_key(
                passport.agent_id,
                algorithm=target_alg,
                ttl_seconds=ttl_seconds,
            )
            passport = self.registry.update_key_id(passport.agent_id, key_rec.key_id)
            entry = self.ledger.append_event(
                agent_id=passport.agent_id,
                role=passport.role,
                policy_version=passport.policy_version,
                policy_hash=passport.policy_hash,
                key_id=passport.key_id,
                action_scope="cybernetic:register_agent",
                action_detail=f"algorithm={key_rec.algorithm}",
                verdict="AGENT_REGISTERED",
                allowed=True,
                reason="Agent passport and signing key issued.",
                signer=self._sign_entry_hash,
            )
            return {
                "passport": passport,
                "key": key_rec,
                "ledger_entry": entry,
                "agent_id": passport.agent_id,
                "key_id": key_rec.key_id,
                "algorithm": key_rec.algorithm,
                "status": passport.status,
            }

    def rotate_agent_key(
        self,
        agent_id: str,
        new_algorithm: Optional[str] = None,
        ttl_seconds: Optional[int] = None,
        reason: str = "rotation",
    ) -> KeyRecord:
        with self.lock:
            passport = self.registry.get_agent(agent_id)
            if passport is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")

            new_key = self.keyring.rotate_key(
                agent_id,
                new_algorithm=new_algorithm,
                ttl_seconds=ttl_seconds,
                reason=reason,
            )
            updated_passport = self.registry.update_key_id(agent_id, new_key.key_id)
            self.ledger.append_event(
                agent_id=updated_passport.agent_id,
                role=updated_passport.role,
                policy_version=updated_passport.policy_version,
                policy_hash=updated_passport.policy_hash,
                key_id=new_key.key_id,
                action_scope="cybernetic:rotate_key",
                action_detail=f"algorithm={new_key.algorithm}",
                verdict="KEY_ROTATED",
                allowed=True,
                reason=reason,
                signer=self._sign_entry_hash,
            )
            return new_key

    def add_antibody(
        self,
        action_scope: str,
        action_detail: str,
        reason: str,
        human_approver: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self.lock:
            clean_approver = (
                human_approver.strip()
                if isinstance(human_approver, str) and human_approver.strip()
                else None
            )
            ab = {
                "action_scope": action_scope,
                "action_detail": action_detail,
                "reason": reason,
                "human_approver": clean_approver,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self._antibodies[(action_scope, action_detail)] = ab
            self.ledger.append_event(
                agent_id=GATEWAY_SIGNER_ID,
                role="gateway_immune_system",
                policy_version="v1.0.0",
                policy_hash="",
                key_id=self._gateway_key_ids[-1],
                action_scope=action_scope,
                action_detail=action_detail,
                verdict="ANTIBODY_ADDED",
                allowed=False,
                human_approver=clean_approver,
                reason=reason,
                signer=self._sign_entry_hash,
            )
            return dict(ab)

    def evaluate_action(
        self,
        agent_id: str,
        action_scope: str,
        action_detail: str = "",
        key_id: Optional[str] = None,
        payload_signature: Optional[str] = None,
        require_human_scopes: Tuple[str, ...] = (),
        human_approver: Optional[str] = None,
    ) -> Dict[str, Any]:
        with self.lock:
            passport = self.registry.get_agent(agent_id)
            was_active = passport is not None and passport.status == "ACTIVE"

            # 1. Active antibody check
            ab = self._antibodies.get((action_scope, action_detail))
            if ab is not None:
                if passport is not None:
                    decision: Dict[str, Any] = {
                        "allowed": False,
                        "verdict": "BLOCK_ANTIBODY",
                        "reason": f"Blocked by antibody: {ab['reason']}",
                        "agent_id": passport.agent_id,
                        "role": passport.role,
                        "policy_version": passport.policy_version,
                        "policy_hash": passport.policy_hash,
                        "key_id": passport.key_id,
                        "status": passport.status,
                        "action_scope": action_scope,
                    }
                else:
                    decision = {
                        "allowed": False,
                        "verdict": "BLOCK_ANTIBODY",
                        "reason": f"Blocked by antibody: {ab['reason']}",
                        "agent_id": agent_id,
                        "role": "",
                        "policy_version": "",
                        "policy_hash": "",
                        "key_id": key_id or "",
                        "status": "UNKNOWN",
                        "action_scope": action_scope,
                    }
            else:
                # 2. Deterministic passport & scope evaluation
                decision = self.registry.authorize_action(agent_id, action_scope, key_id=key_id)

            # 3. Live cryptographic signature verification when payload_signature is provided
            if decision["allowed"] and payload_signature is not None:
                signing_payload = f"{agent_id}:{action_scope}:{action_detail}"
                verify_kid = key_id or decision["key_id"]
                sig_res = self.keyring.verify_signature(
                    verify_kid,
                    signing_payload,
                    payload_signature,
                    allow_historical=False,
                )
                if not sig_res["valid"]:
                    decision["allowed"] = False
                    decision["verdict"] = "DENY_INVALID_SIGNATURE"
                    decision["reason"] = sig_res["reason"]

            # 4. Human-in-the-loop gate (does NOT count as a strike)
            clean_approver = (
                human_approver.strip()
                if isinstance(human_approver, str) and human_approver.strip()
                else None
            )
            if decision["allowed"] and action_scope in require_human_scopes and clean_approver is None:
                decision["allowed"] = False
                decision["verdict"] = "REQUIRE_HUMAN"
                decision["reason"] = f"Scope '{action_scope}' requires explicit human_approver."

            # 5. Append primary decision to signed audit ledger
            entry = self.ledger.append_event(
                agent_id=decision["agent_id"],
                role=decision["role"],
                policy_version=decision["policy_version"],
                policy_hash=decision["policy_hash"],
                key_id=decision["key_id"],
                action_scope=action_scope,
                action_detail=action_detail,
                verdict=decision["verdict"],
                allowed=decision["allowed"],
                human_approver=clean_approver,
                reason=decision["reason"],
                signer=self._sign_entry_hash,
            )

            # 6. Strike tracking and surgical auto-quarantine
            strike_count = passport.strike_count if passport is not None else 0
            quarantined_now = False
            if decision["verdict"] in VIOLATION_VERDICTS and was_active:
                updated_passport = self.registry.record_strike(agent_id)
                strike_count = updated_passport.strike_count
                if strike_count >= self.strike_threshold:
                    q_reason = (
                        f"Auto-quarantine after {strike_count} strikes "
                        f"(last verdict: {decision['verdict']})."
                    )
                    updated_passport = self.registry.update_status(
                        agent_id,
                        "QUARANTINED",
                        reason=q_reason,
                    )
                    self.keyring.revoke_agent_keys(
                        agent_id,
                        reason="auto_quarantine_threshold_reached",
                    )
                    self._antibodies[(action_scope, action_detail)] = {
                        "action_scope": action_scope,
                        "action_detail": action_detail,
                        "reason": q_reason,
                        "human_approver": None,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    }
                    self.ledger.append_event(
                        agent_id=updated_passport.agent_id,
                        role=updated_passport.role,
                        policy_version=updated_passport.policy_version,
                        policy_hash=updated_passport.policy_hash,
                        key_id=updated_passport.key_id,
                        action_scope=action_scope,
                        action_detail=action_detail,
                        verdict="AGENT_QUARANTINED",
                        allowed=False,
                        human_approver=None,
                        reason=q_reason,
                        signer=self._sign_entry_hash,
                    )
                    decision["status"] = "QUARANTINED"
                    quarantined_now = True

            decision["strike_count"] = strike_count
            decision["quarantined"] = quarantined_now
            decision["human_approver"] = clean_approver
            decision["ledger_seq"] = entry.seq
            decision["entry_hash"] = entry.entry_hash
            decision["signature"] = entry.signature
            decision["signature_alg"] = entry.signature_alg
            return decision

    def release_from_quarantine(
        self,
        agent_id: str,
        human_approver: str,
        new_algorithm: Optional[str] = None,
        reason: str = "human_review_passed",
    ) -> Dict[str, Any]:
        if not isinstance(human_approver, str) or not human_approver.strip():
            raise GatewayError("Non-empty human_approver is required to release an agent from quarantine.")
        clean_approver = human_approver.strip()
        target_alg = new_algorithm or self.default_algorithm
        get_provider(target_alg)

        with self.lock:
            if self.registry.get_agent(agent_id) is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")

            self.registry.reset_strikes(agent_id)
            self.registry.update_status(agent_id, "ACTIVE", reason=reason)
            new_key = self.keyring.issue_key(agent_id, algorithm=target_alg)
            passport = self.registry.update_key_id(agent_id, new_key.key_id)

            entry = self.ledger.append_event(
                agent_id=passport.agent_id,
                role=passport.role,
                policy_version=passport.policy_version,
                policy_hash=passport.policy_hash,
                key_id=new_key.key_id,
                action_scope="cybernetic:release_from_quarantine",
                action_detail=f"algorithm={new_key.algorithm}",
                verdict="AGENT_RELEASED_BY_HUMAN",
                allowed=True,
                human_approver=clean_approver,
                reason=reason,
                signer=self._sign_entry_hash,
            )
            return {
                "passport": passport,
                "key": new_key,
                "ledger_entry": entry,
                "agent_id": passport.agent_id,
                "status": passport.status,
                "key_id": new_key.key_id,
                "algorithm": new_key.algorithm,
                "strike_count": passport.strike_count,
                "human_approver": clean_approver,
            }

    def verify_system_integrity(self) -> Dict[str, Any]:
        with self.lock:
            ledger_res = self.ledger.verify_integrity()
            if not ledger_res["valid"]:
                return {
                    "valid": False,
                    "ledger_valid": False,
                    "signatures_valid": False,
                    "total_entries": ledger_res["total_entries"],
                    "verified_signatures": 0,
                    "head_hash": ledger_res["head_hash"],
                    "broken_at_seq": ledger_res["broken_at_seq"],
                    "error": ledger_res["error"],
                }

            entries = self.ledger.read_entries()
            verified_count = 0
            for entry in entries:
                if not entry.signature or not entry.signature_alg:
                    return {
                        "valid": False,
                        "ledger_valid": True,
                        "signatures_valid": False,
                        "total_entries": ledger_res["total_entries"],
                        "verified_signatures": verified_count,
                        "head_hash": ledger_res["head_hash"],
                        "broken_at_seq": entry.seq,
                        "error": f"Missing gateway signature at seq={entry.seq}.",
                    }
                matched = False
                for gw_kid in self._gateway_key_ids:
                    sig_res = self.keyring.verify_signature(
                        gw_kid,
                        entry.entry_hash,
                        entry.signature,
                        allow_historical=True,
                    )
                    if sig_res["valid"] and sig_res["algorithm"] == entry.signature_alg:
                        matched = True
                        break
                if not matched:
                    return {
                        "valid": False,
                        "ledger_valid": True,
                        "signatures_valid": False,
                        "total_entries": ledger_res["total_entries"],
                        "verified_signatures": verified_count,
                        "head_hash": ledger_res["head_hash"],
                        "broken_at_seq": entry.seq,
                        "error": f"Invalid gateway signature at seq={entry.seq}.",
                    }
                verified_count += 1

            return {
                "valid": True,
                "ledger_valid": True,
                "signatures_valid": True,
                "total_entries": ledger_res["total_entries"],
                "verified_signatures": verified_count,
                "head_hash": ledger_res["head_hash"],
                "broken_at_seq": None,
                "error": None,
            }
