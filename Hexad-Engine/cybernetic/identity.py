"""Multi-agent identity registry and deterministic scope authorization.

Persistenza autenticata: con `storage_path` il registro richiede una `integrity_key` e
salva un HMAC-SHA256 sull'intero contenuto (tutti i passaporti con status, strike_count,
key_id, scope e policy_version, più un contatore di generazione). Qualsiasi modifica
manuale del file solleva PolicyTamperingError al caricamento.

Limite dichiarato: il MAC impedisce modifiche, non il ripristino di una copia precedente
intera e integra del file (rollback). Il gateway lo mitiga confrontando il registro con
gli eventi del ledger ancorato.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .crypto import atomic_write_json

VALID_STATUSES = frozenset({"ACTIVE", "QUARANTINED", "REVOKED"})
REGISTRY_SCHEMA_VERSION = "2.0.0"


class IdentityError(Exception):
    """Base exception for agent identity and authorization failures."""


class PolicyTamperingError(IdentityError):
    """Raised when persisted passport policy fields fail integrity verification."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_scope(scope: str) -> str:
    """Forma canonica di uno scope: strip, minuscolo, spazi interni compressi."""
    return re.sub(r"\s+", " ", scope.strip().lower())


def _normalize_scopes(scopes: Iterable[str], field_name: str) -> tuple[str, ...]:
    if isinstance(scopes, (str, bytes)):
        raise IdentityError(f"{field_name} must be an iterable of scope strings, not a single string.")
    cleaned: set[str] = set()
    for item in scopes:
        if not isinstance(item, str) or not item.strip():
            raise IdentityError(f"{field_name} contains an empty or non-string scope: {item!r}")
        cleaned.add(normalize_scope(item))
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
    """Compute canonical SHA-256 fingerprint over immutable passport policy fields (non autenticato)."""
    canonical_payload = {
        "agent_id": agent_id,
        "role": role,
        "allowed_scopes": list(allowed_scopes),
        "denied_scopes": list(denied_scopes),
        "policy_version": policy_version,
    }
    encoded = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _canonical_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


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
    """Thread-safe deterministic passport registry with optional HMAC-authenticated atomic persistence."""

    def __init__(self, storage_path: str | Path | None = None, integrity_key: bytes | None = None) -> None:
        self._lock = threading.RLock()
        self.storage_path: Optional[Path] = Path(storage_path) if storage_path is not None else None
        if self.storage_path is not None and (not isinstance(integrity_key, bytes) or len(integrity_key) < 32):
            raise IdentityError("Persistent registry requires an integrity_key of at least 32 bytes.")
        self._integrity_key = integrity_key
        self._agents: Dict[str, AgentPassport] = {}
        self._generation = 0
        if self.storage_path is not None and self.storage_path.exists():
            self.load()

    # ------------------------------------------------------------------ registrazione e stato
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
        clean_role = _require_non_empty_str(role, "role")
        clean_version = _require_non_empty_str(policy_version, "policy_version")
        clean_key_id = _require_non_empty_str(key_id, "key_id")
        norm_allowed = _normalize_scopes(allowed_scopes, "allowed_scopes")
        norm_denied = _normalize_scopes(denied_scopes, "denied_scopes")
        with self._lock:
            if clean_id in self._agents:
                raise IdentityError(f"Agent '{clean_id}' is already registered.")
            now = _utc_now_iso()
            passport = AgentPassport(
                agent_id=clean_id,
                role=clean_role,
                allowed_scopes=norm_allowed,
                denied_scopes=norm_denied,
                policy_version=clean_version,
                policy_hash=compute_policy_hash(clean_id, clean_role, norm_allowed, norm_denied, clean_version),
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
        with self._lock:
            return self._agents.get(agent_id)

    def list_agents(self) -> List[AgentPassport]:
        with self._lock:
            return list(self._agents.values())

    def _update(self, agent_id: str, **changes: Any) -> AgentPassport:
        with self._lock:
            passport = self._agents.get(agent_id)
            if passport is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")
            updated = replace(passport, updated_at=_utc_now_iso(), **changes)
            self._agents[agent_id] = updated
            self._persist_if_configured()
            return updated

    def update_status(self, agent_id: str, new_status: str, reason: str = "") -> AgentPassport:
        del reason  # tracciato nel ledger dal gateway
        if new_status not in VALID_STATUSES:
            raise IdentityError(f"Invalid status '{new_status}'. Expected one of {sorted(VALID_STATUSES)}.")
        return self._update(agent_id, status=new_status)

    def update_key_id(self, agent_id: str, new_key_id: str) -> AgentPassport:
        return self._update(agent_id, key_id=_require_non_empty_str(new_key_id, "new_key_id"))

    def record_strike(self, agent_id: str) -> AgentPassport:
        with self._lock:
            passport = self._agents.get(agent_id)
            if passport is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")
            return self._update(agent_id, strike_count=passport.strike_count + 1)

    def reset_strikes(self, agent_id: str) -> AgentPassport:
        return self._update(agent_id, strike_count=0)

    # ------------------------------------------------------------------ autorizzazione
    def authorize_action(
        self,
        agent_id: str,
        action_scope: str,
        key_id: str | None = None,
    ) -> Dict[str, Any]:
        """
        Decisione deterministica sullo scope. `key_id=None` salta il confronto della chiave:
        è ammesso solo per uso di libreria; il CyberneticGateway richiede SEMPRE chiave,
        nonce e firma prima di arrivare qui.
        """
        passport = self.get_agent(agent_id)
        scope = normalize_scope(action_scope) if isinstance(action_scope, str) else ""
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
                "action_scope": scope,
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
                "action_scope": scope,
            }

        if passport.status == "REVOKED":
            return _decision(False, "DENY_AGENT_REVOKED", f"Agent '{passport.agent_id}' is REVOKED.")
        if passport.status == "QUARANTINED":
            return _decision(False, "DENY_AGENT_QUARANTINED", f"Agent '{passport.agent_id}' is QUARANTINED.")
        if key_id is not None and not hmac.compare_digest(str(key_id), passport.key_id):
            return _decision(False, "DENY_KEY_MISMATCH",
                             f"Provided key_id '{key_id}' does not match active key_id '{passport.key_id}'.")
        if not scope:
            return _decision(False, "DENY_OUT_OF_SCOPE", "Empty action scope (default-deny).")
        if scope in passport.denied_scopes:
            return _decision(False, "DENY_EXPLICIT_POLICY", f"Scope '{scope}' is explicitly denied by agent policy.")
        if scope in passport.allowed_scopes:
            return _decision(True, "ALLOW", f"Scope '{scope}' is permitted for agent '{passport.agent_id}'.")
        return _decision(False, "DENY_OUT_OF_SCOPE", f"Scope '{scope}' is not in allowed_scopes (default-deny).")

    # ------------------------------------------------------------------ persistenza autenticata
    def _compute_mac(self, body: Dict[str, Any]) -> str:
        return hmac.new(self._integrity_key, _canonical_bytes(body), hashlib.sha256).hexdigest()

    def save(self) -> None:
        if self.storage_path is None:
            raise IdentityError("Cannot save registry without a configured storage_path.")
        with self._lock:
            self._generation += 1
            body = {
                "schema_version": REGISTRY_SCHEMA_VERSION,
                "generation": self._generation,
                "agents": {aid: p.to_dict() for aid, p in self._agents.items()},
            }
            atomic_write_json(self.storage_path, {**body, "mac": self._compute_mac(body)})

    def load(self) -> None:
        if self.storage_path is None:
            raise IdentityError("Cannot load registry without a configured storage_path.")
        with self._lock:
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise PolicyTamperingError(f"Identity registry is unreadable: {exc}") from exc
            if not isinstance(raw, dict) or not isinstance(raw.get("agents"), dict):
                raise PolicyTamperingError("Invalid identity registry JSON structure.")
            saved_mac = raw.get("mac")
            body = {k: v for k, v in raw.items() if k != "mac"}
            if not isinstance(saved_mac, str) or not hmac.compare_digest(saved_mac, self._compute_mac(body)):
                raise PolicyTamperingError("Identity registry HMAC mismatch: persisted file was modified.")

            loaded: Dict[str, AgentPassport] = {}
            for key_entry, entry in raw["agents"].items():
                try:
                    allowed = tuple(entry["allowed_scopes"])
                    denied = tuple(entry["denied_scopes"])
                    passport = AgentPassport(
                        agent_id=entry["agent_id"],
                        role=entry["role"],
                        allowed_scopes=allowed,
                        denied_scopes=denied,
                        policy_version=entry["policy_version"],
                        policy_hash=entry["policy_hash"],
                        key_id=entry["key_id"],
                        status=entry["status"],
                        strike_count=int(entry["strike_count"]),
                        created_at=str(entry["created_at"]),
                        updated_at=str(entry["updated_at"]),
                    )
                except (KeyError, TypeError, ValueError) as exc:
                    raise PolicyTamperingError(f"Missing or invalid passport fields for '{key_entry}'.") from exc
                if key_entry != passport.agent_id or passport.status not in VALID_STATUSES:
                    raise PolicyTamperingError(f"Inconsistent passport entry '{key_entry}'.")
                expected_hash = compute_policy_hash(passport.agent_id, passport.role, allowed, denied,
                                                    passport.policy_version)
                if passport.policy_hash != expected_hash:
                    raise PolicyTamperingError(f"Policy hash mismatch for agent '{passport.agent_id}'.")
                loaded[passport.agent_id] = passport
            self._agents = loaded
            self._generation = int(raw.get("generation", 0))

    def _persist_if_configured(self) -> None:
        if self.storage_path is not None:
            self.save()
