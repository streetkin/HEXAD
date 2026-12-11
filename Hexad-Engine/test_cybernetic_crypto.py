"""Unit and regression tests for HEXAD 2.0 Crypto-Agile Keyring & Providers."""

from __future__ import annotations

import hashlib
import hmac
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import (  # noqa: E402
    PROVIDERS,
    CryptoAgileKeyring,
    CryptoProvider,
    KeyRevokedOrMissingError,
    UnsupportedAlgorithmError,
    get_provider,
    register_provider,
)


def test_issue_sign_verify_live_and_reject_tampered_signature() -> None:
    keyring = CryptoAgileKeyring()
    rec = keyring.issue_key("code_agent", algorithm="HMAC-SHA256")
    assert rec.key_id == "code_agent-k001"
    assert rec.algorithm == "HMAC-SHA256"
    assert rec.status == "ACTIVE"

    payload = b"entry_hash_0001"
    signed = keyring.sign_for_agent("code_agent", payload)
    assert signed["key_id"] == "code_agent-k001"
    assert signed["algorithm"] == "HMAC-SHA256"

    ok = keyring.verify_signature(signed["key_id"], payload, signed["signature"])
    assert ok["valid"] is True
    assert ok["key_status"] == "ACTIVE"
    assert ok["agent_id"] == "code_agent"

    # Flip 1 character in hex signature -> must fail
    sig = signed["signature"]
    flipped_char = "0" if sig[0] != "0" else "1"
    tampered_sig = flipped_char + sig[1:]
    bad = keyring.verify_signature(signed["key_id"], payload, tampered_sig)
    assert bad["valid"] is False
    assert bad["key_status"] == "ACTIVE"

    # Unknown key and unsupported algorithm
    unknown = keyring.verify_signature("missing-k001", payload, sig)
    assert unknown["valid"] is False
    assert unknown["key_status"] is None

    with pytest.raises(UnsupportedAlgorithmError):
        keyring.issue_key("code_agent", algorithm="RSA-1024-INSECURE")


def test_hot_algorithm_rotation_live_vs_historical_audit() -> None:
    keyring = CryptoAgileKeyring()
    k1 = keyring.issue_key("data_agent", algorithm="HMAC-SHA256")
    assert k1.key_id == "data_agent-k001"

    sig_k1 = keyring.sign_for_agent("data_agent", "ledger-entry-1")

    # Hot rotation changing algorithm on the fly from HMAC-SHA256 to HMAC-SHA3-256
    k2 = keyring.rotate_key("data_agent", new_algorithm="HMAC-SHA3-256")
    assert k2.key_id == "data_agent-k002"
    assert k2.algorithm == "HMAC-SHA3-256"
    assert k2.status == "ACTIVE"

    sig_k2 = keyring.sign_for_agent("data_agent", "ledger-entry-2")
    assert sig_k2["key_id"] == "data_agent-k002"
    assert sig_k2["algorithm"] == "HMAC-SHA3-256"

    # Live verification: k2 valid, k1 rejected
    live_k2 = keyring.verify_signature(k2.key_id, "ledger-entry-2", sig_k2["signature"], allow_historical=False)
    assert live_k2["valid"] is True
    assert live_k2["key_status"] == "ACTIVE"

    live_k1 = keyring.verify_signature(k1.key_id, "ledger-entry-1", sig_k1["signature"], allow_historical=False)
    assert live_k1["valid"] is False
    assert live_k1["key_status"] == "ROTATED"

    # Historical audit verification: k1 valid when allow_historical=True, tampered k1 still rejected
    hist_k1 = keyring.verify_signature(k1.key_id, "ledger-entry-1", sig_k1["signature"], allow_historical=True)
    assert hist_k1["valid"] is True
    assert hist_k1["key_status"] == "ROTATED"
    assert hist_k1["algorithm"] == "HMAC-SHA256"

    hist_tampered = keyring.verify_signature(k1.key_id, "ledger-entry-1-MOD", sig_k1["signature"], allow_historical=True)
    assert hist_tampered["valid"] is False
    assert hist_tampered["key_status"] == "ROTATED"


