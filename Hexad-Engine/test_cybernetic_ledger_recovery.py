"""
P1 audit — recupero autenticato del ledger dopo un crash tra la scrittura della riga e quella
dell'ancora firmata (write-ahead intent `pending` coperto dall'HMAC dell'ancora).

Verifica che il recupero:
- avvenga solo con un pending autentico coerente con lo stato su disco;
- non indebolisca la rilevazione di troncamenti, append non autenticati e ancore forgiate.
"""

from __future__ import annotations

import json
import os
import sys

import pytest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import ImmutableAuditLedger, LedgerTamperingError  # noqa: E402

KEY = b"k" * 32


def _append(ledger: ImmutableAuditLedger, n: int = 1) -> None:
    for i in range(n):
        ledger.append_event(agent_id="agent", role="role", policy_version="v1", policy_hash="a" * 64,
                            key_id="key-1", action_scope="repo:write", action_detail=f"step {i}",
                            verdict="ALLOW", allowed=True, reason="ok")


def _crash_before_final_anchor(ledger: ImmutableAuditLedger) -> None:
    """Simula un crash: la seconda scrittura dell'ancora (quella finale) non avviene mai."""
    original = ledger._write_anchor
    calls = {"n": 0}

    def flaky(seq, head_hash, pending=None):
        calls["n"] += 1
        if pending is None:
            raise KeyboardInterrupt("crash simulato prima dell'ancora finale")
        return original(seq, head_hash, pending)

    ledger._write_anchor = flaky
    with pytest.raises(KeyboardInterrupt):
        _append(ledger)
    ledger._write_anchor = original


def _anchor(ledger):
    return json.loads(ledger.anchor_path.read_text(encoding="utf-8"))


def test_crash_between_line_and_anchor_is_recovered_by_roll_forward(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 3)
    _crash_before_final_anchor(ledger)

    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    res = fresh.verify_integrity()
    assert res["valid"] is True and res["total_entries"] == 4
    assert res.get("pending_finalization") is True
    assert _anchor(fresh)["seq"] == 3  # la verifica resta in sola lettura

    rec = fresh.recover_interrupted_append()
    assert rec["recovered"] is True and "ROLL_FORWARD_ANCHOR" in rec["action"]
    assert _anchor(fresh)["seq"] == 4 and "pending" not in _anchor(fresh)
    res = fresh.verify_integrity()
    assert res["valid"] is True and not res.get("pending_finalization")
    _append(fresh)
    assert fresh.verify_integrity()["total_entries"] == 5


def test_append_after_crash_recovers_automatically(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 2)
    _crash_before_final_anchor(ledger)
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(fresh)
    res = fresh.verify_integrity()
    assert res["valid"] is True and res["total_entries"] == 4


def test_partial_line_after_authenticated_intent_is_truncated(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 3)
    committed = path.read_bytes()
    # Crash a metà riga: pending firmato per seq=4, poi solo metà della riga su disco
    ledger._write_anchor(3, ledger.verify_integrity()["head_hash"], pending={"seq": 4, "entry_hash": "f" * 64})
    with path.open("ab") as fh:
        fh.write(b'{"seq":4,"timestamp":"2026-')

    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    res = fresh.verify_integrity()
    assert res["valid"] is False and res.get("recoverable") is True
    rec = fresh.recover_interrupted_append()
    assert "TRUNCATED_PARTIAL_TAIL" in rec["action"]
    assert path.read_bytes() == committed
    res = fresh.verify_integrity()
    assert res["valid"] is True and res["total_entries"] == 3
    _append(fresh)
    assert fresh.verify_integrity()["valid"] is True


def test_partial_line_without_pending_stays_tampering(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 2)
    before = path.read_bytes()
    with path.open("ab") as fh:
        fh.write(b'{"seq":3,"garbage')
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    assert fresh.recover_interrupted_append()["recovered"] is False
    assert path.read_bytes().startswith(before) and path.read_bytes() != before
    res = fresh.verify_integrity()
    assert res["valid"] is False and not res.get("recoverable")
    with pytest.raises(LedgerTamperingError):
        _append(fresh)


def test_forged_pending_without_key_is_rejected(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 2)
    # Un attaccante senza chiave aggiunge un pending all'ancora per far accettare una riga non firmata
    anchor = _anchor(ledger)
    anchor["pending"] = {"seq": 3, "entry_hash": "e" * 64}
    ledger.anchor_path.write_text(json.dumps(anchor), encoding="utf-8")
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    res = fresh.verify_integrity()
    assert res["valid"] is False and "hmac" in res["error"].lower()
    assert fresh.recover_interrupted_append()["recovered"] is False


def test_unauthenticated_extra_entry_still_detected(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 2)
    anchor_before = ledger.anchor_path.read_text(encoding="utf-8")
    _append(ledger)  # riga 3 valida per la catena...
    ledger.anchor_path.write_text(anchor_before, encoding="utf-8")  # ...ma ancora riportata a 2 senza pending
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    assert fresh.recover_interrupted_append()["recovered"] is False
    res = fresh.verify_integrity()
    assert res["valid"] is False and "unauthenticated append" in res["error"]


def test_roll_forward_requires_pending_to_match_tail(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 2)
    head2 = ledger.verify_integrity()["head_hash"]
    _append(ledger)
    # Pending autentico ma per un hash diverso dalla riga presente su disco (riga sostituita)
    ledger._write_anchor(2, head2, pending={"seq": 3, "entry_hash": "d" * 64})
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    assert fresh.recover_interrupted_append()["recovered"] is False
    assert fresh.verify_integrity()["valid"] is False


def test_truncation_still_detected_with_pending_intent(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 4)
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines[:2]), encoding="utf-8")
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    assert fresh.recover_interrupted_append()["recovered"] is False
    res = fresh.verify_integrity()
    assert res["valid"] is False and "truncation" in res["error"].lower()


def test_crash_before_line_clears_stale_intent(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ImmutableAuditLedger(path, integrity_key=KEY)
    _append(ledger, 2)
    head = ledger.verify_integrity()["head_hash"]
    ledger._write_anchor(2, head, pending={"seq": 3, "entry_hash": "c" * 64})
    fresh = ImmutableAuditLedger(path, integrity_key=KEY)
    assert fresh.verify_integrity()["valid"] is True
    rec = fresh.recover_interrupted_append()
    assert rec["action"] == "CLEARED_STALE_INTENT"
    assert "pending" not in _anchor(fresh)


def test_gateway_restarts_after_crash(tmp_path):
    from cybernetic.gateway import CyberneticGateway

    gw = CyberneticGateway(str(tmp_path))
    gw.ledger.append_event(agent_id="a", role="r", policy_version="v", policy_hash="0" * 64, key_id="k",
                           action_scope="repo:read", verdict="ALLOW", allowed=True)
    _crash_before_final_anchor(gw.ledger)
    gw2 = CyberneticGateway(str(tmp_path))
    assert gw2.ledger_recovery["recovered"] is True
    assert gw2.ledger.verify_integrity()["valid"] is True
