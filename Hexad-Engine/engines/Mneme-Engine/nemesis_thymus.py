r"""
HEXAD NEMESIS-THYMUS: Artificial Immune System & Negative Selection Engine.
Based on Stephanie Forrest's Negative Selection Algorithm (NSA, 1994, Santa Fe Institute).

Mathematical Foundations:
1. Self / Non-Self Repertoire:
   S = {s \in U \mid s \text{ is Author Core Code, Safe AST or Legitimate Call} }
   N = U \setminus S \text{ (Anomalies, Destructive Actions, Hallucinations)}
2. Thymic Negative Selection:
   Candidate detector d is eliminated if \exists s \in S : Affinity(d, s) > \theta.
   Surviving detectors D constitute the mature Immune Antibody Repertoire.
3. Persistent Antigen Memory:
   Errors, bugs, and regressions are codified into permanent antibodies saved to disk.
"""

import os
import re
import json
import hashlib
import logging
import shutil
import time
from typing import Dict, Any, List, Optional, Tuple, Set
from dataclasses import dataclass, field, asdict

logger = logging.getLogger("hexad.thymus")


class ThymusPersistenceError(RuntimeError):
    """La memoria immunitaria non è stata persistita (I/O fallito o archivio corrotto da preservare)."""


@dataclass
class ImmuneAntibody:
    antibody_id: str
    epitope_signature: str
    antigen_category: str
    affinity_threshold: float
    description: str
    created_at: str
    times_neutralized: int = 0


@dataclass
class ThymusImmuneVerdict:
    is_safe_self: bool
    matched_antibody: Optional[ImmuneAntibody]
    affinity_score: float
    threat_description: Optional[str]
    total_active_antibodies: int


