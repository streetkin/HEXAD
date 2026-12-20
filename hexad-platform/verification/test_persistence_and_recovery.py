#!/usr/bin/env python3
"""
HEXAD Platform — test di persistenza e robustezza dell'archivio del ponte locale.

Riscritto per l'audit P1: niente più dipendenza dai backup reali di recupero
(`recovery_backups_*`, esclusi da Git e contenenti dati personali) e nessuna scrittura nel
repository. Ogni test usa transcript e archivi SINTETICI in una cartella temporanea, una porta
libera e il token di sessione `X-Hexad-Token`.

- T1: archivio assente al primo avvio (`ABSENT_INITIALIZED`/`OK`, leggibile, raccolta inattiva).
- T2: JSON corrotto -> file preservato byte per byte, copia forense, scritture bloccate.
- T3: archivio di soli byte nulli -> nessun fallback silenzioso a `default_store`, file intatto.
- T4: `.tmp` troncato orfano + aggiornamento reale -> `.bak` validato prima della sostituzione.
- T5: nessuna riscrittura su disco quando i dati non cambiano (`writeCount` invariato).
- T6: seconda istanza sullo stesso archivio bloccata (lock OS, exit code 2).
- T7: eventi originali preservati senza duplicati; eventi ricostruiti dal transcript dichiarati
  (`recoveredFromTranscript`, `recoveredAtMs`, `receivedTimestampMs=None`).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

VERIFICATION_DIR = Path(__file__).resolve().parent
BRIDGE_DIR = VERIFICATION_DIR.parent / "bridge"
sys.path.insert(0, str(VERIFICATION_DIR))
sys.path.insert(0, str(BRIDGE_DIR))

import antigravity_bridge_server as srv  # noqa: E402
import bridge_test_client as client  # noqa: E402

CONV_BASE = "conv-synth-persist-0001-aaaa-111122223333"
CONV_EXTRA = "conv-synth-persist-0002-bbbb-444455556666"
BASE_STEPS = 12


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_transcript(transcript_dir: Path, conv_id: str, steps: int) -> None:
    path = transcript_dir / conv_id / "transcript.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for i in range(steps):
            fh.write(json.dumps({
                "step_index": i,
                "type": "USER_INPUT",
                "source": "USER_EXPLICIT",
                "status": "DONE",
                "created_at": f"2026-11-09T08:{i:02d}:00Z",
                "content": f"<USER_REQUEST>Messaggio sintetico {i}.</USER_REQUEST>",
            }, ensure_ascii=False) + "\n")


def _window(conv_id: str, max_step: int, workspace: Path, **extra) -> dict:
    return {
        "sessionId": f"sess-{conv_id[-4:]}",
        "projectId": "proj-synth",
        "taskId": "task-synth",
        "conversationId": conv_id,
        "workspacePath": str(workspace),
        "minStepIndex": 0,
        "maxStepIndex": max_step,
        "mode": "prospective_live",
        "openedAtMs": 1794200000000,
        "closedAtMs": 1794200500000,
        **extra,
    }


@pytest.fixture()
def runtime(tmp_path):
    """Isola RUNTIME_CONFIG del modulo del ponte e prepara i transcript sintetici."""
    saved = dict(srv.RUNTIME_CONFIG)
    transcripts = tmp_path / "transcripts"
    _write_transcript(transcripts, CONV_BASE, BASE_STEPS)
    _write_transcript(transcripts, CONV_EXTRA, 3)
    srv.RUNTIME_CONFIG["custom_transcript_dir"] = transcripts
    try:
        yield {"tmp": tmp_path, "transcripts": transcripts}
    finally:
        srv.RUNTIME_CONFIG.clear()
        srv.RUNTIME_CONFIG.update(saved)


def _build_synthetic_store(runtime) -> tuple[Path, int]:
    """Archivio valido con BASE_STEPS eventi sintetici, raccolta inattiva."""
    store_path = runtime["tmp"] / "synthetic_store.json"
    store = srv.default_store()
    store["windows"].append(_window(CONV_BASE, BASE_STEPS - 1, runtime["tmp"]))
    srv._sync_single_conversation(store, CONV_BASE, 1794200600000)
    store["binding"] = {**store.get("binding", {}), "active": False, "conversationId": CONV_BASE}
    clean = srv._prepare_clean_store_bytes(store)
    ok, parsed, err = srv._validate_and_parse_store_bytes(clean)
    assert ok, err
    store_path.write_bytes(clean)
    return store_path, len(parsed["eventsById"])


def _status(port: int) -> dict:
    return client.http_json(f"http://127.0.0.1:{port}/api/status")


def test_t1_absent_store_first_start(runtime):
    port = client.free_port()
    store = runtime["tmp"] / "absent_store.json"
    proc = client.start_bridge(port, store, runtime["transcripts"])
    try:
        st = _status(port)
        assert st.get("bridgeReachable") is True
        assert st.get("storeReadable") is True
        assert st.get("storeStatus") in ("ABSENT_INITIALIZED", "OK")
        assert st.get("collectionActive") is False
        assert st.get("stats", {}).get("totalStoredEventsCount") == 0
    finally:
        client.stop_bridge(proc)


def test_t2_corrupted_json_preserved_and_writes_blocked(runtime):
    port = client.free_port()
    store = runtime["tmp"] / "t2_corrupt.json"
    corrupt = b'{"version": 2, "binding": {"active": true}, "eventsById": {"agy-1": BROKEN_JSON'
    store.write_bytes(corrupt)
    proc = client.start_bridge(port, store, runtime["transcripts"])
    try:
        st = _status(port)
        _, post = client.request_json(f"http://127.0.0.1:{port}/api/binding", "POST",
                                      {"active": True, "sessionId": "s", "projectId": "p", "conversationId": CONV_BASE})
        _, clear = client.request_json(f"http://127.0.0.1:{port}/api/clear", "POST", {})
        time.sleep(0.35)
        assert st.get("storeReadable") is False
        assert st.get("storeStatus") == "CORRUPTED_UNREADABLE"
        for payload in (st.get("storeError"), post.get("error"), clear.get("error")):
            assert "Archivio non leggibile" in str(payload or "")
        assert sha256_bytes(store.read_bytes()) == sha256_bytes(corrupt)
        assert len(list(runtime["tmp"].glob("t2_corrupt.json.corrupted.*.bak"))) == 1
    finally:
        client.stop_bridge(proc)


def test_t3_null_bytes_preserved_and_blocked(runtime):
    port = client.free_port()
    store = runtime["tmp"] / "t3_null.json"
    null_bytes = b"\x00" * 223001
    store.write_bytes(null_bytes)
    proc = client.start_bridge(port, store, runtime["transcripts"])
    try:
        st = _status(port)
        evs = client.http_json(f"http://127.0.0.1:{port}/api/events")
        client.request_json(f"http://127.0.0.1:{port}/api/binding", "POST",
                            {"active": False, "conversationId": CONV_BASE})
        time.sleep(0.35)
        assert st.get("storeReadable") is False
        assert st.get("storeStatus") == "CORRUPTED_UNREADABLE"
        assert "byte nulli" in str(st.get("storeError") or "")
        assert evs.get("storeReadable") is False
        assert store.read_bytes() == null_bytes
    finally:
        client.stop_bridge(proc)


def test_t5_no_rewrite_and_t6_concurrent_instance_blocked(runtime):
    store, base_count = _build_synthetic_store(runtime)
    port = client.free_port()
    proc = client.start_bridge(port, store)
    try:
        st1 = _status(port)
        mtime1, sha1 = store.stat().st_mtime_ns, sha256_bytes(store.read_bytes())
        time.sleep(0.2)
        _status(port)
        ev = client.http_json(f"http://127.0.0.1:{port}/api/events")
        st3 = _status(port)
        assert st1.get("stats", {}).get("writeCount", 0) == 0
        assert st3.get("stats", {}).get("writeCount", 0) == 0
        assert store.stat().st_mtime_ns == mtime1 and sha256_bytes(store.read_bytes()) == sha1
        assert len(ev.get("events", [])) == base_count == BASE_STEPS
        assert st3.get("collectionActive") is False

        second = subprocess.run(
            [sys.executable, str(client.BRIDGE_SCRIPT), "--port", str(client.free_port()), "--store-path", str(store)],
            capture_output=True, text=True, timeout=15,
        )
        assert second.returncode == 2
        assert "un'altra istanza" in (second.stderr or "")
    finally:
        client.stop_bridge(proc)


def test_t4_validated_bak_and_t7_reconstructed_metadata(runtime):
    store, base_count = _build_synthetic_store(runtime)
    srv.RUNTIME_CONFIG["store_path"] = store
    orphan_tmp = store.with_name(f"{store.name}.tmp.99999")
    orphan_tmp.write_bytes(b'{"version": 2, "truncated')

    loaded = srv.load_store()
    assert len(loaded["eventsById"]) == base_count
    original_events = {k: dict(v) for k, v in loaded["eventsById"].items()}
    rec_ts = 1794300000000
    loaded["windows"].append(_window(CONV_EXTRA, 1, runtime["tmp"], reconstructedFromTranscript=True,
                                     recoveredAtMs=rec_ts))
    srv._sync_single_conversation(loaded, CONV_EXTRA, rec_ts)
    assert srv.save_store(loaded) is True

    bak = store.with_name(f"{store.name}.bak")
    bak_ok, bak_parsed, _ = srv._validate_and_parse_store_bytes(bak.read_bytes())
    main_ok, main_parsed, _ = srv._validate_and_parse_store_bytes(store.read_bytes())
    assert bak_ok and len(bak_parsed["eventsById"]) == base_count
    assert main_ok and len(main_parsed["eventsById"]) > base_count

    # T7: originali intatti e non duplicati, ricostruiti dichiarati come tali
    for eid, ev in original_events.items():
        assert main_parsed["eventsById"][eid] == ev
    assert len(main_parsed["eventsById"]) == len(set(main_parsed["eventsById"]))
    rec_ev = main_parsed["eventsById"].get(f"agy-{CONV_EXTRA}-step-1-prompt")
    assert rec_ev is not None
    assert rec_ev.get("recoveredFromTranscript") is True
    assert rec_ev.get("recoveredAtMs") == rec_ts
    assert rec_ev.get("receivedTimestampMs") is None
    assert rec_ev.get("ingestionLagMs") is None

    # Riavvio sullo stesso archivio: nessuna duplicazione
    port = client.free_port()
    proc = client.start_bridge(port, store)
    try:
        ev = client.http_json(f"http://127.0.0.1:{port}/api/events")
        ids = [e["id"] for e in ev.get("events", [])]
        assert len(ids) == len(set(ids)) == len(main_parsed["eventsById"])
    finally:
        client.stop_bridge(proc)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
