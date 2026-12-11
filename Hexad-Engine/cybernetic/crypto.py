"""Crypto-agile keyring and pluggable signature providers for HEXAD 2.0."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional


class CryptoError(Exception):
    """Base exception for cryptographic keyring operations."""


class KeyRevokedOrMissingError(CryptoError):
    """Raised when an agent has no active, non-expired, unrevoked signing key."""


class UnsupportedAlgorithmError(CryptoError):
    """Raised when a requested cryptographic algorithm is not registered."""


class CryptoProvider(ABC):
    """Abstract interface for pluggable signing and verification algorithms."""

    @property
    @abstractmethod
    def algorithm_name(self) -> str:
        """Canonical identifier of the signature algorithm."""

    @abstractmethod
    def generate_key_material(self) -> bytes:
        """Generate fresh cryptographic key material."""

    @abstractmethod
    def sign(self, payload: bytes, key_material: bytes) -> str:
        """Produce a hex-encoded signature for payload."""

    @abstractmethod
    def verify(self, payload: bytes, signature: str, key_material: bytes) -> bool:
        """Verify signature against payload using constant-time comparison."""


class _BaseHmacProvider(CryptoProvider):
    """Shared HMAC implementation parameterized by digest and key size."""

    _alg_name: str
    _digest_name: str
    _key_bytes: int

    @property
    def algorithm_name(self) -> str:
        return self._alg_name

    def generate_key_material(self) -> bytes:
        return secrets.token_bytes(self._key_bytes)

    def sign(self, payload: bytes, key_material: bytes) -> str:
        return hmac.new(key_material, payload, self._digest_name).hexdigest()

    def verify(self, payload: bytes, signature: str, key_material: bytes) -> bool:
        if not isinstance(signature, str):
            return False
        expected = self.sign(payload, key_material)
        return hmac.compare_digest(expected, signature)


class HmacSha256Provider(_BaseHmacProvider):
    _alg_name = "HMAC-SHA256"
    _digest_name = "sha256"
    _key_bytes = 32


class HmacSha512Provider(_BaseHmacProvider):
    _alg_name = "HMAC-SHA512"
    _digest_name = "sha512"
    _key_bytes = 64


class HmacSha3_256Provider(_BaseHmacProvider):
    _alg_name = "HMAC-SHA3-256"
    _digest_name = "sha3_256"
    _key_bytes = 32


PROVIDERS: Dict[str, CryptoProvider] = {}


def register_provider(provider: CryptoProvider) -> None:
    """Register a CryptoProvider instance in the global PROVIDERS registry."""
    if not isinstance(provider, CryptoProvider):
        raise CryptoError("provider must be an instance of CryptoProvider.")
    alg = provider.algorithm_name
    if not isinstance(alg, str) or not alg.strip():
        raise CryptoError("provider.algorithm_name must be a non-empty string.")
    PROVIDERS[alg] = provider


def get_provider(algorithm: str) -> CryptoProvider:
    """Look up a registered CryptoProvider or raise UnsupportedAlgorithmError."""
    provider = PROVIDERS.get(algorithm)
    if provider is None:
        raise UnsupportedAlgorithmError(f"Unsupported cryptographic algorithm: {algorithm!r}")
    return provider


register_provider(HmacSha256Provider())
register_provider(HmacSha512Provider())
register_provider(HmacSha3_256Provider())


@dataclass(frozen=True)
class KeyRecord:
    """Public metadata record for an agent cryptographic key (never holds secret bytes)."""

    key_id: str
    agent_id: str
    algorithm: str
    status: str
    created_at: str
    expires_at: Optional[str] = None
    revoked_at: Optional[str] = None
    revocation_reason: Optional[str] = None

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "key_id": self.key_id,
            "agent_id": self.agent_id,
            "algorithm": self.algorithm,
            "status": self.status,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "revoked_at": self.revoked_at,
            "revocation_reason": self.revocation_reason,
        }


def _normalize_now(now: Optional[datetime]) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _to_payload_bytes(payload: bytes | str) -> bytes:
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, str):
        return payload.encode("utf-8")
    raise CryptoError(f"Unsupported payload type: {type(payload).__name__}")


class CryptoAgileKeyring:
    """In-memory crypto-agile keyring supporting hot algorithm rotation, TTL, and surgical revocation."""

    def __init__(self) -> None:
        self._records: Dict[str, KeyRecord] = {}
        self._secrets: Dict[str, bytes] = {}
        self._agent_seq: Dict[str, int] = {}
        self._agent_keys: Dict[str, List[str]] = {}

    def _refresh_expiration(self, record: KeyRecord, current_time: datetime) -> KeyRecord:
        if record.status == "ACTIVE" and record.expires_at is not None:
            exp_dt = _normalize_now(datetime.fromisoformat(record.expires_at))
            if current_time >= exp_dt:
                updated = replace(record, status="EXPIRED")
                self._records[record.key_id] = updated
                return updated
        return record

    def issue_key(
        self,
        agent_id: str,
        algorithm: str = "HMAC-SHA256",
        ttl_seconds: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> KeyRecord:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise CryptoError("agent_id must be a non-empty string.")
        clean_agent_id = agent_id.strip()
        if ttl_seconds is not None and ttl_seconds <= 0:
            raise CryptoError("ttl_seconds must be positive when specified.")

        provider = get_provider(algorithm)
        current_time = _normalize_now(now)

        # Mark any existing ACTIVE key for this agent as ROTATED
        for existing_kid in self._agent_keys.get(clean_agent_id, []):
            rec = self._refresh_expiration(self._records[existing_kid], current_time)
            if rec.status == "ACTIVE":
                self._records[existing_kid] = replace(rec, status="ROTATED")

        seq = self._agent_seq.get(clean_agent_id, 0) + 1
        self._agent_seq[clean_agent_id] = seq
        key_id = f"{clean_agent_id}-k{seq:03d}"

        expires_at = (
            (current_time + timedelta(seconds=ttl_seconds)).isoformat()
            if ttl_seconds is not None
            else None
        )
        secret_bytes = provider.generate_key_material()
        record = KeyRecord(
            key_id=key_id,
            agent_id=clean_agent_id,
            algorithm=provider.algorithm_name,
            status="ACTIVE",
            created_at=current_time.isoformat(),
            expires_at=expires_at,
        )
        self._records[key_id] = record
        self._secrets[key_id] = secret_bytes
        self._agent_keys.setdefault(clean_agent_id, []).append(key_id)
        return record

    def rotate_key(
        self,
        agent_id: str,
        new_algorithm: Optional[str] = None,
        ttl_seconds: Optional[int] = None,
        reason: str = "rotation",
        now: Optional[datetime] = None,
    ) -> KeyRecord:
        del reason  # Retained in signature for audit/caller clarity
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise CryptoError("agent_id must be a non-empty string.")
        clean_agent_id = agent_id.strip()

        target_alg = new_algorithm
        if target_alg is None:
            existing_kids = self._agent_keys.get(clean_agent_id, [])
            if existing_kids:
                target_alg = self._records[existing_kids[-1]].algorithm
            else:
                target_alg = "HMAC-SHA256"

        return self.issue_key(
            agent_id=clean_agent_id,
            algorithm=target_alg,
            ttl_seconds=ttl_seconds,
            now=now,
        )

    def revoke_key(
        self,
        key_id: str,
        reason: str,
        now: Optional[datetime] = None,
    ) -> KeyRecord:
        record = self._records.get(key_id)
        if record is None:
            raise KeyRevokedOrMissingError(f"Unknown key_id: {key_id!r}")
        current_time = _normalize_now(now)
        updated = replace(
            record,
            status="REVOKED",
            revoked_at=current_time.isoformat(),
            revocation_reason=reason,
        )
        self._records[key_id] = updated
        return updated

    def revoke_agent_keys(
        self,
        agent_id: str,
        reason: str,
        now: Optional[datetime] = None,
    ) -> List[KeyRecord]:
        revoked: List[KeyRecord] = []
        current_time = _normalize_now(now)
        for kid in self._agent_keys.get(agent_id, []):
            rec = self._records[kid]
            if rec.status != "REVOKED":
                revoked.append(self.revoke_key(kid, reason=reason, now=current_time))
        return revoked

    def get_active_key(
        self,
        agent_id: str,
        now: Optional[datetime] = None,
    ) -> Optional[KeyRecord]:
        current_time = _normalize_now(now)
        for kid in reversed(self._agent_keys.get(agent_id, [])):
            rec = self._refresh_expiration(self._records[kid], current_time)
            if rec.status == "ACTIVE":
                return rec
        return None

    def sign_for_agent(
        self,
        agent_id: str,
        payload: bytes | str,
        now: Optional[datetime] = None,
    ) -> Dict[str, str]:
        active = self.get_active_key(agent_id, now=now)
        if active is None:
            raise KeyRevokedOrMissingError(f"No active non-expired key available for agent '{agent_id}'.")
        provider = get_provider(active.algorithm)
        payload_bytes = _to_payload_bytes(payload)
        sig = provider.sign(payload_bytes, self._secrets[active.key_id])
        return {
            "key_id": active.key_id,
            "algorithm": active.algorithm,
            "signature": sig,
        }

    def verify_signature(
        self,
        key_id: str,
        payload: bytes | str,
        signature: str,
        allow_historical: bool = False,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        record = self._records.get(key_id)
        if record is None:
            return {
                "valid": False,
                "key_id": key_id,
                "agent_id": None,
                "algorithm": None,
                "key_status": None,
                "reason": "Unknown key_id.",
            }

        current_time = _normalize_now(now)
        record = self._refresh_expiration(record, current_time)

        if not allow_historical and record.status != "ACTIVE":
            return {
                "valid": False,
                "key_id": record.key_id,
                "agent_id": record.agent_id,
                "algorithm": record.algorithm,
                "key_status": record.status,
                "reason": f"Key status '{record.status}' is not ACTIVE for live verification.",
            }

        if allow_historical and record.status not in {"ACTIVE", "ROTATED"}:
            return {
                "valid": False,
                "key_id": record.key_id,
                "agent_id": record.agent_id,
                "algorithm": record.algorithm,
                "key_status": record.status,
                "reason": f"Key status '{record.status}' is not eligible for historical verification.",
            }

        provider = get_provider(record.algorithm)
        payload_bytes = _to_payload_bytes(payload)
        is_valid = provider.verify(payload_bytes, signature, self._secrets[record.key_id])
        if not is_valid:
            return {
                "valid": False,
                "key_id": record.key_id,
                "agent_id": record.agent_id,
                "algorithm": record.algorithm,
                "key_status": record.status,
                "reason": "Signature cryptographic verification failed.",
            }

        return {
            "valid": True,
            "key_id": record.key_id,
            "agent_id": record.agent_id,
            "algorithm": record.algorithm,
            "key_status": record.status,
            "reason": "Signature verified.",
        }
