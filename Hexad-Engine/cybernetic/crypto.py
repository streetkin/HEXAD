"""Crypto-agile keyring and pluggable signature providers for HEXAD 2.0.

Limiti dichiarati (onestà di progetto):
- Gli algoritmi integrati sono HMAC simmetrici (solo standard library). Chi verifica
  possiede lo stesso segreto di chi firma: c'è autenticazione, NON non-ripudio.
  Firme asimmetriche (Ed25519 / ML-DSA) richiedono un provider esterno registrabile.
- Con `storage_path` i segreti sono persistiti in chiaro (JSON, permessi 0600 dove il
  sistema li supporta). Il file va tenuto fuori dalla portata degli agenti governati:
  chi lo legge può firmare a nome di chiunque.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional


class CryptoError(Exception):
    """Base exception for cryptographic keyring operations."""


class KeyRevokedOrMissingError(CryptoError):
    """Raised when an agent has no active, non-expired, unrevoked signing key."""


class UnsupportedAlgorithmError(CryptoError):
    """Raised when a requested cryptographic algorithm is not registered."""


class KeyringTamperingError(CryptoError):
    """Raised when the persisted keyring is malformed or inconsistent."""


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


# Provider integrati: immutabili e risolti PRIMA del registro estendibile, così nemmeno una
# scrittura diretta su PROVIDERS può sostituirli.
_BUILTIN_PROVIDERS: Mapping[str, CryptoProvider] = MappingProxyType(
    {p.algorithm_name: p for p in (HmacSha256Provider(), HmacSha512Provider(), HmacSha3_256Provider())}
)
BUILTIN_ALGORITHMS = frozenset(_BUILTIN_PROVIDERS)

PROVIDERS: Dict[str, CryptoProvider] = dict(_BUILTIN_PROVIDERS)
_PROVIDERS_LOCK = threading.RLock()


def register_provider(provider: CryptoProvider) -> None:
    """Registra un provider aggiuntivo. Rifiuta built-in e nomi già registrati."""
    if not isinstance(provider, CryptoProvider):
        raise CryptoError("provider must be an instance of CryptoProvider.")
    alg = provider.algorithm_name
    if not isinstance(alg, str) or not alg.strip():
        raise CryptoError("provider.algorithm_name must be a non-empty string.")
    with _PROVIDERS_LOCK:
        if alg in BUILTIN_ALGORITHMS:
            raise CryptoError(f"Built-in provider {alg!r} cannot be overridden.")
        if alg in PROVIDERS:
            raise CryptoError(f"Provider {alg!r} is already registered and cannot be replaced.")
        PROVIDERS[alg] = provider


def get_provider(algorithm: str) -> CryptoProvider:
    """Look up a registered CryptoProvider or raise UnsupportedAlgorithmError."""
    builtin = _BUILTIN_PROVIDERS.get(algorithm)
    if builtin is not None:
        return builtin
    with _PROVIDERS_LOCK:
        provider = PROVIDERS.get(algorithm)
    if provider is None:
        raise UnsupportedAlgorithmError(f"Unsupported cryptographic algorithm: {algorithm!r}")
    return provider


KEY_STATUSES = frozenset({"ACTIVE", "ROTATED", "REVOKED", "EXPIRED"})
HISTORICAL_STATUSES = KEY_STATUSES  # verifica crittografica di firme passate per ogni stato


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


def atomic_write_json(path: Path, payload: Any, private: bool = False) -> None:
    """Scrittura atomica (tmp + fsync + os.replace) di un JSON canonico."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".tmp_{path.stem}_", suffix=".json", delete=False
        ) as fh:
            tmp_path = Path(fh.name)
            json.dump(payload, fh, indent=2, sort_keys=True, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        if private:
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class CryptoAgileKeyring:
    """Thread-safe crypto-agile keyring: hot rotation, TTL, surgical revocation, optional persistence."""

    SCHEMA_VERSION = "2.0.0"

    def __init__(self, storage_path: str | Path | None = None) -> None:
        self._lock = threading.RLock()
        self.storage_path: Optional[Path] = Path(storage_path) if storage_path is not None else None
        self._records: Dict[str, KeyRecord] = {}
        self._secrets: Dict[str, bytes] = {}
        self._agent_seq: Dict[str, int] = {}
        self._agent_keys: Dict[str, List[str]] = {}
        self._master_integrity_key: bytes = secrets.token_bytes(32)
        if self.storage_path is not None:
            if self.storage_path.exists():
                self._load()
            else:
                self._save()

    # ------------------------------------------------------------------ persistenza
    def _save(self) -> None:
        if self.storage_path is None:
            return
        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "master_integrity_key": self._master_integrity_key.hex(),
            "agent_seq": dict(self._agent_seq),
            "agent_keys": {a: list(k) for a, k in self._agent_keys.items()},
            "records": {kid: asdict(rec) for kid, rec in self._records.items()},
            "secrets": {kid: sec.hex() for kid, sec in self._secrets.items()},
        }
        atomic_write_json(self.storage_path, payload, private=True)

    def _load(self) -> None:
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
            master = bytes.fromhex(raw["master_integrity_key"])
            records = {kid: KeyRecord(**rec) for kid, rec in raw["records"].items()}
            key_secrets = {kid: bytes.fromhex(sec) for kid, sec in raw["secrets"].items()}
            agent_seq = {str(a): int(n) for a, n in raw["agent_seq"].items()}
            agent_keys = {str(a): [str(k) for k in ks] for a, ks in raw["agent_keys"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise KeyringTamperingError(f"Persisted keyring is unreadable or malformed: {exc}") from exc
        if len(master) < 32:
            raise KeyringTamperingError("Master integrity key is too short.")
        if set(records) != set(key_secrets):
            raise KeyringTamperingError("Keyring records and secrets are inconsistent.")
        listed = [k for ks in agent_keys.values() for k in ks]
        if sorted(listed) != sorted(records):
            raise KeyringTamperingError("Keyring agent index does not match key records.")
        for kid, rec in records.items():
            if rec.key_id != kid or rec.status not in KEY_STATUSES or kid not in agent_keys.get(rec.agent_id, []):
                raise KeyringTamperingError(f"Inconsistent key record {kid!r}.")
        self._master_integrity_key = master
        self._records = records
        self._secrets = key_secrets
        self._agent_seq = agent_seq
        self._agent_keys = agent_keys

    def integrity_key(self, purpose: str) -> bytes:
        """Chiave HMAC derivata e separata per scopo (identity, ledger-anchor, antibodies...)."""
        if not isinstance(purpose, str) or not purpose:
            raise CryptoError("purpose must be a non-empty string.")
        with self._lock:
            return hmac.new(self._master_integrity_key, f"hexad-integrity:{purpose}".encode("utf-8"), hashlib.sha256).digest()

    # ------------------------------------------------------------------ ciclo di vita chiavi
    def _refresh_expiration(self, record: KeyRecord, current_time: datetime) -> KeyRecord:
        if record.status == "ACTIVE" and record.expires_at is not None:
            exp_dt = _normalize_now(datetime.fromisoformat(record.expires_at))
            if current_time >= exp_dt:
                updated = replace(record, status="EXPIRED")
                self._records[record.key_id] = updated
                self._save()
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

        with self._lock:
            # Mark any existing ACTIVE key for this agent as ROTATED
            for existing_kid in self._agent_keys.get(clean_agent_id, []):
                rec = self._refresh_expiration(self._records[existing_kid], current_time)
                if rec.status == "ACTIVE":
                    self._records[existing_kid] = replace(rec, status="ROTATED")

            seq = self._agent_seq.get(clean_agent_id, 0) + 1
            self._agent_seq[clean_agent_id] = seq
            key_id = f"{clean_agent_id}-k{seq:03d}"

            expires_at = (
                (current_time + timedelta(seconds=ttl_seconds)).isoformat() if ttl_seconds is not None else None
            )
            record = KeyRecord(
                key_id=key_id,
                agent_id=clean_agent_id,
                algorithm=provider.algorithm_name,
                status="ACTIVE",
                created_at=current_time.isoformat(),
                expires_at=expires_at,
            )
            self._records[key_id] = record
            self._secrets[key_id] = provider.generate_key_material()
            self._agent_keys.setdefault(clean_agent_id, []).append(key_id)
            self._save()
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
        with self._lock:
            target_alg = new_algorithm
            if target_alg is None:
                existing_kids = self._agent_keys.get(clean_agent_id, [])
                target_alg = self._records[existing_kids[-1]].algorithm if existing_kids else "HMAC-SHA256"
            return self.issue_key(agent_id=clean_agent_id, algorithm=target_alg, ttl_seconds=ttl_seconds, now=now)

    def revoke_key(self, key_id: str, reason: str, now: Optional[datetime] = None) -> KeyRecord:
        with self._lock:
            record = self._records.get(key_id)
            if record is None:
                raise KeyRevokedOrMissingError(f"Unknown key_id: {key_id!r}")
            updated = replace(
                record,
                status="REVOKED",
                revoked_at=_normalize_now(now).isoformat(),
                revocation_reason=reason,
            )
            self._records[key_id] = updated
            self._save()
            return updated

    def revoke_agent_keys(self, agent_id: str, reason: str, now: Optional[datetime] = None) -> List[KeyRecord]:
        clean_agent_id = agent_id.strip() if isinstance(agent_id, str) else agent_id
        current_time = _normalize_now(now)
        with self._lock:
            revoked: List[KeyRecord] = []
            for kid in self._agent_keys.get(clean_agent_id, []):
                if self._records[kid].status != "REVOKED":
                    revoked.append(self.revoke_key(kid, reason=reason, now=current_time))
            return revoked

    def get_active_key(self, agent_id: str, now: Optional[datetime] = None) -> Optional[KeyRecord]:
        current_time = _normalize_now(now)
        with self._lock:
            for kid in reversed(self._agent_keys.get(agent_id, [])):
                rec = self._refresh_expiration(self._records[kid], current_time)
                if rec.status == "ACTIVE":
                    return rec
            return None

    def get_record(self, key_id: str) -> Optional[KeyRecord]:
        with self._lock:
            return self._records.get(key_id)

    def list_agent_keys(self, agent_id: str) -> List[KeyRecord]:
        with self._lock:
            return [self._records[k] for k in self._agent_keys.get(agent_id, [])]

    def export_secret_hex(self, key_id: str) -> str:
        """Consegna il segreto di una chiave ACTIVE al suo titolare (credenziale HMAC)."""
        with self._lock:
            record = self._records.get(key_id)
            if record is None or record.status != "ACTIVE":
                raise KeyRevokedOrMissingError(f"Key {key_id!r} is not ACTIVE: secret not exportable.")
            return self._secrets[key_id].hex()

    # ------------------------------------------------------------------ firma / verifica
    def sign_for_agent(self, agent_id: str, payload: bytes | str, now: Optional[datetime] = None) -> Dict[str, str]:
        with self._lock:
            active = self.get_active_key(agent_id, now=now)
            if active is None:
                raise KeyRevokedOrMissingError(f"No active non-expired key available for agent '{agent_id}'.")
            provider = get_provider(active.algorithm)
            sig = provider.sign(_to_payload_bytes(payload), self._secrets[active.key_id])
            return {"key_id": active.key_id, "algorithm": active.algorithm, "signature": sig}

    def verify_signature(
        self,
        key_id: str,
        payload: bytes | str,
        signature: str,
        allow_historical: bool = False,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        allow_historical=False: verifica live, valida solo con chiave ACTIVE.
        allow_historical=True: verifica d'audit di firme passate per chiavi ACTIVE, ROTATED,
        REVOKED o EXPIRED; `key_status` è sempre riportato, così l'auditor vede lo stato attuale.
        """
        with self._lock:
            record = self._records.get(key_id)
            if record is None:
                return {"valid": False, "key_id": key_id, "agent_id": None, "algorithm": None,
                        "key_status": None, "reason": "Unknown key_id."}
            record = self._refresh_expiration(record, _normalize_now(now))
            secret = self._secrets[record.key_id]

        base = {"key_id": record.key_id, "agent_id": record.agent_id,
                "algorithm": record.algorithm, "key_status": record.status}
        if not allow_historical and record.status != "ACTIVE":
            return {**base, "valid": False,
                    "reason": f"Key status '{record.status}' is not ACTIVE for live verification."}
        if allow_historical and record.status not in HISTORICAL_STATUSES:
            return {**base, "valid": False,
                    "reason": f"Key status '{record.status}' is not eligible for historical verification."}
        try:
            provider = get_provider(record.algorithm)
            is_valid = provider.verify(_to_payload_bytes(payload), signature, secret)
        except (UnsupportedAlgorithmError, CryptoError):
            is_valid = False
        if not is_valid:
            return {**base, "valid": False, "reason": "Signature cryptographic verification failed."}
        return {**base, "valid": True, "reason": "Signature verified."}
