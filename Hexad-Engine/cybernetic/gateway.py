"""Unified thread-safe multi-agent cybernetic gateway with authenticated requests and surgical quarantine.

Modello di sicurezza (Sprint B):
- Ogni richiesta di un agente è autenticata: `key_id` attivo + `nonce` univoco + firma HMAC
  sul JSON canonico {"agent_id","action_scope","action_detail","nonce"}. Niente separatori
  ambigui, niente replay (i nonce consumati sono registrati nel ledger ancorato e ricostruiti
  al riavvio).
- Gli scope che richiedono un umano sono configurati nel gateway, mai passati dal chiamante.
  L'approvazione è una firma di un approvatore registrato, legata a quella specifica richiesta.
- Solo le violazioni di policy di richieste autenticate accumulano strike: chi non possiede la
  chiave dell'agente non può metterlo in quarantena né iniettare anticorpi.
- Chiavi, registro (HMAC), anticorpi (HMAC) e ledger (catena + ancora firmata) sopravvivono al
  riavvio; all'avvio il gateway verifica il ledger e lo confronta con il registro (fail-closed).

Limiti dichiarati: HMAC simmetrico (il gateway può firmare a nome di chiunque: autenticazione,
non non-ripudio); un solo processo writer per workspace; il keyring va protetto dal filesystem.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .crypto import CryptoAgileKeyring, atomic_write_json, get_provider
from .identity import AgentIdentityRegistry, IdentityError, PolicyTamperingError, normalize_scope
from .ledger import ImmutableAuditLedger, LedgerTamperingError

GATEWAY_SIGNER_ID = "__hexad_gateway__"
HUMAN_PRINCIPAL_PREFIX = "human:"

# Solo queste violazioni, da richieste AUTENTICATE, accumulano strike
POLICY_VIOLATION_VERDICTS = frozenset({"DENY_EXPLICIT_POLICY", "DENY_OUT_OF_SCOPE", "BLOCK_ANTIBODY"})
VIOLATION_VERDICTS = POLICY_VIOLATION_VERDICTS  # alias retro-compatibile
AUTH_FAILURE_VERDICTS = frozenset({"DENY_UNAUTHENTICATED", "DENY_KEY_MISMATCH", "DENY_INVALID_SIGNATURE", "DENY_REPLAY"})

_NONCE_RE = re.compile(r"^[A-Za-z0-9_\-]{16,128}$")
_APPROVER_RE = re.compile(r"^[a-z0-9][a-z0-9_.\-]{2,63}$")


class GatewayError(Exception):
    """Raised on invalid CyberneticGateway configuration, tampering or human-gate violations."""


# =============================================================================
# Normalizzazione e payload canonici (condivisi da client e gateway)
# =============================================================================
def normalize_action_detail(detail: str) -> str:
    """NFKC, strip, minuscolo, spazi/tab compressi, '//' -> '/', '\\\\' -> '\\'."""
    text = unicodedata.normalize("NFKC", detail if isinstance(detail, str) else "")
    text = re.sub(r"\s+", " ", text.strip().lower())
    text = re.sub(r"/{2,}", "/", text)
    return re.sub(r"\\{2,}", r"\\", text)


def normalize_action(action_scope: str, action_detail: str) -> Tuple[str, str]:
    scope = normalize_scope(unicodedata.normalize("NFKC", action_scope)) if isinstance(action_scope, str) else ""
    return scope, normalize_action_detail(action_detail)


def _canonical(payload: Dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_action_payload(agent_id: str, action_scope: str, action_detail: str, nonce: str) -> str:
    return _canonical({"agent_id": agent_id, "action_scope": action_scope,
                       "action_detail": action_detail, "nonce": nonce})


def canonical_human_approval_payload(approver_id: str, agent_id: str, action_scope: str,
                                     action_detail: str, request_nonce: str) -> str:
    return _canonical({"type": "human_approval", "approver_id": approver_id, "agent_id": agent_id,
                       "action_scope": action_scope, "action_detail": action_detail, "nonce": request_nonce})


def canonical_release_payload(approver_id: str, agent_id: str, nonce: str) -> str:
    return _canonical({"type": "release_from_quarantine", "approver_id": approver_id,
                       "agent_id": agent_id, "nonce": nonce})


@dataclass(frozen=True)
class Credential:
    """Credenziale HMAC consegnata una sola volta al titolare (agente o approvatore umano)."""

    principal_id: str
    key_id: str
    algorithm: str
    secret_hex: str = field(repr=False)

    def sign(self, payload: str) -> str:
        return get_provider(self.algorithm).sign(payload.encode("utf-8"), bytes.fromhex(self.secret_hex))


def new_nonce() -> str:
    return secrets.token_hex(16)


def sign_action(credential: Credential, action_scope: str, action_detail: str = "",
                nonce: Optional[str] = None) -> Dict[str, str]:
    """Lato agente: produce key_id, nonce e payload_signature per evaluate_action."""
    nonce = nonce or new_nonce()
    payload = canonical_action_payload(credential.principal_id, action_scope, action_detail, nonce)
    return {"key_id": credential.key_id, "nonce": nonce, "payload_signature": credential.sign(payload)}


def sign_human_approval(approver: Credential, agent_id: str, action_scope: str, action_detail: str,
                        request_nonce: str) -> Dict[str, str]:
    """Lato umano: approva UNA richiesta specifica (agente, scope, dettaglio, nonce)."""
    payload = canonical_human_approval_payload(approver.principal_id, agent_id, action_scope,
                                               action_detail, request_nonce)
    return {"approver_id": approver.principal_id, "signature": approver.sign(payload)}


def sign_release(approver: Credential, agent_id: str, nonce: Optional[str] = None) -> Dict[str, str]:
    """Lato umano: autorizza il rilascio dalla quarantena di un agente."""
    nonce = nonce or new_nonce()
    payload = canonical_release_payload(approver.principal_id, agent_id, nonce)
    return {"approver_id": approver.principal_id, "nonce": nonce, "signature": approver.sign(payload)}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# =============================================================================
# Gateway
# =============================================================================
class CyberneticGateway:
    """Thread-safe governance gateway uniting Identity, Keyring, Quarantine, Antibodies, and Signed Ledger."""

    def __init__(
        self,
        workspace_dir: str | Path,
        strike_threshold: int = 3,
        default_algorithm: str = "HMAC-SHA256",
        require_human_scopes: Iterable[str] = (),
        keyring_path: str | Path | None = None,
    ) -> None:
        if strike_threshold < 1:
            raise GatewayError("strike_threshold must be >= 1.")
        get_provider(default_algorithm)
        if isinstance(require_human_scopes, str):
            raise GatewayError("require_human_scopes must be an iterable of scopes, not a single string.")

        self.workspace_dir = Path(workspace_dir).resolve()
        self.cybernetic_dir = self.workspace_dir / ".hexad" / "cybernetic"
        self.cybernetic_dir.mkdir(parents=True, exist_ok=True)

        self.strike_threshold = strike_threshold
        self.default_algorithm = default_algorithm
        self.require_human_scopes = frozenset(normalize_scope(s) for s in require_human_scopes)
        self.lock = threading.RLock()

        try:
            self.keyring = CryptoAgileKeyring(storage_path=Path(keyring_path) if keyring_path
                                              else self.cybernetic_dir / "keyring.json")
            self.registry = AgentIdentityRegistry(
                storage_path=self.cybernetic_dir / "agent_identities.json",
                integrity_key=self.keyring.integrity_key("identity-registry"),
            )
            self.ledger = ImmutableAuditLedger(
                ledger_path=self.cybernetic_dir / "cybernetic_ledger.jsonl",
                integrity_key=self.keyring.integrity_key("ledger-anchor"),
            )
            # Un append interrotto da un crash, annunciato da un pending firmato, viene completato/annullato
            self.ledger_recovery = self.ledger.recover_interrupted_append()
            self.ledger.assert_integrity()
        except (PolicyTamperingError, LedgerTamperingError) as exc:
            raise GatewayError(f"FAIL-CLOSED: persisted cybernetic state failed integrity checks: {exc}") from exc

        self._antibodies_path = self.cybernetic_dir / "antibodies.json"
        self._antibody_key = self.keyring.integrity_key("antibodies")
        self._antibodies: Dict[Tuple[str, str], Dict[str, Any]] = self._load_antibodies()

        if self.keyring.get_active_key(GATEWAY_SIGNER_ID) is None:
            self.keyring.issue_key(GATEWAY_SIGNER_ID, algorithm=default_algorithm)

        entries = self.ledger.read_entries()
        self._used_nonces = {e.nonce for e in entries if e.nonce}
        self._cross_check_registry_with_ledger(entries)

    # ------------------------------------------------------------------ stato persistito
    @property
    def _gateway_key_ids(self) -> List[str]:
        return [r.key_id for r in self.keyring.list_agent_keys(GATEWAY_SIGNER_ID)]

    def _antibody_mac(self, items: List[Dict[str, Any]]) -> str:
        return _antibody_mac(self._antibody_key, items)

    def _load_antibodies(self) -> Dict[Tuple[str, str], Dict[str, Any]]:
        return _load_antibody_store(self._antibodies_path, self._antibody_key)

    def _save_antibodies(self) -> None:
        items = sorted(self._antibodies.values(), key=lambda a: (a["action_scope"], a["action_detail"]))
        atomic_write_json(self._antibodies_path, {"antibodies": items, "mac": self._antibody_mac(items)})

    def _cross_check_registry_with_ledger(self, entries) -> None:
        """Anti-rollback: lo stato del registro deve coincidere con gli eventi firmati del ledger."""
        if not _registry_matches_ledger(self.registry, entries):
            raise GatewayError(
                "FAIL-CLOSED: identity registry does not match the signed ledger (rollback or out-of-band edit)."
            )

    def _sign_entry_hash(self, entry_hash: str) -> Dict[str, str]:
        return self.keyring.sign_for_agent(GATEWAY_SIGNER_ID, entry_hash)

    def _credential_for(self, principal_id: str, key_id: str, algorithm: str) -> Credential:
        return Credential(principal_id=principal_id, key_id=key_id, algorithm=algorithm,
                          secret_hex=self.keyring.export_secret_hex(key_id))

    def _append(self, **kwargs: Any):
        return self.ledger.append_event(signer=self._sign_entry_hash, **kwargs)

    # ------------------------------------------------------------------ agenti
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
        if isinstance(agent_id, str) and (agent_id.strip().startswith(HUMAN_PRINCIPAL_PREFIX)
                                          or agent_id.strip().startswith("__")):
            raise IdentityError("agent_id uses a reserved prefix.")
        with self.lock:
            passport = self.registry.register_agent(
                agent_id=agent_id, role=role, allowed_scopes=allowed_scopes,
                denied_scopes=denied_scopes, policy_version=policy_version,
            )
            key_rec = self.keyring.issue_key(passport.agent_id, algorithm=target_alg, ttl_seconds=ttl_seconds)
            passport = self.registry.update_key_id(passport.agent_id, key_rec.key_id)
            entry = self._append(
                agent_id=passport.agent_id, role=passport.role, policy_version=passport.policy_version,
                policy_hash=passport.policy_hash, key_id=passport.key_id, action_scope="cybernetic:register_agent",
                action_detail=f"algorithm={key_rec.algorithm}", verdict="AGENT_REGISTERED", allowed=True,
                reason="Agent passport and signing key issued.",
            )
            return {
                "passport": passport,
                "key": key_rec,
                "credential": self._credential_for(passport.agent_id, key_rec.key_id, key_rec.algorithm),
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
    ) -> Credential:
        with self.lock:
            passport = self.registry.get_agent(agent_id)
            if passport is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")
            if passport.status != "ACTIVE":
                raise GatewayError(f"Cannot rotate key of a {passport.status} agent.")
            new_key = self.keyring.rotate_key(agent_id, new_algorithm=new_algorithm, ttl_seconds=ttl_seconds)
            updated = self.registry.update_key_id(agent_id, new_key.key_id)
            self._append(
                agent_id=updated.agent_id, role=updated.role, policy_version=updated.policy_version,
                policy_hash=updated.policy_hash, key_id=new_key.key_id, action_scope="cybernetic:rotate_key",
                action_detail=f"algorithm={new_key.algorithm}", verdict="KEY_ROTATED", allowed=True, reason=reason,
            )
            return self._credential_for(agent_id, new_key.key_id, new_key.algorithm)

    def revoke_agent(self, agent_id: str, reason: str) -> Dict[str, Any]:
        """Revoca permanente (non rilasciabile): stato REVOKED e tutte le chiavi revocate."""
        with self.lock:
            if self.registry.get_agent(agent_id) is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")
            passport = self.registry.update_status(agent_id, "REVOKED", reason=reason)
            self.keyring.revoke_agent_keys(agent_id, reason=f"agent_revoked:{reason}")
            entry = self._append(
                agent_id=passport.agent_id, role=passport.role, policy_version=passport.policy_version,
                policy_hash=passport.policy_hash, key_id=passport.key_id, action_scope="cybernetic:revoke_agent",
                action_detail="", verdict="AGENT_REVOKED", allowed=False, reason=reason,
            )
            return {"agent_id": agent_id, "status": passport.status, "ledger_seq": entry.seq}

    # ------------------------------------------------------------------ approvatori umani
    def register_human_approver(self, approver_id: str, algorithm: Optional[str] = None) -> Credential:
        if not isinstance(approver_id, str) or not _APPROVER_RE.match(approver_id):
            raise GatewayError("approver_id must match ^[a-z0-9][a-z0-9_.-]{2,63}$.")
        principal = HUMAN_PRINCIPAL_PREFIX + approver_id
        with self.lock:
            if self.keyring.get_active_key(principal) is not None:
                raise GatewayError(f"Human approver '{approver_id}' is already registered.")
            key_rec = self.keyring.issue_key(principal, algorithm=algorithm or self.default_algorithm)
            self._append(
                agent_id=principal, role="human_approver", policy_version="v1.0.0", policy_hash="",
                key_id=key_rec.key_id, action_scope="cybernetic:register_human_approver",
                action_detail=f"algorithm={key_rec.algorithm}", verdict="HUMAN_APPROVER_REGISTERED",
                allowed=True, reason="Human approver credential issued.",
            )
            return self._credential_for(approver_id, key_rec.key_id, key_rec.algorithm)

    def revoke_human_approver(self, approver_id: str, reason: str) -> None:
        principal = HUMAN_PRINCIPAL_PREFIX + approver_id
        with self.lock:
            revoked = self.keyring.revoke_agent_keys(principal, reason=reason)
            if not revoked:
                raise GatewayError(f"Unknown or already revoked human approver '{approver_id}'.")
            self._append(
                agent_id=principal, role="human_approver", policy_version="v1.0.0", policy_hash="",
                key_id=revoked[-1].key_id, action_scope="cybernetic:revoke_human_approver", action_detail="",
                verdict="HUMAN_APPROVER_REVOKED", allowed=False, reason=reason,
            )

    def _verify_human_signature(self, approver_id: Any, payload: str, signature: Any) -> Tuple[bool, str]:
        if not isinstance(approver_id, str) or not _APPROVER_RE.match(approver_id):
            return False, "approver_id non valido."
        if not isinstance(signature, str) or not signature:
            return False, "Firma dell'approvatore mancante."
        key = self.keyring.get_active_key(HUMAN_PRINCIPAL_PREFIX + approver_id)
        if key is None:
            return False, f"Approvatore '{approver_id}' non registrato o revocato."
        res = self.keyring.verify_signature(key.key_id, payload, signature, allow_historical=False)
        if not res["valid"]:
            return False, "Firma dell'approvatore non valida."
        return True, f"Approvato da '{approver_id}' (firma verificata, {key.algorithm})."

    # ------------------------------------------------------------------ anticorpi
    @property
    def antibodies(self) -> Dict[Tuple[str, str], Dict[str, Any]]:
        with self.lock:
            return {k: dict(v) for k, v in self._antibodies.items()}

    def _store_antibody(self, scope_n: str, detail_n: str, reason: str, human_approver: Optional[str]) -> Dict[str, Any]:
        ab = {"action_scope": scope_n, "action_detail": detail_n, "reason": reason,
              "human_approver": human_approver, "created_at": _now_iso()}
        self._antibodies[(scope_n, detail_n)] = ab
        self._save_antibodies()
        return ab

    def add_antibody(self, action_scope: str, action_detail: str, reason: str,
                     human_approver: Optional[str] = None) -> Dict[str, Any]:
        """API operatore (in-process): blocca una coppia (scope, dettaglio) normalizzata per tutti gli agenti."""
        scope_n, detail_n = normalize_action(action_scope, action_detail)
        if not scope_n:
            raise GatewayError("action_scope must be a non-empty string.")
        clean_approver = human_approver.strip() if isinstance(human_approver, str) and human_approver.strip() else None
        with self.lock:
            ab = self._store_antibody(scope_n, detail_n, reason, clean_approver)
            self._append(
                agent_id=GATEWAY_SIGNER_ID, role="gateway_immune_system", policy_version="v1.0.0", policy_hash="",
                key_id=self._gateway_key_ids[-1], action_scope=scope_n, action_detail=detail_n,
                verdict="ANTIBODY_ADDED", allowed=False, human_approver=clean_approver, reason=reason,
            )
            return dict(ab)

    # ------------------------------------------------------------------ valutazione
    def evaluate_action(
        self,
        agent_id: str,
        action_scope: str,
        action_detail: str = "",
        key_id: Optional[str] = None,
        nonce: Optional[str] = None,
        payload_signature: Optional[str] = None,
        human_approval: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        raw_scope = action_scope if isinstance(action_scope, str) else ""
        raw_detail = action_detail if isinstance(action_detail, str) else ""
        scope_n, detail_n = normalize_action(raw_scope, raw_detail)

        with self.lock:
            passport = self.registry.get_agent(agent_id)
            authenticated = False
            consumed_nonce: Optional[str] = None
            approver: Optional[str] = None

            def _deny(verdict: str, reason: str) -> Dict[str, Any]:
                base = self.registry.authorize_action(agent_id, scope_n)
                base.update({"allowed": False, "verdict": verdict, "reason": reason})
                if passport is None:
                    base["key_id"] = key_id if isinstance(key_id, str) else ""
                return base

            # 1. Stato e autenticazione (nessuno strike possibile in questa fase)
            if passport is None:
                decision = self.registry.authorize_action(agent_id, scope_n)
            elif passport.status in ("REVOKED", "QUARANTINED"):
                decision = self.registry.authorize_action(agent_id, scope_n)
            elif not all(isinstance(v, str) and v for v in (key_id, nonce, payload_signature)):
                decision = _deny("DENY_UNAUTHENTICATED", "key_id, nonce and payload_signature are mandatory.")
            elif not _NONCE_RE.match(nonce):
                decision = _deny("DENY_UNAUTHENTICATED", "Invalid nonce format (16-128 chars [A-Za-z0-9_-]).")
            elif not hmac.compare_digest(key_id, passport.key_id):
                decision = _deny("DENY_KEY_MISMATCH",
                                 f"Provided key_id '{key_id}' does not match active key_id '{passport.key_id}'.")
            else:
                sig = self.keyring.verify_signature(
                    key_id, canonical_action_payload(agent_id, raw_scope, raw_detail, nonce),
                    payload_signature, allow_historical=False,
                )
                if not sig["valid"]:
                    decision = _deny("DENY_INVALID_SIGNATURE", sig["reason"])
                elif nonce in self._used_nonces:
                    decision = _deny("DENY_REPLAY", "Nonce already used: replayed request.")
                else:
                    authenticated = True
                    consumed_nonce = nonce
                    self._used_nonces.add(nonce)
                    decision = {}

            # 2. Richiesta autenticata: anticorpi, policy, gate umano
            if authenticated:
                ab = self._antibodies.get((scope_n, detail_n))
                decision = self.registry.authorize_action(agent_id, scope_n, key_id=key_id)
                if ab is not None:
                    decision.update({"allowed": False, "verdict": "BLOCK_ANTIBODY",
                                     "reason": f"Blocked by antibody: {ab['reason']}"})
                elif decision["allowed"] and scope_n in self.require_human_scopes:
                    if not isinstance(human_approval, dict):
                        ok, why = False, f"Scope '{scope_n}' requires a signed human approval."
                    else:
                        ok, why = self._verify_human_signature(
                            human_approval.get("approver_id"),
                            canonical_human_approval_payload(str(human_approval.get("approver_id")), agent_id,
                                                             raw_scope, raw_detail, nonce),
                            human_approval.get("signature"),
                        )
                    if ok:
                        approver = human_approval["approver_id"]
                        decision["reason"] = f"{decision['reason']} {why}"
                    else:
                        decision.update({"allowed": False, "verdict": "REQUIRE_HUMAN", "reason": why})

            # 3. Ledger firmato (il nonce consumato rende il replay rilevabile anche dopo un riavvio)
            entry = self._append(
                agent_id=decision["agent_id"], role=decision["role"], policy_version=decision["policy_version"],
                policy_hash=decision["policy_hash"], key_id=decision["key_id"], action_scope=raw_scope,
                action_detail=raw_detail, verdict=decision["verdict"], allowed=decision["allowed"],
                human_approver=approver, reason=decision["reason"], nonce=consumed_nonce,
            )

            # 4. Strike solo per violazioni di policy di richieste autenticate
            strike_count = passport.strike_count if passport is not None else 0
            quarantined_now = False
            if authenticated and decision["verdict"] in POLICY_VIOLATION_VERDICTS:
                updated = self.registry.record_strike(agent_id)
                strike_count = updated.strike_count
                if strike_count >= self.strike_threshold:
                    q_reason = f"Auto-quarantine after {strike_count} strikes (last verdict: {decision['verdict']})."
                    updated = self.registry.update_status(agent_id, "QUARANTINED", reason=q_reason)
                    self.keyring.revoke_agent_keys(agent_id, reason="auto_quarantine_threshold_reached")
                    self._store_antibody(scope_n, detail_n, q_reason, None)
                    self._append(
                        agent_id=updated.agent_id, role=updated.role, policy_version=updated.policy_version,
                        policy_hash=updated.policy_hash, key_id=updated.key_id, action_scope=raw_scope,
                        action_detail=raw_detail, verdict="AGENT_QUARANTINED", allowed=False, reason=q_reason,
                    )
                    decision["status"] = "QUARANTINED"
                    quarantined_now = True

            decision.update({
                "strike_count": strike_count,
                "quarantined": quarantined_now,
                "authenticated": authenticated,
                "human_approver": approver,
                "ledger_seq": entry.seq,
                "entry_hash": entry.entry_hash,
                "signature": entry.signature,
                "signature_alg": entry.signature_alg,
            })
            return decision

    # ------------------------------------------------------------------ quarantena
    def release_from_quarantine(
        self,
        agent_id: str,
        approver_id: str,
        approval_nonce: str,
        approval_signature: str,
        new_algorithm: Optional[str] = None,
        reason: str = "human_review_passed",
    ) -> Dict[str, Any]:
        target_alg = new_algorithm or self.default_algorithm
        get_provider(target_alg)
        with self.lock:
            passport = self.registry.get_agent(agent_id)
            if passport is None:
                raise IdentityError(f"Unknown agent '{agent_id}'.")
            if passport.status == "REVOKED":
                raise GatewayError(f"Agent '{agent_id}' is REVOKED: revocation is permanent and cannot be released.")
            if passport.status != "QUARANTINED":
                raise GatewayError(f"Agent '{agent_id}' is {passport.status}, not QUARANTINED: nothing to release.")
            if not isinstance(approval_nonce, str) or not _NONCE_RE.match(approval_nonce):
                raise GatewayError("Invalid approval nonce.")
            if approval_nonce in self._used_nonces:
                raise GatewayError("Approval nonce already used (replay).")
            ok, why = self._verify_human_signature(
                approver_id, canonical_release_payload(str(approver_id), agent_id, approval_nonce), approval_signature
            )
            if not ok:
                raise GatewayError(f"Release rejected: {why}")

            self._used_nonces.add(approval_nonce)
            self.registry.reset_strikes(agent_id)
            self.registry.update_status(agent_id, "ACTIVE", reason=reason)
            new_key = self.keyring.issue_key(agent_id, algorithm=target_alg)
            passport = self.registry.update_key_id(agent_id, new_key.key_id)
            entry = self._append(
                agent_id=passport.agent_id, role=passport.role, policy_version=passport.policy_version,
                policy_hash=passport.policy_hash, key_id=new_key.key_id,
                action_scope="cybernetic:release_from_quarantine", action_detail=f"algorithm={new_key.algorithm}",
                verdict="AGENT_RELEASED_BY_HUMAN", allowed=True, human_approver=approver_id, reason=reason,
                nonce=approval_nonce,
            )
            return {
                "passport": passport,
                "key": new_key,
                "credential": self._credential_for(agent_id, new_key.key_id, new_key.algorithm),
                "ledger_entry": entry,
                "agent_id": passport.agent_id,
                "status": passport.status,
                "key_id": new_key.key_id,
                "algorithm": new_key.algorithm,
                "strike_count": passport.strike_count,
                "human_approver": approver_id,
            }

    # ------------------------------------------------------------------ integrità
    def verify_system_integrity(self) -> Dict[str, Any]:
        with self.lock:
            return _verify_ledger_and_signatures(self.ledger, self.keyring)


# =============================================================================
# Helper condivisi (gateway e verificatore in sola lettura)
# =============================================================================
def _antibody_mac(key: bytes, items: List[Dict[str, Any]]) -> str:
    return hmac.new(key, _canonical({"antibodies": items}).encode("utf-8"), hashlib.sha256).hexdigest()


def _load_antibody_store(path: Path, key: bytes) -> Dict[Tuple[str, str], Dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw["antibodies"]
        mac = raw["mac"]
        if not isinstance(items, list) or not isinstance(mac, str):
            raise ValueError("invalid structure")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise GatewayError(f"FAIL-CLOSED: antibodies store unreadable: {exc}") from exc
    if not hmac.compare_digest(mac, _antibody_mac(key, items)):
        raise GatewayError("FAIL-CLOSED: antibodies store HMAC mismatch (tampering).")
    return {(ab["action_scope"], ab["action_detail"]): dict(ab) for ab in items}


def _registry_matches_ledger(registry: AgentIdentityRegistry, entries) -> bool:
    expected: Dict[str, Dict[str, str]] = {}
    for e in entries:
        if e.verdict in ("AGENT_REGISTERED", "AGENT_RELEASED_BY_HUMAN"):
            expected[e.agent_id] = {"status": "ACTIVE", "key_id": e.key_id}
        elif e.verdict == "KEY_ROTATED" and e.agent_id in expected:
            expected[e.agent_id]["key_id"] = e.key_id
        elif e.verdict == "AGENT_QUARANTINED" and e.agent_id in expected:
            expected[e.agent_id]["status"] = "QUARANTINED"
        elif e.verdict == "AGENT_REVOKED" and e.agent_id in expected:
            expected[e.agent_id]["status"] = "REVOKED"
    actual = {p.agent_id: {"status": p.status, "key_id": p.key_id} for p in registry.list_agents()}
    return expected == actual


def _verify_ledger_and_signatures(ledger: ImmutableAuditLedger, keyring: CryptoAgileKeyring) -> Dict[str, Any]:
    ledger_res = ledger.verify_integrity()
    if not ledger_res["valid"]:
        return {
            "valid": False, "ledger_valid": False, "signatures_valid": False,
            "total_entries": ledger_res["total_entries"], "verified_signatures": 0,
            "head_hash": ledger_res["head_hash"], "broken_at_seq": ledger_res["broken_at_seq"],
            "error": ledger_res["error"],
        }
    gateway_kids = [r.key_id for r in keyring.list_agent_keys(GATEWAY_SIGNER_ID)]
    verified_count = 0
    for entry in ledger.read_entries():
        matched = bool(entry.signature and entry.signature_alg) and any(
            (res := keyring.verify_signature(kid, entry.entry_hash, entry.signature, allow_historical=True))["valid"]
            and res["algorithm"] == entry.signature_alg
            for kid in gateway_kids
        )
        if not matched:
            return {
                "valid": False, "ledger_valid": True, "signatures_valid": False,
                "total_entries": ledger_res["total_entries"], "verified_signatures": verified_count,
                "head_hash": ledger_res["head_hash"], "broken_at_seq": entry.seq,
                "error": f"Missing or invalid gateway signature at seq={entry.seq}.",
            }
        verified_count += 1
    return {
        "valid": True, "ledger_valid": True, "signatures_valid": True,
        "total_entries": ledger_res["total_entries"], "verified_signatures": verified_count,
        "head_hash": ledger_res["head_hash"], "broken_at_seq": None, "error": None,
    }


def verify_cybernetic_workspace(workspace_dir: str | Path) -> Dict[str, Any]:
    """
    Verifica in SOLA LETTURA lo stato persistito di HEXAD 2.0 in <workspace>/.hexad/cybernetic/.
    Non crea, non modifica e non ruota nulla: se la cartella non esiste ritorna present=False.
    Controlli: keyring leggibile e coerente, registro identità (HMAC), anticorpi (HMAC),
    ledger (catena + ancora firmata + firme del gateway), coerenza registro/ledger.
    """
    cyber_dir = Path(workspace_dir).resolve() / ".hexad" / "cybernetic"
    report: Dict[str, Any] = {"present": cyber_dir.is_dir(), "workspace": str(Path(workspace_dir).resolve()),
                              "valid": None, "checks": {}, "errors": []}
    if not report["present"]:
        report["reason"] = "Nessuno stato HEXAD 2.0 cybernetic in questo workspace (nulla da verificare)."
        return report

    checks = report["checks"]
    keyring_path = cyber_dir / "keyring.json"
    if not keyring_path.exists():
        report["valid"] = False
        report["errors"].append("keyring.json mancante: impossibile autenticare registro, anticorpi e ledger.")
        return report
    try:
        keyring = CryptoAgileKeyring(storage_path=keyring_path)
        keyring.storage_path = None  # sola lettura: nessuna scrittura (es. marcatura EXPIRED) su disco
        checks["keyring"] = True
    except Exception as exc:  # noqa: BLE001 - riportato come esito del controllo
        report["valid"] = False
        report["errors"].append(f"keyring: {exc}")
        checks["keyring"] = False
        return report

    registry = None
    try:
        registry_path = cyber_dir / "agent_identities.json"
        registry = AgentIdentityRegistry(integrity_key=keyring.integrity_key("identity-registry"))
        if registry_path.exists():
            registry.storage_path = registry_path
            registry.load()
            registry.storage_path = None
        checks["identity_registry"] = True
    except Exception as exc:  # noqa: BLE001
        checks["identity_registry"] = False
        report["errors"].append(f"identity_registry: {exc}")

    try:
        _load_antibody_store(cyber_dir / "antibodies.json", keyring.integrity_key("antibodies"))
        checks["antibodies"] = True
    except Exception as exc:  # noqa: BLE001
        checks["antibodies"] = False
        report["errors"].append(f"antibodies: {exc}")

    ledger = ImmutableAuditLedger(cyber_dir / "cybernetic_ledger.jsonl",
                                  integrity_key=keyring.integrity_key("ledger-anchor"))
    ledger_report = _verify_ledger_and_signatures(ledger, keyring)
    report["ledger"] = ledger_report
    checks["ledger_chain_and_anchor"] = ledger_report["ledger_valid"]
    checks["gateway_signatures"] = ledger_report["signatures_valid"]
    if ledger_report["error"]:
        report["errors"].append(f"ledger: {ledger_report['error']}")

    if registry is not None and checks["identity_registry"] and ledger_report["ledger_valid"]:
        matches = _registry_matches_ledger(registry, ledger.read_entries())
        checks["registry_matches_ledger"] = matches
        if not matches:
            report["errors"].append("Il registro identità non coincide con il ledger firmato (rollback o modifica esterna).")
    else:
        checks["registry_matches_ledger"] = False

    report["valid"] = all(checks.values())
    return report
