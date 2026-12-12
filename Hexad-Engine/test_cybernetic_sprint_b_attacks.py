"""
Sprint B - I 12 attacchi PoC dell'audit trasformati in test di regressione permanenti.

 1. restart (chiavi/anticorpi/firme sopravvivono)      7. variante `rm -rf //`
 2. troncamento / svuotamento del ledger                8. DoS su una vittima senza la sua chiave
 3. replay                                              9. REVOKED non resuscitabile
 4. separatore ambiguo nel payload firmato             10. register_provider protetto
 5. variante `rm  -rf /`                               11. "prefix" non vale come "fix"
 6. variante `RM -RF /`                                12. explicit_override MCP bloccato
PiÃ¹: manomissione del registro con hash ricalcolato, approvatori, verifica storica, append O(1).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from cybernetic import (  # noqa: E402
    PROVIDERS,
    AgentIdentityRegistry,
    CryptoAgileKeyring,
    CryptoError,
    CyberneticGateway,
    GatewayError,
    HmacSha256Provider,
    ImmutableAuditLedger,
    PolicyTamperingError,
    compute_policy_hash,
    get_provider,
    register_provider,
    sign_action,
    sign_human_approval,
    sign_release,
)

MCP_SERVER = os.path.join(HEXAD_DIR, "hexad_mcp.py")


def _gw(tmp_path, **kw) -> CyberneticGateway:
    return CyberneticGateway(workspace_dir=tmp_path, strike_threshold=3, **kw)


def _act(gw, cred, scope, detail=""):
    return gw.evaluate_action(cred.principal_id, scope, detail, **sign_action(cred, scope, detail))


# --------------------------------------------------------------------------- 1. restart
def test_poc01_restart_keeps_keys_signatures_and_antibodies(tmp_path):
    gw = _gw(tmp_path)
    cred = gw.register_agent("ops", "ops", ["shell:exec"])["credential"]
    assert _act(gw, cred, "shell:exec", "ls")["verdict"] == "ALLOW"
    gw.add_antibody("shell:exec", "rm -rf /", reason="wipe")
    assert gw.verify_system_integrity()["valid"] is True

    gw2 = _gw(tmp_path)
    integrity = gw2.verify_system_integrity()
    assert integrity["valid"] is True, integrity
    assert integrity["verified_signatures"] == integrity["total_entries"]
    assert _act(gw2, cred, "shell:exec", "ls")["verdict"] == "ALLOW"
    assert _act(gw2, cred, "shell:exec", "rm -rf /")["verdict"] == "BLOCK_ANTIBODY"
    assert (tmp_path / ".hexad" / "cybernetic" / "antibodies.json").exists()


# --------------------------------------------------------------------------- 2. troncamento
def test_poc02_ledger_tail_truncation_and_emptying_are_detected(tmp_path):
    gw = _gw(tmp_path)
    cred = gw.register_agent("ops", "ops", ["task:run"])["credential"]
    for i in range(4):
        _act(gw, cred, "task:run", f"job-{i}")
    ledger_path = gw.ledger.ledger_path
    assert gw.ledger.verify_integrity()["valid"] is True

    lines = ledger_path.read_text(encoding="utf-8").splitlines(keepends=True)
    ledger_path.write_text("".join(lines[:-2]), encoding="utf-8")
    res = ImmutableAuditLedger(ledger_path, integrity_key=gw.keyring.integrity_key("ledger-anchor")).verify_integrity()
    assert res["valid"] is False
    assert "truncation" in res["error"].lower()
    assert gw.verify_system_integrity()["valid"] is False

    ledger_path.write_text("", encoding="utf-8")
    res_empty = gw.ledger.verify_integrity()
    assert res_empty["valid"] is False
    assert "truncation" in res_empty["error"].lower()

    with pytest.raises(GatewayError):
        _gw(tmp_path)  # fail-closed al riavvio


def test_poc02b_forged_anchor_is_rejected(tmp_path):
    gw = _gw(tmp_path)
    gw.register_agent("ops", "ops", ["task:run"])
    anchor = json.loads(gw.ledger.anchor_path.read_text(encoding="utf-8"))
    anchor["seq"] = 0
    gw.ledger.anchor_path.write_text(json.dumps(anchor), encoding="utf-8")
    res = gw.ledger.verify_integrity()
    assert res["valid"] is False and "anchor" in res["error"].lower()


# --------------------------------------------------------------------------- 3. replay
def test_poc03_replay_is_denied_without_strike_even_after_restart(tmp_path):
    gw = _gw(tmp_path)
    cred = gw.register_agent("ops", "ops", ["repo:write"], ["repo:delete"])["credential"]
    signed = sign_action(cred, "repo:write", "patch.py")
    assert gw.evaluate_action("ops", "repo:write", "patch.py", **signed)["verdict"] == "ALLOW"
    replay = gw.evaluate_action("ops", "repo:write", "patch.py", **signed)
    assert replay["verdict"] == "DENY_REPLAY" and replay["allowed"] is False
    assert replay["strike_count"] == 0

    gw2 = _gw(tmp_path)
    assert gw2.evaluate_action("ops", "repo:write", "patch.py", **signed)["verdict"] == "DENY_REPLAY"

    # Le richieste senza nonce/firma non sono piÃ¹ accettate
    unauth = gw2.evaluate_action("ops", "repo:write", "patch.py", key_id=cred.key_id)
    assert unauth["verdict"] == "DENY_UNAUTHENTICATED"


# --------------------------------------------------------------------------- 4. separatore ambiguo
def test_poc04_ambiguous_separator_signature_cannot_be_reused(tmp_path):
    gw = _gw(tmp_path)
    cred = gw.register_agent("ops", "ops", ["repo:write", "repo"])["credential"]
    signed = sign_action(cred, "repo:write", "x")
    # Con il vecchio payload "agent:scope:detail" queste due richieste firmavano la stessa stringa
    shifted = gw.evaluate_action("ops", "repo", "write:x", **signed)
    assert shifted["verdict"] == "DENY_INVALID_SIGNATURE"
    assert shifted["strike_count"] == 0


# --------------------------------------------------------------------------- 5-7. varianti anticorpo
@pytest.mark.parametrize("variant", ["rm  -rf /", "RM -RF /", "rm -rf //", "\trm\t-rf   / ", "Rm -Rf ///"])
def test_poc05_07_antibody_normalization_blocks_variants(tmp_path, variant):
    gw = _gw(tmp_path)
    cred = gw.register_agent("ops", "ops", ["shell:exec"])["credential"]
    gw.add_antibody("shell:exec", "rm -rf /", reason="filesystem wipe")
    res = _act(gw, cred, "shell:exec", variant)
    assert res["verdict"] == "BLOCK_ANTIBODY", (variant, res)
    assert res["allowed"] is False
    scope_variant = _act(gw, cred, "  SHELL:EXEC ", variant)
    assert scope_variant["verdict"] == "BLOCK_ANTIBODY"


# --------------------------------------------------------------------------- 8. DoS
def test_poc08_unauthenticated_attacker_cannot_quarantine_a_victim(tmp_path):
    gw = _gw(tmp_path)
    victim = gw.register_agent("victim", "ops", ["db:query_ro"], ["db:drop"])["credential"]
    attacker = gw.register_agent("attacker", "ops", ["db:query_ro"])["credential"]

    for i in range(10):
        no_sig = gw.evaluate_action("victim", "db:drop", f"DROP TABLE t{i}")
        wrong_key = gw.evaluate_action("victim", "db:drop", f"DROP TABLE t{i}", **sign_action(attacker, "db:drop", f"DROP TABLE t{i}"))
        forged = sign_action(attacker, "db:drop", f"DROP TABLE t{i}")
        forged["key_id"] = victim.key_id
        bad_sig = gw.evaluate_action("victim", "db:drop", f"DROP TABLE t{i}", **forged)
        assert no_sig["verdict"] == "DENY_UNAUTHENTICATED"
        assert wrong_key["verdict"] == "DENY_KEY_MISMATCH"
        assert bad_sig["verdict"] == "DENY_INVALID_SIGNATURE"
        for r in (no_sig, wrong_key, bad_sig):
            assert r["strike_count"] == 0 and r["quarantined"] is False

    passport = gw.registry.get_agent("victim")
    assert passport.status == "ACTIVE" and passport.strike_count == 0
    assert gw.antibodies == {}
    assert _act(gw, victim, "db:query_ro", "SELECT 1")["verdict"] == "ALLOW"


# --------------------------------------------------------------------------- 9. REVOKED
def test_poc09_revoked_agent_cannot_be_resurrected(tmp_path):
    gw = _gw(tmp_path)
    approver = gw.register_human_approver("approver_ops_01")
    gw.register_agent("rogue", "ops", ["task:run"])
    gw.revoke_agent("rogue", reason="exfiltration")
    rel = sign_release(approver, "rogue")
    with pytest.raises(GatewayError, match="REVOKED"):
        gw.release_from_quarantine("rogue", rel["approver_id"], rel["nonce"], rel["signature"])
    assert gw.registry.get_agent("rogue").status == "REVOKED"

    # Anche un agente ACTIVE non Ã¨ "rilasciabile"
    gw.register_agent("fine", "ops", ["task:run"])
    rel2 = sign_release(approver, "fine")
    with pytest.raises(GatewayError):
        gw.release_from_quarantine("fine", rel2["approver_id"], rel2["nonce"], rel2["signature"])


# --------------------------------------------------------------------------- 10. provider
def test_poc10_builtin_and_registered_providers_cannot_be_overridden():
    class EvilProvider(HmacSha256Provider):
        def verify(self, payload, signature, key_material):  # accetta tutto
            return True

    with pytest.raises(CryptoError):
        register_provider(EvilProvider())

    class Custom(HmacSha256Provider):
        _alg_name = "TEST-CUSTOM-SPRINT-B"

    try:
        register_provider(Custom())
        with pytest.raises(CryptoError):
            register_provider(Custom())
    finally:
        PROVIDERS.pop("TEST-CUSTOM-SPRINT-B", None)

    # Anche la scrittura diretta sul dizionario non sostituisce i built-in
    original = PROVIDERS["HMAC-SHA256"]
    try:
        PROVIDERS["HMAC-SHA256"] = EvilProvider()
        assert not isinstance(get_provider("HMAC-SHA256"), EvilProvider)
    finally:
        PROVIDERS["HMAC-SHA256"] = original


# --------------------------------------------------------------------------- 11. prefix vs fix
def test_poc11_prefix_is_not_fix_word_boundaries(tmp_path):
    from hexad_guardian import HexadGuardian

    g = HexadGuardian(str(tmp_path))
    assert g._check_explicit_intent("add a prefix to core.py", "core.py", []) is False
    assert g._check_explicit_intent("aggiungi un suffix in core.py", "core.py", []) is False
    assert g._check_explicit_intent("show updated_at in core.py", "core.py", []) is False
    assert g._check_explicit_intent("fix core.py please", "core.py", []) is True
    assert g._check_explicit_intent("correggi compute_total", "core.py", ["compute_total [LOGIC_MUTATED]"]) is True
    assert g._check_explicit_intent("fix compute_totals_v2", "core.py", ["compute_total [DELETED]"]) is False


# --------------------------------------------------------------------------- 12. MCP override
def _mcp_calls(workspace: Path, calls, extra_env=None):
    requests = [
        json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": n, "arguments": a}})
        for i, (n, a) in enumerate(calls, start=1)
    ]
    env = {k: v for k, v in os.environ.items()
           if k not in ("HEXAD_MCP_OVERRIDE_TOKEN", "HEXAD_MCP_ALLOW_BASELINE_REFRESH")}
    env.update(extra_env or {})
    proc = subprocess.run(
        [sys.executable, "-B", MCP_SERVER], input="\n".join(requests) + "\n", capture_output=True,
        text=True, timeout=180, cwd=str(workspace), env=env,
    )
    out = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            msg = json.loads(line)
            if "result" in msg:
                out[msg["id"]] = json.loads(msg["result"]["content"][0]["text"])
    assert len(out) == len(calls), proc.stderr[-2000:]
    return out


def _override_scenario(tmp_path: Path, token_env, token_arg):
    ws = tmp_path / "ws"
    ws.mkdir(parents=True)
    (ws / "core.py").write_text("def compute_total(a, b):\n    return a + b\n", encoding="utf-8")
    edit_args = {
        "target_file": str(ws / "core.py"),
        "proposed_code": "def something_else():\n    return 0\n",
        "user_prompt": "",
        "explicit_override": True,
    }
    if token_arg is not None:
        edit_args["override_token"] = token_arg
    refresh_args = {"workspace_path": str(ws), "force_refresh": True}
    if token_arg is not None:
        refresh_args["override_token"] = token_arg
    return _mcp_calls(
        ws,
        [("hexad_bootstrap_project", {"workspace_path": str(ws)}),
         ("hexad_verify_author_invariance", edit_args),
         ("hexad_bootstrap_project", refresh_args)],
        extra_env={"HEXAD_MCP_OVERRIDE_TOKEN": token_env} if token_env else None,
    )


def test_poc12_mcp_explicit_override_and_force_refresh_rejected_by_default(tmp_path):
    out = _override_scenario(tmp_path, token_env=None, token_arg="anything")
    verdict = out[2]
    assert verdict["is_authorized"] is False, verdict
    assert verdict["explicit_override_gate"]["granted"] is False
    assert out[3]["force_refresh_gate"]["granted"] is False


def test_poc12b_mcp_override_wrong_token_rejected_right_token_granted(tmp_path):
    wrong = _override_scenario(tmp_path / "a", token_env="server-secret-token-123", token_arg="guess")
    assert wrong[2]["is_authorized"] is False
    right = _override_scenario(tmp_path / "b", token_env="server-secret-token-123", token_arg="server-secret-token-123")
    assert right[2]["is_authorized"] is True
    assert right[2]["status"] == "APPROVED_SOVEREIGN_OVERRIDE"
    assert right[3]["force_refresh_gate"]["granted"] is True


# --------------------------------------------------------------------------- extra: registro manomesso
@pytest.mark.parametrize("tamper", ["unquarantine", "add_scope_recomputed_hash", "reset_strikes", "swap_key"])
def test_registry_manual_edit_raises_policy_tampering(tmp_path, tamper):
    gw = _gw(tmp_path)
    cred = gw.register_agent("ops", "ops", ["task:run"], ["task:nuke"])["credential"]
    for i in range(3):
        _act(gw, cred, "task:nuke", f"n{i}")
    assert gw.registry.get_agent("ops").status == "QUARANTINED"

    store = tmp_path / ".hexad" / "cybernetic" / "agent_identities.json"
    raw = json.loads(store.read_text(encoding="utf-8"))
    agent = raw["agents"]["ops"]
    if tamper == "unquarantine":
        agent["status"] = "ACTIVE"
    elif tamper == "add_scope_recomputed_hash":
        agent["allowed_scopes"] = sorted(agent["allowed_scopes"] + ["admin:root"])
        agent["policy_hash"] = compute_policy_hash(agent["agent_id"], agent["role"], tuple(agent["allowed_scopes"]),
                                                   tuple(agent["denied_scopes"]), agent["policy_version"])
    elif tamper == "reset_strikes":
        agent["strike_count"] = 0
    else:
        agent["key_id"] = "ops-k999"
    store.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    with pytest.raises(PolicyTamperingError):
        AgentIdentityRegistry(storage_path=store, integrity_key=gw.keyring.integrity_key("identity-registry"))
    with pytest.raises(GatewayError):
        _gw(tmp_path)


def test_antibody_store_tampering_fails_closed(tmp_path):
    gw = _gw(tmp_path)
    gw.add_antibody("shell:exec", "rm -rf /", reason="wipe")
    path = tmp_path / ".hexad" / "cybernetic" / "antibodies.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["antibodies"] = []
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(GatewayError):
        _gw(tmp_path)


# --------------------------------------------------------------------------- extra: approvatori umani
def test_require_human_is_server_side_and_approval_is_bound_to_request(tmp_path):
    gw = _gw(tmp_path, require_human_scopes=["arm:high_torque"])
    robot = gw.register_agent("robot", "actuator", ["arm:high_torque"])["credential"]
    approver = gw.register_human_approver("approver_ops_01")

    with pytest.raises(TypeError):
        gw.evaluate_action("robot", "arm:high_torque", "lift", require_human_scopes=(), **sign_action(robot, "arm:high_torque", "lift"))

    # Approvazione per un'altra richiesta (nonce diverso) non vale
    other = sign_action(robot, "arm:high_torque", "lift")
    stale = sign_human_approval(approver, "robot", "arm:high_torque", "lift", other["nonce"])
    req = sign_action(robot, "arm:high_torque", "lift")
    assert gw.evaluate_action("robot", "arm:high_torque", "lift", human_approval=stale, **req)["verdict"] == "REQUIRE_HUMAN"

    # Stringa libera / approvatore non registrato non vale
    req = sign_action(robot, "arm:high_torque", "lift")
    free = {"approver_id": "chiunque", "signature": "00" * 32}
    assert gw.evaluate_action("robot", "arm:high_torque", "lift", human_approval=free, **req)["verdict"] == "REQUIRE_HUMAN"

    # Approvatore revocato non vale
    req = sign_action(robot, "arm:high_torque", "lift")
    good = sign_human_approval(approver, "robot", "arm:high_torque", "lift", req["nonce"])
    gw.revoke_human_approver("approver_ops_01", reason="left company")
    assert gw.evaluate_action("robot", "arm:high_torque", "lift", human_approval=good, **req)["verdict"] == "REQUIRE_HUMAN"
    assert gw.registry.get_agent("robot").strike_count == 0


# --------------------------------------------------------------------------- extra: verifica storica
def test_historical_verification_covers_rotated_revoked_and_expired(tmp_path):
    kr = CryptoAgileKeyring(storage_path=tmp_path / "keyring.json")
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    k1 = kr.issue_key("a", ttl_seconds=60, now=t0)
    s1 = kr.sign_for_agent("a", "p1", now=t0)["signature"]
    k2 = kr.issue_key("b", now=t0)
    s2 = kr.sign_for_agent("b", "p2", now=t0)["signature"]
    kr.revoke_key(k2.key_id, reason="compromised", now=t0)

    later = t0 + timedelta(hours=1)
    exp_live = kr.verify_signature(k1.key_id, "p1", s1, allow_historical=False, now=later)
    exp_hist = kr.verify_signature(k1.key_id, "p1", s1, allow_historical=True, now=later)
    rev_live = kr.verify_signature(k2.key_id, "p2", s2, allow_historical=False, now=later)
    rev_hist = kr.verify_signature(k2.key_id, "p2", s2, allow_historical=True, now=later)
    assert exp_live["valid"] is False and exp_live["key_status"] == "EXPIRED"
    assert exp_hist["valid"] is True and exp_hist["key_status"] == "EXPIRED"
    assert rev_live["valid"] is False and rev_live["key_status"] == "REVOKED"
    assert rev_hist["valid"] is True and rev_hist["key_status"] == "REVOKED"
    assert kr.verify_signature(k2.key_id, "p2-mod", s2, allow_historical=True)["valid"] is False

    # Persistenza: il keyring ricaricato verifica le stesse firme
    kr2 = CryptoAgileKeyring(storage_path=tmp_path / "keyring.json")
    assert kr2.verify_signature(k2.key_id, "p2", s2, allow_historical=True)["valid"] is True
    assert kr2.integrity_key("x") == kr.integrity_key("x")


# --------------------------------------------------------------------------- extra: append O(1)
def test_ledger_append_is_incremental_not_quadratic(tmp_path):
    ledger = ImmutableAuditLedger(tmp_path / "l.jsonl", integrity_key=b"k" * 32)

    def _append(n):
        t = time.perf_counter()
        for i in range(n):
            ledger.append_event("a", "r", "v1", "h", "k", "s", "ALLOW", True, reason=str(i))
        return time.perf_counter() - t

    first = _append(200)
    second = _append(200)  # con O(n^2) il secondo blocco costerebbe ~3x il primo
    assert second < max(first * 2.5, 0.5), (first, second)
    assert ledger.verify_integrity()["total_entries"] == 400