def test_surgical_multi_agent_revocation() -> None:
    keyring = CryptoAgileKeyring()
    ka = keyring.issue_key("agent_a", algorithm="HMAC-SHA512")
    kb = keyring.issue_key("agent_b", algorithm="HMAC-SHA256")

    sig_b = keyring.sign_for_agent("agent_b", "action-b")
    revoked = keyring.revoke_agent_keys("agent_b", reason="compromised key")
    assert len(revoked) == 1
    assert revoked[0].status == "REVOKED"

    with pytest.raises(KeyRevokedOrMissingError):
        keyring.sign_for_agent("agent_b", "new-action-b")

    live_b = keyring.verify_signature(kb.key_id, "action-b", sig_b["signature"], allow_historical=False)
    assert live_b["valid"] is False
    assert live_b["key_status"] == "REVOKED"

    # agent_a remains completely operational
    sig_a = keyring.sign_for_agent("agent_a", "action-a")
    live_a = keyring.verify_signature(ka.key_id, "action-a", sig_a["signature"], allow_historical=False)
    assert live_a["valid"] is True
    assert live_a["algorithm"] == "HMAC-SHA512"


def test_deterministic_ttl_expiration_without_sleep() -> None:
    keyring = CryptoAgileKeyring()
    t0 = datetime(2026, 12, 11, 20, 0, 0, tzinfo=timezone.utc)
    rec = keyring.issue_key("robot_actuator", algorithm="HMAC-SHA256", ttl_seconds=60, now=t0)

    t_valid = t0 + timedelta(seconds=30)
    signed = keyring.sign_for_agent("robot_actuator", "move-arm", now=t_valid)
    assert keyring.verify_signature(rec.key_id, "move-arm", signed["signature"], now=t_valid)["valid"] is True

    t_expired = t0 + timedelta(seconds=61)
    assert keyring.get_active_key("robot_actuator", now=t_expired) is None

    with pytest.raises(KeyRevokedOrMissingError):
        keyring.sign_for_agent("robot_actuator", "move-arm-late", now=t_expired)

    expired_check = keyring.verify_signature(
        rec.key_id, "move-arm", signed["signature"], allow_historical=False, now=t_expired
    )
    assert expired_check["valid"] is False
    assert expired_check["key_status"] == "EXPIRED"


def test_zero_secret_leak_and_custom_pqc_provider_registration() -> None:
    keyring = CryptoAgileKeyring()
    rec = keyring.issue_key("code_agent", algorithm="HMAC-SHA256")
    secret_bytes = keyring._secrets[rec.key_id]
    public = rec.to_public_dict()

    assert set(public.keys()) == {
        "key_id",
        "agent_id",
        "algorithm",
        "status",
        "created_at",
        "expires_at",
        "revoked_at",
        "revocation_reason",
    }
    serialized_pub = repr(public)
    assert secret_bytes.hex() not in serialized_pub

    class MockMlDsaProvider(CryptoProvider):
        @property
        def algorithm_name(self) -> str:
            return "MOCK-ML-DSA-65"

        def generate_key_material(self) -> bytes:
            return b"pqc-mock-secret-material-64bytes"

        def sign(self, payload: bytes, key_material: bytes) -> str:
            return hmac.new(key_material, payload, hashlib.sha3_512).hexdigest()

        def verify(self, payload: bytes, signature: str, key_material: bytes) -> bool:
            return hmac.compare_digest(self.sign(payload, key_material), signature)

    custom_alg = "MOCK-ML-DSA-65"
    try:
        register_provider(MockMlDsaProvider())
        assert get_provider(custom_alg).algorithm_name == custom_alg

        pqc_rec = keyring.issue_key("pqc_agent", algorithm=custom_alg)
        sig = keyring.sign_for_agent("pqc_agent", b"pqc-payload")
        res = keyring.verify_signature(pqc_rec.key_id, b"pqc-payload", sig["signature"])
        assert res["valid"] is True
        assert res["algorithm"] == custom_alg
    finally:
        PROVIDERS.pop(custom_alg, None)
