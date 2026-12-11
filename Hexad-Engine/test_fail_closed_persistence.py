"""
Sprint A — Niente più `except: pass` silenziosi su memoria immunitaria e baseline.

- NemesisThymusEngine: archivio corrotto -> INTEGRITY_FAILURE, scansioni negate, file preservato,
  scrittura rifiutata; salvataggio fallito -> ThymusPersistenceError esplicita.
- HexadGuardian: file non parsabile -> registrato e riportato dal bootstrap, modifiche bloccate.
"""

import json
import logging
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hexad_core  # noqa: E402,F401  (configura sys.path dei motori come in produzione)
from hexad_guardian import HexadGuardian  # noqa: E402
from nemesis_thymus import NemesisThymusEngine, ThymusPersistenceError  # noqa: E402


def _write_store(ws, text):
    hexad_dir = ws / ".hexad"
    hexad_dir.mkdir(exist_ok=True)
    path = hexad_dir / "thymus_antibodies.json"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("corrupted", [
    "{ CORRUPTED JSON !!!",
    json.dumps({"antibodies": "non-una-lista"}),
    json.dumps({"antibodies": [{"antibody_id": "X", "campo_sconosciuto": 1}]}),
    json.dumps(["lista", "invece", "di", "oggetto"]),
])
def test_thymus_corrupted_store_is_fail_closed(tmp_path, caplog, corrupted):
    path = _write_store(tmp_path, corrupted)
    with caplog.at_level(logging.ERROR, logger="hexad.thymus"):
        thymus = NemesisThymusEngine(str(tmp_path))
    assert thymus.integrity_status == "INTEGRITY_FAILURE"
    assert any("corrotta" in r.getMessage() for r in caplog.records)

    verdict = thymus.negative_selection_scan("echo innocuo")
    assert verdict.is_safe_self is False
    assert "THYMUS_INTEGRITY_FAILURE" in verdict.threat_description

    with pytest.raises(ThymusPersistenceError):
        thymus.synthesize_antibody(r"os\.system\(", "SECURITY", "test")
    # Il file corrotto non viene sovrascritto e ne resta una copia forense
    assert path.read_text(encoding="utf-8") == corrupted
    assert any(p.name.startswith("thymus_antibodies.json.corrupt-") for p in path.parent.iterdir())


def test_thymus_save_failure_is_explicit(tmp_path, monkeypatch, caplog):
    thymus = NemesisThymusEngine(str(tmp_path))
    assert thymus.integrity_status == "READY"

    def boom(*_a, **_k):
        raise OSError("disco pieno (simulato)")

    monkeypatch.setattr(os, "replace", boom)
    with caplog.at_level(logging.ERROR, logger="hexad.thymus"):
        with pytest.raises(ThymusPersistenceError):
            thymus.synthesize_antibody(r"eval\(", "SECURITY", "Blocca eval")
    assert "disco pieno" in (thymus.persistence_error or "")
    assert any("salvataggio anticorpi fallito" in r.getMessage() for r in caplog.records)
    assert not (tmp_path / ".hexad" / "thymus_antibodies.json.tmp").exists()


def test_thymus_healthy_store_roundtrip(tmp_path):
    thymus = NemesisThymusEngine(str(tmp_path))
    thymus.synthesize_antibody(r"os\.system\(", "SECURITY", "Unsafe os.system")
    reloaded = NemesisThymusEngine(str(tmp_path))
    assert reloaded.integrity_status == "READY"
    assert reloaded.negative_selection_scan("os.system('whoami')").is_safe_self is False
    assert reloaded.negative_selection_scan("print('ok')").is_safe_self is True


def test_guardian_reports_and_blocks_unparseable_files(tmp_path, caplog):
    (tmp_path / "good.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (tmp_path / "broken.py").write_text("def rotto(:\n    pass\n", encoding="utf-8")
    (tmp_path / "latin1.py").write_bytes("NOME = 'caff\xe8'\n".encode("latin-1"))

    guardian = HexadGuardian(str(tmp_path))
    with caplog.at_level(logging.WARNING, logger="hexad.guardian"):
        boot = guardian.bootstrap_project(force_refresh=True)

    assert boot["unparseable_count"] == 2
    assert set(boot["unparseable_files"]) == {"broken.py", "latin1.py"}
    assert "SyntaxError" in boot["unparseable_files"]["broken.py"]
    assert any("non indicizzabili" in r.getMessage() for r in caplog.records)

    res = guardian.verify_proposed_edit("broken.py", "def rotto():\n    return 'riscritto'\n")
    assert res.is_authorized is False
    assert res.status == "REJECTED_UNVERIFIABLE_BASELINE"

    # Lo stato sopravvive al riavvio (persistito in .hexad/baseline_unparseable.json)
    reloaded = HexadGuardian(str(tmp_path))
    assert reloaded.verify_proposed_edit("broken.py", "x = 1\n").status == "REJECTED_UNVERIFIABLE_BASELINE"

    # File sano: indicizzato normalmente
    assert "ok" in guardian.invariants["good.py"]


def test_guardian_corrupted_unparseable_registry_is_integrity_failure(tmp_path):
    hexad_dir = tmp_path / ".hexad"
    hexad_dir.mkdir()
    (hexad_dir / "baseline_unparseable.json").write_text("[1, 2", encoding="utf-8")
    guardian = HexadGuardian(str(tmp_path))
    assert guardian.integrity_status == "INTEGRITY_FAILURE"
    assert guardian.verify_proposed_edit("a.py", "x = 1\n").status == "REJECTED_INTEGRITY_FAILURE"
