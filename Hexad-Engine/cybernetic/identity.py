"""Multi-agent identity registry and deterministic scope authorization."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

VALID_STATUSES = frozenset({"ACTIVE", "QUARANTINED", "REVOKED"})


class IdentityError(Exception):
    """Base exception for agent identity and authorization failures."""


class PolicyTamperingError(IdentityError):
    """Raised when persisted passport policy fields fail integrity verification."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_scopes(scopes: Iterable[str], field_name: str) -> tuple[str, ...]:
    if isinstance(scopes, (str, bytes)):
        raise IdentityError(f"{field_name} must be an iterable of scope strings, not a single string.")
    cleaned: set[str] = set()
    for item in scopes:
        if not isinstance(item, str) or not item.strip():
            raise IdentityError(f"{field_name} contains an empty or non-string scope: {item!r}")
        cleaned.add(item.strip())
    return tuple(sorted(cleaned))


def _require_non_empty_str(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise IdentityError(f"{field_name} must be a non-empty string.")
    return value.strip()


def compute_policy_hash(
    agent_id: str,
    role: str,
    allowed_scopes: tuple[str, ...],
    denied_scopes: tuple[str, ...],
    policy_version: str,
) -> str:
    """Compute canonical SHA-256 hash over immutable passport policy fields."""
    canonical_payload = {
        "agent_id": agent_id,
        "role": role,
        "allowed_scopes": list(allowed_scopes),
        "denied_scopes": list(denied_scopes),
        "policy_version": policy_version,
    }
    encoded = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AgentPassport:
    """Immutable cryptographic identity and scope policy for an autonomous agent."""

    agent_id: str
    role: str
    allowed_scopes: tuple[str, ...]
    denied_scopes: tuple[str, ...]
    policy_version: str
    policy_hash: str
    key_id: str
    status: str
    strike_count: int = 0
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "role": self.role,
            "allowed_scopes": list(self.allowed_scopes),
            "denied_scopes": list(self.denied_scopes),
            "policy_version": self.policy_version,
            "policy_hash": self.policy_hash,
            "key_id": self.key_id,
            "status": self.status,
            "strike_count": self.strike_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class AgentIdentityRegistry:
    """Deterministic multi-agent passport registry with optional atomic JSON persistence."""

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self.storage_path: Optional[Path] = Path(storage_path) if storage_path is not None else None
        self._agents: Dict[str, AgentPassport] = {}
        if self.storage_path is not None and self.storage_path.exists():
            self.load()

    def register_agent(
        self,
        agent_id: str,
        role: str,
        allowed_scopes: Iterable[str],
        denied_scopes: Iterable[str] = (),
        policy_version: str = "v1.0.0",
        key_id: str = "key-001",
    ) -> AgentPassport:
        clean_id = _require_non_empty_str(agent_id, "agent_id")
        if clean_id in self._agents:
            raise IdentityError(f"Agent '{clean_id}' is already registered.")

        clean_role = _require_non_empty_str(role, "role")
        clean_version = _require_non_empty_str(policy_version, "policy_version")
        clean_key_id = _require_non_empty_str(key_id, "key_id")
        norm_allowed = _normalize_scopes(allowed_scopes, "allowed_scopes")
        norm_denied = _normalize_scopes(denied_scopes, "denied_scopes")

        policy_hash = compute_policy_hash(
            agent_id=clean_id,
            role=clean_role,
            allowed_scopes=norm_allowed,
            denied_scopes=norm_denied,
            policy_version=clean_version,
        )
        now = _utc_now_iso()
        passport = AgentPassport(
            agent_id=clean_id,
            role=clean_role,
            allowed_scopes=norm_allowed,
            denied_scopes=norm_denied,
            policy_version=clean_version,
            policy_hash=policy_hash,
            key_id=clean_key_id,
            status="ACTIVE",
            strike_count=0,
            created_at=now,
            updated_at=now,
        )
        self._agents[clean_id] = passport
        self._persist_if_configured()
        return passport

    def get_agent(self, agent_id: str) -> Optional[AgentPassport]:
        if not isinstance(agent_id, str):
            return None
        return self._agents.get(agent_id)

    def list_agents(self) -> List[AgentPassport]:
        return list(self._agents.values())

    def update_status(self, agent_id: str, new_status: str, reason: str = "") -> AgentPassport:
        if new_status not in VALID_STATUSES:
            raise IdentityError(f"Invalid status '{new_status}'. Expected one of {sorted(VALID_STATUSES)}.")
        passport = self._agents.get(agent_id)
        if passport is None:
            raise IdentityError(f"Unknown agent '{agent_id}'.")

        updated = replace(
            passport,
            status=new_status,
            updated_at=_utc_now_iso(),
        )
        self._agents[agent_id] = updated
        self._persist_if_configured()
        return updated

    def update_key_id(self, agent_id: str, new_key_id: str) -> AgentPassport:
        passport = self._agents.get(agent_id)
        if passport is None:
            raise IdentityError(f"Unknown agent '{agent_id}'.")
        clean_key_id = _require_non_empty_str(new_key_id, "new_key_id")
        updated = replace(
            passport,
            key_id=clean_key_id,
            updated_at=_utc_now_iso(),
        )
        self._agents[agent_id] = updated
        self._persist_if_configured()
        return updated

    def record_strike(self, agent_id: str) -> AgentPassport:
        passport = self._agents.get(agent_id)
        if passport is None:
            raise IdentityError(f"Unknown agent '{agent_id}'.")
        updated = replace(
            passport,
            strike_count=passport.strike_count + 1,
            updated_at=_utc_now_iso(),
        )
        self._agents[agent_id] = updated
        self._persist_if_configured()
        return updated

    def reset_strikes(self, agent_id: str) -> AgentPassport:
        passport = self._agents.get(agent_id)
        if passport is None:
            raise IdentityError(f"Unknown agent '{agent_id}'.")
        updated = replace(
            passport,
            strike_count=0,
            updated_at=_utc_now_iso(),
        )
        self._agents[agent_id] = updated
        self._persist_if_configured()
        return updated

    def authorize_action(
        self,
        agent_id: str,
        action_scope: str,
        key_id: str | None = None,
    ) -> Dict[str, Any]:
        passport = self.get_agent(agent_id)
        if passport is None:
            return {
                "allowed": False,
                "verdict": "DENY_UNKNOWN_AGENT",
                "reason": f"Agent '{agent_id}' is not registered.",
                "agent_id": agent_id,
                "role": "",
                "policy_version": "",
                "policy_hash": "",
                "key_id": key_id or "",
                "status": "UNKNOWN",
                "action_scope": action_scope,
            }

        def _decision(allowed: bool, verdict: str, reason: str) -> Dict[str, Any]:
            return {
                "allowed": allowed,
                "verdict": verdict,
                "reason": reason,
                "agent_id": passport.agent_id,
                "role": passport.role,
                "policy_version": passport.policy_version,
                "policy_hash": passport.policy_hash,
                "key_id": passport.key_id,
                "status": passport.status,
                "action_scope": action_scope,
            }

        if passport.status == "REVOKED":
            return _decision(False, "DENY_AGENT_REVOKED", f"Agent '{passport.agent_id}' is REVOKED.")

        if passport.status == "QUARANTINED":
            return _decision(False, "DENY_AGENT_QUARANTINED", f"Agent '{passport.agent_id}' is QUARANTINED.")

        if key_id is not None and key_id != passport.key_id:
            return _decision(
                False,
                "DENY_KEY_MISMATCH",
                f"Provided key_id '{key_id}' does not match active key_id '{passport.key_id}'.",
            )

        if action_scope in passport.denied_scopes:
            return _decision(
                False,
                "DENY_EXPLICIT_POLICY",
                f"Scope '{action_scope}' is explicitly denied by agent policy.",
            )

        if action_scope in passport.allowed_scopes:
            return _decision(
                True,
                "ALLOW",
                f"Scope '{action_scope}' is permitted for agent '{passport.agent_id}'.",
            )

        return _decision(
            False,
            "DENY_OUT_OF_SCOPE",
            f"Scope '{action_scope}' is not in allowed_scopes (default-deny).",
        )

    def save(self) -> None:
        if self.storage_path is None:
            raise IdentityError("Cannot save registry without a configured storage_path.")
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0.0",
            "agents": {aid: p.to_dict() for aid, p in self._agents.items()},
        }
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.storage_path.parent,
                prefix=".tmp_identity_",
                suffix=".json",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                json.dump(payload, tmp_file, indent=2, sort_keys=True, ensure_ascii=False)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, self.storage_path)
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    def load(self) -> None:
        if self.storage_path is None:
            raise IdentityError("Cannot load registry without a configured storage_path.")
        with self.storage_path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)

        if not isinstance(raw, dict) or not isinstance(raw.get("agents"), dict):
            raise PolicyTamperingError("Invalid identity registry JSON structure.")

        loaded: Dict[str, AgentPassport] = {}
        for key_id_entry, entry in raw["agents"].items():
            if not isinstance(entry, dict):
                raise PolicyTamperingError(f"Malformed passport entry for '{key_id_entry}'.")

            try:
                agent_id = entry["agent_id"]
                role = entry["role"]
                raw_allowed = entry["allowed_scopes"]
                raw_denied = entry["denied_scopes"]
                policy_version = entry["policy_version"]
                saved_hash = entry["policy_hash"]
                key_id = entry["key_id"]
                status = entry["status"]
                strike_count = int(entry.get("strike_count", 0))
                created_at = str(entry["created_at"])
                updated_at = str(entry["updated_at"])
            except (KeyError, TypeError, ValueError) as exc:
                raise PolicyTamperingError(f"Missing or invalid passport fields for '{key_id_entry}'.") from exc

            if key_id_entry != agent_id:
                raise PolicyTamperingError(
                    f"Registry key '{key_id_entry}' does not match passport agent_id '{agent_id}'."
                )
            if not isinstance(raw_allowed, list) or not isinstance(raw_denied, list):
                raise PolicyTamperingError(f"Scope lists must be arrays for '{agent_id}'.")
            if status not in VALID_STATUSES:
                raise PolicyTamperingError(f"Invalid persisted status '{status}' for '{agent_id}'.")

            allowed_tuple = tuple(raw_allowed)
            denied_tuple = tuple(raw_denied)
            expected_hash = compute_policy_hash(
                agent_id=agent_id,
                role=role,
                allowed_scopes=allowed_tuple,
                denied_scopes=denied_tuple,
                policy_version=policy_version,
            )
            if saved_hash != expected_hash:
                raise PolicyTamperingError(
                    f"Policy hash mismatch for agent '{agent_id}': expected {expected_hash}, found {saved_hash}."
                )

            loaded[agent_id] = AgentPassport(
                agent_id=agent_id,
                role=role,
                allowed_scopes=allowed_tuple,
                denied_scopes=denied_tuple,
                policy_version=policy_version,
                policy_hash=saved_hash,
                key_id=key_id,
                status=status,
                strike_count=strike_count,
                created_at=created_at,
                updated_at=updated_at,
            )

        self._agents = loaded

    def _persist_if_configured(self) -> None:
        if self.storage_path is not None:
            self.save()