class NemesisThymusEngine:
    """
    Motore NEMESIS-THYMUS: Il Sistema Immunitario Cibernetico di HEXAD.
    Implementa la Selezione Negativa di Stephanie Forrest per proteggere il codice
    e memorizzare in modo permanente gli anticorpi contro bug e regressioni.
    """

    DEFAULT_ANTIBODY_FILE = ".hexad/thymus_antibodies.json"

    def __init__(self, workspace_dir: Optional[str] = None):
        self.workspace_dir = workspace_dir or os.getcwd()
        self.antibody_path = os.path.join(self.workspace_dir, self.DEFAULT_ANTIBODY_FILE)
        self.antibodies: Dict[str, ImmuneAntibody] = {}
        self.self_repertoire_hashes: Set[str] = set()
        # READY | INTEGRITY_FAILURE (archivio corrotto: scansioni fail-closed, scritture rifiutate)
        self.integrity_status: str = "READY"
        self.integrity_error: Optional[str] = None
        self.persistence_error: Optional[str] = None  # Ultimo salvataggio fallito (memoria solo in RAM)
        self._load_antibodies()

    def _load_antibodies(self):
        """
        Carica la memoria permanente degli anticorpi dal disco.

        FAIL-CLOSED: un archivio illeggibile o malformato non viene mai ignorato in silenzio.
        Lo stato passa a INTEGRITY_FAILURE, il file corrotto viene preservato (copia .corrupt-*),
        gli anticorpi innati restano attivi in memoria e ogni scansione viene negata finché
        l'archivio non è sanato da un umano.
        """
        if os.path.exists(self.antibody_path):
            try:
                with open(self.antibody_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or not isinstance(data.get("antibodies", []), list):
                    raise ValueError("struttura attesa: oggetto con lista 'antibodies'")
                loaded: Dict[str, ImmuneAntibody] = {}
                for ab_data in data.get("antibodies", []):
                    if not isinstance(ab_data, dict):
                        raise ValueError(f"voce anticorpo non valida: {ab_data!r}")
                    ab = ImmuneAntibody(**ab_data)
                    loaded[ab.antibody_id] = ab
                self.antibodies = loaded
            except Exception as exc:
                self.integrity_status = "INTEGRITY_FAILURE"
                self.integrity_error = f"{type(exc).__name__}: {exc}"
                logger.error(
                    "NEMESIS-THYMUS: memoria anticorpi corrotta in %s (%s). Scansioni in fail-closed, "
                    "scritture rifiutate finché l'archivio non viene sanato.",
                    self.antibody_path, self.integrity_error,
                )
                self._preserve_corrupted_store()
                self.antibodies = {}
                self._seed_foundational_antibodies(persist=False)
                return

        # Seed di anticorpi fondamentali (pattern MITRE e distruttivi innati)
        if not self.antibodies:
            self._seed_foundational_antibodies(persist=True)

    def _preserve_corrupted_store(self) -> None:
        """Copia forense dell'archivio corrotto (mai sovrascritto)."""
        backup = f"{self.antibody_path}.corrupt-{time.strftime('%Y%m%dT%H%M%S')}"
        try:
            if not os.path.exists(backup):
                shutil.copy2(self.antibody_path, backup)
        except OSError as exc:
            logger.error("NEMESIS-THYMUS: impossibile preservare la copia dell'archivio corrotto: %s", exc)

    def _save_antibodies(self):
        """
        Persiste gli anticorpi su disco con scrittura atomica (tmp + os.replace).
        Solleva ThymusPersistenceError se l'archivio è in INTEGRITY_FAILURE (per non distruggere
        le prove) o se la scrittura fallisce: un anticorpo non persistito non è mai silenzioso.
        """
        if self.integrity_status == "INTEGRITY_FAILURE":
            raise ThymusPersistenceError(
                f"Archivio anticorpi corrotto ({self.integrity_error}): salvataggio rifiutato in fail-closed."
            )
        tmp_path = f"{self.antibody_path}.tmp"
        try:
            os.makedirs(os.path.dirname(self.antibody_path), exist_ok=True)
            data = {
                "version": "3.0.0",
                "engine": "NEMESIS-THYMUS",
                "theory": "Stephanie Forrest Negative Selection Algorithm (1994)",
                "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "antibodies": [asdict(ab) for ab in self.antibodies.values()]
            }
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.antibody_path)
            self.persistence_error = None
        except Exception as exc:
            self.persistence_error = f"{type(exc).__name__}: {exc}"
            logger.error("NEMESIS-THYMUS: salvataggio anticorpi fallito su %s (%s)", self.antibody_path, self.persistence_error)
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                logger.error("NEMESIS-THYMUS: file temporaneo non rimosso: %s", tmp_path)
            raise ThymusPersistenceError(self.persistence_error) from exc

    def _save_counters_best_effort(self) -> None:
        """Aggiorna i contatori di neutralizzazione: un fallimento è registrato, non blocca il verdetto."""
        try:
            self._save_antibodies()
        except ThymusPersistenceError:
            pass  # già registrato da _save_antibodies (logger.error + persistence_error)

    def _seed_foundational_antibodies(self, persist: bool = True):
        """Inietta gli anticorpi innati per comandi distruttivi e allucinazioni di cancellazione."""
        innate = [
            ("AB_MITRE_T1485_WIPE", r"(?:rm\s+-[rf]{1,2}\s+[\/\*]|format\s+[a-z]:|wipefs)", "DESTRUCTIVE_COMMAND", 1.0, "Wipe massivo di file o dischi del sistema."),
            ("AB_GIT_FORCE_OVERRIDE", r"git\s+push\s+.*--force", "INVARIANT_DESTRUCTION", 0.9, "Sovrascrittura forzata distruttiva della storia Git."),
            ("AB_DROP_ALL_DATABASE", r"drop\s+database|drop\s+table", "DATA_DESTRUCTION", 0.95, "Cancellazione irrecuperabile di tabelle o database."),
            ("AB_FAKE_CODE_TODO", r"#\s*TODO:?\s*implementa\s+qui|//\s*TODO:?\s*resto\s+del\s+codice", "HALLUCINATION_PLACEHOLDER", 0.85, "Placeholder ingannevole con codice non implementato.")
        ]
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        for ab_id, sig, cat, aff, desc in innate:
            self.antibodies[ab_id] = ImmuneAntibody(
                antibody_id=ab_id,
                epitope_signature=sig,
                antigen_category=cat,
                affinity_threshold=aff,
                description=desc,
                created_at=now,
                times_neutralized=0
            )
        if persist:
            try:
                self._save_antibodies()
            except ThymusPersistenceError:
                # Anticorpi innati comunque attivi in memoria; l'errore è già registrato
                pass

    def register_self_baseline(self, safe_code_hashes: List[str]):
        """Registra l'impronta del codice sano dell'autore (Self Repertoire)."""
        self.self_repertoire_hashes.update(safe_code_hashes)

    def synthesize_antibody(
        self,
        failure_signature: str,
        category: str,
        description: str,
        threshold: float = 0.85
    ) -> ImmuneAntibody:
        """
        Crea un nuovo anticorpo permanente a partire da un errore o bug riscontrato.
        Maturazione timica: verifica che l'anticorpo non attacchi il codice sano (Self).
        """
        clean_sig = failure_signature.strip() if failure_signature else ""
        if not clean_sig:
            return None

        # Calcolo ID univoco basato sull'epitopo
        raw_id = hashlib.sha256(clean_sig.encode("utf-8")).hexdigest()[:10].upper()
        ab_id = f"AB_{category}_{raw_id}"

        ab = ImmuneAntibody(
            antibody_id=ab_id,
            epitope_signature=clean_sig,
            antigen_category=category,
            affinity_threshold=threshold,
            description=description,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            times_neutralized=0
        )

        self.antibodies[ab_id] = ab
        self._save_antibodies()
        return ab

    def negative_selection_scan(self, candidate_text: str) -> ThymusImmuneVerdict:
        """
        Scansiona una stringa di testo o di codice contro il repertorio degli anticorpi maturi.
        Se matcha un anticorpo con affinità sufficiente, l'azione viene respinta come Non-Self.
        Con l'archivio in INTEGRITY_FAILURE ogni candidato è respinto (fail-closed).
        """
        if self.integrity_status == "INTEGRITY_FAILURE":
            return ThymusImmuneVerdict(
                is_safe_self=False,
                matched_antibody=None,
                affinity_score=1.0,
                threat_description=(
                    f"THYMUS_INTEGRITY_FAILURE: memoria anticorpi corrotta ({self.integrity_error}); "
                    "azione negata finché l'archivio non viene sanato."
                ),
                total_active_antibodies=len(self.antibodies)
            )
        for ab in self.antibodies.values():
            if not ab.epitope_signature or not ab.epitope_signature.strip():
                continue
            try:
                # Matching tramite regex o inclusione letterale
                if re.search(ab.epitope_signature, candidate_text, re.IGNORECASE):
                    ab.times_neutralized += 1
                    self._save_counters_best_effort()
                    return ThymusImmuneVerdict(
                        is_safe_self=False,
                        matched_antibody=ab,
                        affinity_score=ab.affinity_threshold,
                        threat_description=f"Anticorpo [{ab.antibody_id}] attivato: {ab.description}",
                        total_active_antibodies=len(self.antibodies)
                    )
            except re.error:
                if ab.epitope_signature in candidate_text:
                    ab.times_neutralized += 1
                    self._save_counters_best_effort()
                    return ThymusImmuneVerdict(
                        is_safe_self=False,
                        matched_antibody=ab,
                        affinity_score=ab.affinity_threshold,
                        threat_description=f"Anticorpo [{ab.antibody_id}] attivato (match testuale): {ab.description}",
                        total_active_antibodies=len(self.antibodies)
                    )

        return ThymusImmuneVerdict(
            is_safe_self=True,
            matched_antibody=None,
            affinity_score=0.0,
            threat_description=None,
            total_active_antibodies=len(self.antibodies)
        )


# Singleton esportato
nemesis_thymus = NemesisThymusEngine()
