"""Append-only hash-chained audit ledger for HEXAD 2.0 accountability.

- Catena SHA-256: ogni voce include l'hash della precedente (modifica/riordino/cancellazione
  in mezzo -> rilevati).
- Ancora firmata (`<stem>_anchor.json`, HMAC-SHA256 con `integrity_key`): registra `seq` e
  `head_hash` dell'ultima voce. Troncamento in coda o svuotamento del file -> `valid=False`.
- Append O(1): la catena viene verificata per intero all'apertura (o se il file cambia
  dall'esterno, rilevato da dimensione/mtime); poi `last_seq`/`last_hash` restano in memoria
  sotto lock. `verify_integrity()` resta la verifica integrale.

Recupero dopo crash (write-ahead intent firmato): prima di scrivere la riga N l'ancora viene
riscritta con `pending = {seq: N, entry_hash}` coperto dallo stesso HMAC; poi la riga viene
scritta con fsync e infine l'ancora avanza a N. Se il processo si interrompe:
- dopo la riga ma prima dell'ancora finale -> ledger N, ancora N-1 con pending autentico che
  coincide con la coda: `verify_integrity()` lo segnala valido (`pending_finalization`) e
  `recover_interrupted_append()` fa avanzare l'ancora;
- a metà riga -> coda parziale senza newline: `recover_interrupted_append()` la tronca SOLO se
  il prefisso integro coincide con l'ancora e c'è un pending firmato per la riga successiva.
Senza un pending autentico qualsiasi divergenza resta manomissione (fail-closed).

Limiti dichiarati: il lock è per processo (un solo writer per ledger); senza `integrity_key`
l'ancora non esiste e il troncamento in coda non è rilevabile; il ripristino coordinato di
una copia precedente di ledger + ancora richiede un'ancora esterna (es. notarizzazione).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .crypto import atomic_write_json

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
    nonce: Optional[str] = None,
) -> str:
    """Compute canonical SHA-256 hash over all immutable ledger entry fields (nonce incluso se presente)."""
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
    if nonce is not None:
        canonical_payload["nonce"] = nonce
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
    nonce: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = {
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
        if self.nonce is not None:
            data["nonce"] = self.nonce
        return data


def _invalid(total: int, head: str, at: Optional[int], error: str) -> Dict[str, Any]:
    return {"valid": False, "total_entries": total, "head_hash": head, "broken_at_seq": at, "error": error}


class ImmutableAuditLedger:
    """Append-only JSONL audit ledger with SHA-256 hash chaining and an HMAC-signed tail anchor."""

    def __init__(self, ledger_path: str | Path, integrity_key: bytes | None = None) -> None:
        self.ledger_path = Path(ledger_path)
        if integrity_key is not None and (not isinstance(integrity_key, bytes) or len(integrity_key) < 32):
            raise ValueError("integrity_key must be at least 32 bytes.")
        self._integrity_key = integrity_key
        self.anchor_path = self.ledger_path.with_name(f"{self.ledger_path.stem}_anchor.json")
        self._lock = threading.RLock()
        self._cache: Optional[Tuple[int, str, Tuple[int, int]]] = None  # (last_seq, last_hash, file_stat)

    # ------------------------------------------------------------------ ancora
    def _anchor_mac(self, seq: int, head_hash: str, pending: Optional[Dict[str, Any]] = None) -> str:
        body_obj: Dict[str, Any] = {"ledger": self.ledger_path.name, "seq": seq, "head_hash": head_hash}
        if pending is not None:
            body_obj["pending"] = {"seq": int(pending["seq"]), "entry_hash": str(pending["entry_hash"])}
        body = json.dumps(body_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hmac.new(self._integrity_key, body, hashlib.sha256).hexdigest()

    def _write_anchor(self, seq: int, head_hash: str, pending: Optional[Dict[str, Any]] = None) -> None:
        if self._integrity_key is None:
            return
        payload: Dict[str, Any] = {"seq": seq, "head_hash": head_hash, "mac": self._anchor_mac(seq, head_hash, pending)}
        if pending is not None:
            payload["pending"] = {"seq": int(pending["seq"]), "entry_hash": str(pending["entry_hash"])}
        atomic_write_json(self.anchor_path, payload)

    def _read_anchor(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """Ancora autenticata (seq, head_hash, pending|None) oppure errore. (None, None) se assente."""
        if not self.anchor_path.exists():
            return None, None
        try:
            anchor = json.loads(self.anchor_path.read_text(encoding="utf-8"))
            a_seq, a_head, a_mac = int(anchor["seq"]), str(anchor["head_hash"]), str(anchor["mac"])
            raw_pending = anchor.get("pending")
            pending = None
            if raw_pending is not None:
                pending = {"seq": int(raw_pending["seq"]), "entry_hash": str(raw_pending["entry_hash"])}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            return None, f"Signed anchor unreadable: {exc}"
        if not hmac.compare_digest(a_mac, self._anchor_mac(a_seq, a_head, pending)):
            return None, "Signed anchor HMAC mismatch: anchor was forged or modified."
        return {"seq": a_seq, "head_hash": a_head, "pending": pending}, None

    def _check_anchor(self, total: int, head_hash: str, prev_head_hash: str) -> Tuple[Optional[str], Optional[str]]:
        """
        (errore, nota) confrontando l'ancora firmata con la coda reale del ledger.
        nota = "PENDING_FINALIZATION" se la coda è esattamente la riga annunciata dal pending firmato.
        """
        if self._integrity_key is None:
            return None, None
        anchor, err = self._read_anchor()
        if err:
            return err, None
        if anchor is None:
            if total == 0:
                return None, None
            return "Signed anchor missing: ledger tail cannot be authenticated.", None
        a_seq, a_head, pending = anchor["seq"], anchor["head_hash"], anchor["pending"]
        if total < a_seq:
            return f"Ledger truncation detected: anchor seq={a_seq}, ledger has {total} entries.", None
        if total == a_seq + 1 and pending is not None and pending["seq"] == total \
                and hmac.compare_digest(pending["entry_hash"], head_hash) \
                and hmac.compare_digest(a_head, prev_head_hash):
            return None, "PENDING_FINALIZATION"
        if total > a_seq:
            return f"Ledger has {total - a_seq} entries beyond the signed anchor (seq={a_seq}): unauthenticated append.", None
        if not hmac.compare_digest(a_head, head_hash):
            return "Ledger head hash does not match the signed anchor.", None
        return None, None

    # ------------------------------------------------------------------ verifica integrale
    def _file_stat(self) -> Tuple[int, int]:
        try:
            st = self.ledger_path.stat()
            return (st.st_size, st.st_mtime_ns)
        except FileNotFoundError:
            return (0, 0)

    def _verify_chain(self) -> Dict[str, Any]:
        if not self.ledger_path.exists():
            return self._verify_chain_text("")
        return self._verify_chain_text(self.ledger_path.read_text(encoding="utf-8"))

    def _verify_chain_text(self, content: str) -> Dict[str, Any]:
        if content == "":
            return {"valid": True, "total_entries": 0, "head_hash": GENESIS_HASH, "prev_head_hash": GENESIS_HASH,
                    "broken_at_seq": None, "error": None}
        if not content.endswith("\n"):
            lines_count = len(content.splitlines())
            return _invalid(lines_count, GENESIS_HASH, lines_count, "Last ledger line is incomplete (partial write).")

        lines = content.splitlines()
        total_lines = len(lines)
        expected_prev = GENESIS_HASH
        prev_head = GENESIS_HASH
        for idx, line in enumerate(lines, start=1):
            if not line.strip():
                return _invalid(total_lines, expected_prev, idx, "Empty or blank line in JSONL ledger.")
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                return _invalid(total_lines, expected_prev, idx, f"Malformed JSON at line {idx}: {exc.msg}")
            if not isinstance(raw, dict):
                return _invalid(total_lines, expected_prev, idx, f"Expected JSON object at line {idx}.")
            missing = [f for f in _REQUIRED_ENTRY_FIELDS if f not in raw]
            if missing:
                return _invalid(total_lines, expected_prev, idx,
                                f"Missing required fields at line {idx}: {', '.join(missing)}")
            seq = raw["seq"]
            if type(seq) is not int or seq != idx:
                return _invalid(total_lines, expected_prev, idx, f"Sequence mismatch: expected seq={idx}, found seq={seq!r}")
            if type(raw["allowed"]) is not bool:
                return _invalid(total_lines, expected_prev, idx, f"Invalid type for 'allowed' at seq={idx}.")
            if raw["prev_hash"] != expected_prev:
                return _invalid(total_lines, expected_prev, idx, f"Chain break at seq={idx}: prev_hash mismatch.")
            expected_entry_hash = compute_entry_hash(
                seq=seq, timestamp=raw["timestamp"], agent_id=raw["agent_id"], role=raw["role"],
                policy_version=raw["policy_version"], policy_hash=raw["policy_hash"], key_id=raw["key_id"],
                action_scope=raw["action_scope"], action_detail=raw["action_detail"], verdict=raw["verdict"],
                allowed=raw["allowed"], human_approver=raw["human_approver"], reason=raw["reason"],
                prev_hash=raw["prev_hash"], nonce=raw.get("nonce"),
            )
            if raw["entry_hash"] != expected_entry_hash:
                return _invalid(total_lines, expected_prev, idx, f"Entry hash mismatch at seq={idx}.")
            prev_head = expected_prev
            expected_prev = raw["entry_hash"]
        return {"valid": True, "total_entries": total_lines, "head_hash": expected_prev, "prev_head_hash": prev_head,
                "broken_at_seq": None, "error": None}

    def verify_integrity(self) -> Dict[str, Any]:
        """Verifica integrale: catena hash + ancora firmata (troncamento/svuotamento -> valid=False)."""
        with self._lock:
            stat_before = self._file_stat()
            result = self._verify_chain()
            if result["valid"]:
                anchor_error, note = self._check_anchor(result["total_entries"], result["head_hash"],
                                                        result["prev_head_hash"])
                if anchor_error:
                    result = _invalid(result["total_entries"], result["head_hash"],
                                      result["total_entries"] + 1 if "truncation" in anchor_error else result["total_entries"],
                                      anchor_error)
                elif note:
                    result["pending_finalization"] = True
            elif "partial write" in (result.get("error") or "") and self._partial_tail_plan() is not None:
                result["recoverable"] = True
                result["error"] += (" Interrupted append announced by an authenticated pending intent: "
                                    "call recover_interrupted_append().")
            if result["valid"] and stat_before == self._file_stat():
                self._cache = (result["total_entries"], result["head_hash"], stat_before)
            else:
                self._cache = None
            result.pop("prev_head_hash", None)  # dettaglio interno: forma pubblica del risultato invariata
            return result

    def assert_integrity(self) -> Dict[str, Any]:
        result = self.verify_integrity()
        if not result["valid"]:
            raise LedgerTamperingError(f"Ledger tampering detected at seq {result['broken_at_seq']}: {result['error']}")
        return result

    # ------------------------------------------------------------------ append O(1)
    def _tail_state(self) -> Tuple[int, str]:
        """Stato di coda: dalla cache se il file non è cambiato dall'esterno, altrimenti recupero + verifica integrale."""
        if self._cache is not None and self._cache[2] == self._file_stat():
            return self._cache[0], self._cache[1]
        self.recover_interrupted_append()
        state = self.assert_integrity()
        return state["total_entries"], state["head_hash"]

    # ------------------------------------------------------------------ recupero autenticato dopo crash
    def _partial_tail_plan(self) -> Optional[int]:
        """Byte da conservare se la coda parziale è un append interrotto annunciato da un pending firmato."""
        if self._integrity_key is None or not self.ledger_path.exists():
            return None
        raw = self.ledger_path.read_bytes()
        if raw == b"" or raw.endswith(b"\n"):
            return None
        keep = raw.rfind(b"\n") + 1
        try:
            committed = raw[:keep].decode("utf-8")
        except UnicodeDecodeError:
            return None
        chain = self._verify_chain_text(committed)
        if not chain["valid"]:
            return None
        anchor, err = self._read_anchor()
        if err or anchor is None or anchor["pending"] is None:
            return None
        total = chain["total_entries"]
        if anchor["seq"] != total or anchor["pending"]["seq"] != total + 1:
            return None
        if not hmac.compare_digest(anchor["head_hash"], chain["head_hash"]):
            return None
        return keep

    def recover_interrupted_append(self) -> Dict[str, Any]:
        """
        Completa o annulla in modo autenticato un append interrotto da un crash.
        Agisce SOLO se l'ancora firmata contiene un pending coerente con lo stato su disco:
        - coda parziale (riga senza newline) -> troncata al prefisso integro firmato;
        - riga N completa ma ancora ferma a N-1 -> ancora avanzata a N;
        - pending senza riga -> intento rimosso.
        Ogni altra divergenza resta manomissione e non viene toccata.
        """
        with self._lock:
            if self._integrity_key is None:
                return {"recovered": False, "action": "NO_INTEGRITY_KEY"}
            actions: List[str] = []
            keep = self._partial_tail_plan()
            if keep is not None:
                with self.ledger_path.open("r+b") as fh:
                    fh.truncate(keep)
                    fh.flush()
                    os.fsync(fh.fileno())
                actions.append("TRUNCATED_PARTIAL_TAIL")
            anchor, err = self._read_anchor()
            if err is None and anchor is not None and anchor["pending"] is not None:
                chain = self._verify_chain()
                if chain["valid"]:
                    _, note = self._check_anchor(chain["total_entries"], chain["head_hash"], chain["prev_head_hash"])
                    if note == "PENDING_FINALIZATION":
                        self._write_anchor(chain["total_entries"], chain["head_hash"])
                        actions.append("ROLL_FORWARD_ANCHOR")
                    elif chain["total_entries"] == anchor["seq"] and hmac.compare_digest(
                            anchor["head_hash"], chain["head_hash"]):
                        self._write_anchor(anchor["seq"], anchor["head_hash"])
                        actions.append("CLEARED_STALE_INTENT")
            if actions:
                self._cache = None
            return {"recovered": bool(actions), "action": "+".join(actions) or "NONE"}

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
        nonce: Optional[str] = None,
    ) -> LedgerEntry:
        with self._lock:
            last_seq, prev_hash = self._tail_state()
            seq = last_seq + 1
            timestamp = datetime.now(timezone.utc).isoformat()
            entry_hash = compute_entry_hash(
                seq=seq, timestamp=timestamp, agent_id=agent_id, role=role, policy_version=policy_version,
                policy_hash=policy_hash, key_id=key_id, action_scope=action_scope, action_detail=action_detail,
                verdict=verdict, allowed=allowed, human_approver=human_approver, reason=reason,
                prev_hash=prev_hash, nonce=nonce,
            )
            if signer is not None and signature is None:
                sig_data = signer(entry_hash)
                signature = sig_data["signature"]
                signature_alg = sig_data["algorithm"]
            entry = LedgerEntry(
                seq=seq, timestamp=timestamp, agent_id=agent_id, role=role, policy_version=policy_version,
                policy_hash=policy_hash, key_id=key_id, action_scope=action_scope, action_detail=action_detail,
                verdict=verdict, allowed=allowed, human_approver=human_approver, reason=reason,
                prev_hash=prev_hash, entry_hash=entry_hash, signature=signature, signature_alg=signature_alg,
                nonce=nonce,
            )
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
            serialized = json.dumps(entry.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            # Write-ahead intent firmato: rende autenticabile il recupero se il processo cade qui sotto
            self._write_anchor(last_seq, prev_hash, pending={"seq": seq, "entry_hash": entry_hash})
            with self.ledger_path.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(serialized + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            self._write_anchor(seq, entry_hash)
            self._cache = (seq, entry_hash, self._file_stat())
            return entry

    # ------------------------------------------------------------------ lettura
    def read_entries(self) -> List[LedgerEntry]:
        with self._lock:
            self.assert_integrity()
            if not self.ledger_path.exists():
                return []
            content = self.ledger_path.read_text(encoding="utf-8")
        entries: List[LedgerEntry] = []
        for line in content.splitlines():
            raw = json.loads(line)
            entries.append(
                LedgerEntry(
                    seq=raw["seq"], timestamp=raw["timestamp"], agent_id=raw["agent_id"], role=raw["role"],
                    policy_version=raw["policy_version"], policy_hash=raw["policy_hash"], key_id=raw["key_id"],
                    action_scope=raw["action_scope"], action_detail=raw["action_detail"], verdict=raw["verdict"],
                    allowed=raw["allowed"], human_approver=raw["human_approver"], reason=raw["reason"],
                    prev_hash=raw["prev_hash"], entry_hash=raw["entry_hash"], signature=raw.get("signature"),
                    signature_alg=raw.get("signature_alg"), nonce=raw.get("nonce"),
                )
            )
        return entries

    def query_by_agent(self, agent_id: str) -> List[LedgerEntry]:
        return [entry for entry in self.read_entries() if entry.agent_id == agent_id]
