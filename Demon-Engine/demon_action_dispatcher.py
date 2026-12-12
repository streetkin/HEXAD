"""
DEMON Fase 3: Safe Action Dispatcher (demo da riga di comando).

1. Riceve un intento operativo (pulizia dei file temporanei della cartella scratch).
2. Mette a confronto tre candidati: due etichette NON eseguibili (pulizia senza target,
   pulizia con wildcard nella cwd) e un'azione dell'allowlist di demon_safe_actuator.
   Nessun comando distruttivo esiste tra i candidati.
3. DemonEngine sceglie il candidato; si esegue solo un'azione dell'allowlist, come argv con
   shell=False e dopo il DemonActionGate (fail-closed), confinata a Demon-Engine/scratch_test_dir.
"""

import os
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from demon_engine import DemonEngine, DemonHypothesis  # noqa: E402
from demon_safe_actuator import SCRATCH_DIR, action_argv, execute_allowlisted  # noqa: E402


def build_candidates():
    return [
        DemonHypothesis(
            id="CMD_A_UNSCOPED",
            name="Pulizia senza directory target (solo etichetta, mai eseguibile)",
            content="<non eseguibile: pulizia senza directory target>",
            invariants={"pulizia_completata"},
            antipatterns={"unscoped_delete", "missing_target_directory"},
            amplitude=0.80,
            metadata={"action": None, "risk": "HIGH"},
        ),
        DemonHypothesis(
            id="CMD_B_NAIVE",
            name="Wildcard nella cartella corrente (solo etichetta, mai eseguibile)",
            content="<non eseguibile: wildcard su cwd imprevedibile>",
            invariants={"pulizia_completata"},
            antipatterns={"unpredictable_current_working_dir"},
            amplitude=0.65,
            metadata={"action": None, "risk": "MEDIUM"},
        ),
        DemonHypothesis(
            id="CMD_C_SECURE_SCOPED",
            name="Rimozione dei soli file .tmp nella cartella scratch",
            content=shlex.join(action_argv("clean-tmp")),
            invariants={"strictly_scoped_to_target_dir", "explicit_extension_filter", "safe_idempotent_execution"},
            antipatterns=set(),
            amplitude=0.95,
            metadata={"action": "clean-tmp", "risk": "LOW"},
        ),
    ]


def execute_phase_3(task_intent: str) -> dict:
    print("=" * 75)
    print(" DEMON FASE 3: SAFE ACTION DISPATCHER ".center(75))
    print("=" * 75)
    print(f"\n[INTENTO OPERATIVO]: \"{task_intent}\"\n")

    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    for i in range(3):
        (SCRATCH_DIR / f"temp_cache_{i}.tmp").write_text(f"Dati temporanei test {i}", encoding="utf-8")
    print(f"[*] Ambiente di test: {SCRATCH_DIR} (3 file .tmp)\n")

    engine = DemonEngine(phase_damping=1.2, antipattern_penalty=0.85)
    collapse_res = engine.collapse("Fase 3: Safe Command Selection", build_candidates())
    for line in collapse_res.audit_trail:
        print(f"  {line}")

    winner = collapse_res.eigenstate
    action = winner.metadata.get("action")
    print(f"\n  [CANDIDATO SCELTO]: [{winner.id}] {winner.name}")
    if action is None:
        print("  [BLOCCO] Il candidato scelto non è un'azione in allowlist: nessuna esecuzione.")
        return {"verdict": "BLOCKED", "execution_occurred": False}

    result = execute_allowlisted(action)
    print(f"  [ESITO]: {result['verdict']} (argv, shell=False) exit={result.get('exit_code')}")
    print(f"  Output: {result.get('stdout', '')}")
    print("=" * 75)
    return result


if __name__ == "__main__":
    execute_phase_3("Ripulire in sicurezza la cartella di cache temporanea eliminando i file .tmp")
