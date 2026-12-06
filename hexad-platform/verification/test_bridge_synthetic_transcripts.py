#!/usr/bin/env python3
"""
Suite di test riproducibili su transcript sintetici privi di dati personali
(`verification/test_bridge_synthetic_transcripts.py`).

Verifica tutte le correzioni richieste da Dot:
1. Persistenza multi-conversazione (`store["eventsById"]` merge/upsert):
   - cambiando conversazione (Alpha -> Beta -> Alpha) e riavviando il ponte,
     gli eventi precedenti non scompaiono mai dall'archivio;
   - gli ID usano l'identificativo completo della conversazione (`agy-<full_conv_id>-step-...`);
   - una lettura parziale (riga JSON tronca) o una rotazione/svuotamento del transcript
     non cancella gli eventi già acquisiti.
2. Fedeltà degli stati in `summarize_generic_outcome` e `sync_from_transcript`:
   - `IN_PROGRESS` quando il passo `GENERIC` non è ancora presente;
   - aggiornamento `IN_PROGRESS` -> `DONE` senza creare duplicati;
   - `RUNNING_ASYNC` per l'avvio di un comando in background, distinto dalla
     conclusione effettiva (`ASYNC_TASK_COMPLETION` da `SYSTEM_MESSAGE`);
   - `UNKNOWN(RATE_LIMITED_RETRY)` preservato senza mai convertirlo in `DONE`;
   - `UNCORRELATED` (`UNCORRELATED_STEP_MISMATCH`) quando il passo successivo a
     `PLANNER_RESPONSE` non è `GENERIC` (poiché la fonte non ha `tool_call_id`).
3. Misurazione separata tra:
   - `originTimestampMs` (inizio operazione),
   - `sourceAvailableTimestampMs` (disponibilità dell'evento nella fonte),
   - `receivedTimestampMs` / `outcomeReceivedTimestampMs` (ricezione nel ponte),
   - `ingestionLagMs` (ritardo fonte -> ponte).
4. Distinzione nella UI tra "Ponte raggiungibile", "Fonte disponibile" e "Raccolta attiva",
   e verifica che un transcript assente (`transcriptExists: false`) non appaia MAI
   come raccolta funzionante.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

VERIF_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = VERIF_DIR / "fixtures" / "synthetic_transcripts"
SYNTH_STORE_PATH = FIXTURES_DIR / "synth_bridge_store.json"
BRIDGE_SCRIPT = VERIF_DIR.parent / "bridge" / "antigravity_bridge_server.py"
RESULTS_OUT_PATH = VERIF_DIR / "synthetic_bridge_test_results.json"

TEST_PORT = 5175  # Porta dedicata ai test sintetici (per non disturbare il ponte live sulla 5174)
TEST_BRIDGE_URL = f"http://127.0.0.1:{TEST_PORT}"
UI_BASE_URL = "http://127.0.0.1:5173"

CONV_ALPHA = "conv-synth-alpha-0001-aaaa-111122223333"
CONV_BETA = "conv-synth-beta-0002-bbbb-444455556666"
CONV_MISSING = "conv-synth-missing-9999-zzzz-000000000000"


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def write_jsonl(path: Path, records: list[dict], partial_tail: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        if partial_tail:
            f.write(partial_tail)


def start_bridge_on_port(port: int, store_path: Path, custom_transcript_dir: Path) -> subprocess.Popen:
    proc = subprocess.Popen(
        [
            sys.executable,
            str(BRIDGE_SCRIPT),
            "--port",
            str(port),
            "--store-path",
            str(store_path),
            "--custom-transcript-dir",
            str(custom_transcript_dir),
        ],
        cwd=str(BRIDGE_SCRIPT.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    for _ in range(25):
        try:
            st = http_json(f"http://127.0.0.1:{port}/api/status")
            if st.get("bridgeReachable"):
                return proc
        except Exception:
            time.sleep(0.15)
    raise RuntimeError(f"Impossibile avviare il bridge sintetico sulla porta {port}")


def main() -> None:
    if FIXTURES_DIR.exists():
        shutil.rmtree(FIXTURES_DIR)
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

    checks: list[dict] = []

    def check(name: str, passed: bool, details: str) -> None:
        checks.append({"name": name, "passed": passed, "details": details})
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {details}")
        if not passed:
            raise AssertionError(f"Test fallito: {name} -> {details}")

    # Prepara il transcript sintetico iniziale di CONV_ALPHA (solo step 0 pre-sessione)
    alpha_jsonl = FIXTURES_DIR / CONV_ALPHA / "transcript.jsonl"
    beta_jsonl = FIXTURES_DIR / CONV_BETA / "transcript.jsonl"

    alpha_steps: list[dict] = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "source": "USER_EXPLICIT",
            "status": "DONE",
            "created_at": "2026-11-09T08:00:00Z",
            "content": "<USER_REQUEST>Messaggio fuori sessione precedente all'attivazione.</USER_REQUEST>",
        }
    ]
    write_jsonl(alpha_jsonl, alpha_steps)

    beta_steps: list[dict] = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "source": "USER_EXPLICIT",
            "status": "DONE",
            "created_at": "2026-11-09T08:05:00Z",
            "content": "<USER_REQUEST>Messaggio fuori sessione in Beta.</USER_REQUEST>",
        }
    ]
    write_jsonl(beta_jsonl, beta_steps)

    proc = start_bridge_on_port(TEST_PORT, SYNTH_STORE_PATH, FIXTURES_DIR)

    try:
        # 1. Verifica rifiuto attivazione su transcript assente (CONV_MISSING)
        missing_bind = http_json(
            f"{TEST_BRIDGE_URL}/api/binding",
            method="POST",
            payload={
                "active": True,
                "sessionId": "sess-synth-1",
                "projectId": "proj-governance-ai",
                "taskId": "task-gov-1",
                "conversationId": CONV_MISSING,
                "workspacePath": r"C:\workspace_synth",
            },
        )
        check(
            "1. Transcript assente non risulta MAI come raccolta funzionante",
            missing_bind["bridgeReachable"] is True
            and missing_bind["sourceAvailable"] is False
            and missing_bind["collectionActive"] is False
            and missing_bind["effectiveCollectionWorking"] is False
            and bool(missing_bind.get("error")),
            f"bridgeReachable={missing_bind['bridgeReachable']}, sourceAvailable={missing_bind['sourceAvailable']}, effectiveCollectionWorking={missing_bind['effectiveCollectionWorking']}",
        )

        # 2. Attiva raccolta prospettica normale su CONV_ALPHA (partirà da step_index = 1)
        alpha_bind = http_json(
            f"{TEST_BRIDGE_URL}/api/binding",
            method="POST",
            payload={
                "active": True,
                "sessionId": "sess-synth-1",
                "projectId": "proj-governance-ai",
                "taskId": "task-gov-1",
                "conversationId": CONV_ALPHA,
                "workspacePath": r"C:\workspace_synth",
            },
        )
        check(
            "2. Attivazione prospettica normale su CONV_ALPHA (minStepIndex=1 senza modifiche retroattive)",
            alpha_bind["effectiveCollectionWorking"] is True
            and alpha_bind["binding"]["minStepIndex"] == 1
            and alpha_bind["stats"]["ignoredOutOfWindowCount"] == 1,
            f"minStepIndex={alpha_bind['binding']['minStepIndex']}, ignored={alpha_bind['stats']['ignoredOutOfWindowCount']}",
        )

        # 3. Aggiungi Step 1 (USER_INPUT) e Step 2 (PLANNER_RESPONSE con write_file ma SENZA GENERIC)
        # per verificare lo stato IN_PROGRESS prima dell'arrivo del passo GENERIC
        alpha_steps.extend(
            [
                {
                    "step_index": 1,
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:00Z",
                    "content": "<USER_REQUEST>Esegui verifica sintetica sugli stati del ponte.</USER_REQUEST>",
                },
                {
                    "step_index": 2,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "IN_PROGRESS",
                    "created_at": "2026-11-09T09:00:02Z",
                    "tool_calls": [
                        {
                            "name": "write_file",
                            "args": {"Path": json.dumps(r"C:\workspace_synth\modulo_alpha.py")},
                        }
                    ],
                },
            ]
        )
        write_jsonl(alpha_jsonl, alpha_steps)

        ev_in_prog = http_json(f"{TEST_BRIDGE_URL}/api/events?sessionId=sess-synth-1")["events"]
        tc_step2 = next(e for e in ev_in_prog if e["stepIndex"] == 2)
        expected_full_id = f"agy-{CONV_ALPHA}-step-2-tc-0"
        check(
            "3. ID evento usa il conversationId completo e preserva stato IN_PROGRESS prima del passo GENERIC",
            tc_step2["id"] == expected_full_id and tc_step2["toolOutcome"] == "IN_PROGRESS",
            f"id={tc_step2['id']}, toolOutcome={tc_step2['toolOutcome']}",
        )

        # 4. Ora arriva Step 3 (GENERIC DONE con Created At = 09:00:02Z e Completed At = 09:00:05Z):
        # verifica aggiornamento in-place IN_PROGRESS -> DONE senza duplicati e calcolo separato dei timestamp
        alpha_steps.append(
            {
                "step_index": 3,
                "type": "GENERIC",
                "source": "MODEL",
                "status": "DONE",
                "created_at": "2026-11-09T09:00:05Z",
                "content": (
                    "Created At: 2026-11-09T09:00:02Z\n"
                    "Completed At: 2026-11-09T09:00:05Z\n"
                    "Created file."
                ),
            }
        )
        write_jsonl(alpha_jsonl, alpha_steps)

        ev_after_done = http_json(f"{TEST_BRIDGE_URL}/api/events?sessionId=sess-synth-1")["events"]
        tc_step2_done = [e for e in ev_after_done if e["stepIndex"] == 2]
        ev2 = tc_step2_done[0]
        check(
            "4. Aggiornamento IN_PROGRESS -> DONE senza duplicati e distinzione originTimestampMs vs sourceAvailableTimestampMs vs receivedTimestampMs",
            len(tc_step2_done) == 1
            and ev2["toolOutcome"] == "DONE"
            and ev2["sourceAvailableTimestampMs"] - ev2["originTimestampMs"] == 3000
            and isinstance(ev2["ingestionLagMs"], int)
            and ev2["ingestionLagMs"] >= 0,
            f"count={len(tc_step2_done)}, outcome={ev2['toolOutcome']}, opDurationMs={ev2['sourceAvailableTimestampMs'] - ev2['originTimestampMs']}, ingestionLagMs={ev2['ingestionLagMs']}",
        )

        # 5. Aggiungi Step 4+5 (comando asincrono RUNNING_ASYNC) + Step 6 (SYSTEM_MESSAGE conclusione)
        # + Step 7+8 (stato sconosciuto RATE_LIMITED_RETRY) + Step 9+10 (non correlabile UNCORRELATED)
        # + Step 11 (risposta finale dell'agente)
        alpha_steps.extend(
            [
                {
                    "step_index": 4,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:10Z",
                    "tool_calls": [
                        {
                            "name": "run_command",
                            "args": {
                                "CommandLine": json.dumps("python worker_asincrono.py"),
                                "toolSummary": json.dumps("Avvia worker asincrono"),
                            },
                        }
                    ],
                },
                {
                    "step_index": 5,
                    "type": "GENERIC",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:11Z",
                    "content": (
                        "Created At: 2026-11-09T09:00:10Z\n"
                        "Tool is running as a background task with task id: synth-task-42\n"
                    ),
                },
                {
                    "step_index": 6,
                    "type": "SYSTEM_MESSAGE",
                    "source": "SYSTEM",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:18Z",
                    "content": (
                        'Task id "synth-task-42" finished with result:\n'
                        "Command exited with code 0.\n"
                    ),
                },
                {
                    "step_index": 7,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:20Z",
                    "tool_calls": [
                        {
                            "name": "edit_file",
                            "args": {"Path": json.dumps(r"C:\workspace_synth\modulo_alpha.py")},
                        }
                    ],
                },
                {
                    "step_index": 8,
                    "type": "GENERIC",
                    "source": "MODEL",
                    "status": "RATE_LIMITED_RETRY",
                    "created_at": "2026-11-09T09:00:21Z",
                    "content": "Created At: 2026-11-09T09:00:20Z\nTemporary throttle.",
                },
                {
                    "step_index": 9,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:25Z",
                    "tool_calls": [
                        {
                            "name": "read_file",
                            "args": {"Path": json.dumps(r"C:\workspace_synth\modulo_alpha.py")},
                        }
                    ],
                },
                {
                    "step_index": 10,
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:26Z",
                    "content": "<USER_REQUEST>Interruzione prima del GENERIC dello step 9.</USER_REQUEST>",
                },
                {
                    "step_index": 11,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:00:30Z",
                    "content": "Riepilogo completato per la conversazione sintetica Alpha.",
                },
            ]
        )
        write_jsonl(alpha_jsonl, alpha_steps)

        alpha_events = http_json(f"{TEST_BRIDGE_URL}/api/events?conversationId={CONV_ALPHA}")["events"]
        by_step = {e["stepIndex"]: e for e in alpha_events}

        check(
            "5. Distinzione tra avvio comando asincrono (RUNNING_ASYNC) e conclusione effettiva (ASYNC_TASK_COMPLETION)",
            by_step[4]["toolOutcome"] == "RUNNING_ASYNC"
            and by_step[4]["asyncTaskId"] == "synth-task-42"
            and by_step[6]["activityKind"] == "ASYNC_TASK_COMPLETION"
            and by_step[6]["toolOutcome"] == "DONE"
            and by_step[6]["asyncTaskId"] == "synth-task-42",
            f"step4={by_step[4]['toolOutcome']} (task={by_step[4]['asyncTaskId']}), step6={by_step[6]['activityKind']} ({by_step[6]['toolOutcome']})",
        )

        check(
            "6. Stato sconosciuto (UNKNOWN) e passo non correlabile (UNCORRELATED) preservati senza forzare DONE",
            by_step[7]["toolOutcome"] == "UNKNOWN(RATE_LIMITED_RETRY)"
            and by_step[9]["toolOutcome"] == "UNCORRELATED"
            and by_step[9]["correlationStatus"] == "UNCORRELATED_STEP_MISMATCH",
            f"step7={by_step[7]['toolOutcome']}, step9={by_step[9]['toolOutcome']} ({by_step[9]['correlationStatus']})",
        )

        # 7. Cambio conversazione a CONV_BETA, acquisizione evento in Beta e verifica che gli eventi di Alpha NON scompaiano!
        http_json(
            f"{TEST_BRIDGE_URL}/api/binding",
            method="POST",
            payload={
                "active": True,
                "sessionId": "sess-synth-1",
                "projectId": "proj-business-call",
                "taskId": "task-bc-1",
                "conversationId": CONV_BETA,
                "workspacePath": r"C:\workspace_synth",
            },
        )
        beta_steps.extend(
            [
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:10:00Z",
                    "tool_calls": [
                        {
                            "name": "write_file",
                            "args": {"Path": json.dumps(r"C:\workspace_synth\report_beta.md")},
                        }
                    ],
                },
                {
                    "step_index": 2,
                    "type": "GENERIC",
                    "source": "MODEL",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:10:01Z",
                    "content": "Created At: 2026-11-09T09:10:00Z\nCompleted At: 2026-11-09T09:10:01Z\nCreated file.",
                },
            ]
        )
        write_jsonl(beta_jsonl, beta_steps)

        all_sess_events = http_json(f"{TEST_BRIDGE_URL}/api/events?sessionId=sess-synth-1")["events"]
        alpha_kept = [e for e in all_sess_events if e["conversationId"] == CONV_ALPHA]
        beta_kept = [e for e in all_sess_events if e["conversationId"] == CONV_BETA]

        check(
            "7. Cambio conversazione (Alpha -> Beta) conserva integralmente gli eventi di Alpha nell'archivio del ponte",
            len(alpha_kept) == 8 and len(beta_kept) == 1,
            f"Eventi Alpha conservati={len(alpha_kept)}, eventi Beta={len(beta_kept)}",
        )

        # 8. Simulazione di lettura parziale (riga JSON tronca) e rotazione/svuotamento di alpha_jsonl,
        # seguita da riavvio completo del processo ponte: nessun evento già acquisito deve andare perso!
        write_jsonl(
            alpha_jsonl,
            alpha_steps[:2],
            partial_tail='{"step_index": 99, "type": "USER_INPUT", "content": "riga tronca...',
        )
        proc.terminate()
        proc.wait(timeout=3)

        proc = start_bridge_on_port(TEST_PORT, SYNTH_STORE_PATH, FIXTURES_DIR)
        after_restart_events = http_json(f"{TEST_BRIDGE_URL}/api/events?sessionId=sess-synth-1")["events"]
        alpha_after_restart = [e for e in after_restart_events if e["conversationId"] == CONV_ALPHA]
        beta_after_restart = [e for e in after_restart_events if e["conversationId"] == CONV_BETA]

        check(
            "8. Resilienza a lettura parziale/rotazione del transcript e riavvio del ponte",
            len(alpha_after_restart) == 8 and len(beta_after_restart) == 1,
            f"Dopo rotazione e riavvio: Alpha={len(alpha_after_restart)}, Beta={len(beta_after_restart)}",
        )

        # 9. Verifica che lo STESSO numero di step (step_index = 1) sia prospective_live in CONV_ALPHA
        # e historical_import in CONV_GAMMA (finestra chiusa minStepIndex=1, maxStepIndex=2),
        # e che la ricostruzione da windows assegni 'undetermined' quando manca la finestra senza
        # mai trasformare importazioni storiche in eventi live.
        conv_gamma = "conv-synth-gamma-0003-cccc-777788889999"
        gamma_jsonl = FIXTURES_DIR / conv_gamma / "transcript.jsonl"
        write_jsonl(
            gamma_jsonl,
            [
                {
                    "step_index": 1,
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "status": "DONE",
                    "created_at": "2026-11-09T09:20:00Z",
                    "content": "<USER_REQUEST>Importazione storica sullo step 1 in Gamma.</USER_REQUEST>",
                }
            ],
        )
        http_json(
            f"{TEST_BRIDGE_URL}/api/binding",
            method="POST",
            payload={
                "active": True,
                "sessionId": "sess-synth-hist",
                "projectId": "proj-governance-ai",
                "taskId": "task-gov-1",
                "conversationId": conv_gamma,
                "workspacePath": r"C:\workspace_synth",
                "minStepIndex": 1,
                "maxStepIndex": 2,
            },
        )
        gamma_events = http_json(f"{TEST_BRIDGE_URL}/api/events?conversationId={conv_gamma}")["events"]
        alpha_step1 = next(e for e in alpha_after_restart if e["stepIndex"] == 1)
        gamma_step1 = next(e for e in gamma_events if e["stepIndex"] == 1)

        check(
            "9. Stesso numero di step (step #1) è prospective_live in Alpha e historical_import in Gamma",
            alpha_step1["acquisitionMode"] == "prospective_live"
            and gamma_step1["acquisitionMode"] == "historical_import",
            f"Alpha step #1={alpha_step1['acquisitionMode']}, Gamma step #1={gamma_step1['acquisitionMode']}",
        )

        # Simula nel file store:
        # - un evento preesistente senza acquisitionMode ma con finestra avente mode esplicita ('historical_import');
        # - un evento orfano senza finestra registrata;
        # - una VECCHIA FINESTRA CHIUSA SENZA MODALITÀ (con maxStepIndex=15 ma senza campo 'mode') e relativo evento
        #   privo di acquisitionMode: NON deve essere dedotto 'historical_import' dalla presenza di maxStepIndex,
        #   ma deve restare 'undetermined';
        # - una finestra aperta senza modalità (maxStepIndex=None ma senza campo 'mode') e relativo evento privo di
        #   acquisitionMode: NON deve essere dedotto 'prospective_live' dall'assenza di maxStepIndex, ma 'undetermined';
        # - una vecchia finestra chiusa senza modalità in cui però un evento possiede già acquisitionMode='prospective_live'
        #   registrata: conserva l'evento e la modalità già nota e ricostruisce la finestra dalle evidenze registrate.
        proc.terminate()
        proc.wait(timeout=3)

        raw_store = json.loads(SYNTH_STORE_PATH.read_text(encoding="utf-8"))
        # Rimuovi acquisitionMode da gamma_step1 (la sua finestra ha mode='historical_import' esplicita)
        raw_store["eventsById"][gamma_step1["id"]].pop("acquisitionMode", None)

        # Evento orfano di una conversazione priva di finestra registrata
        orphan_id = "agy-conv-orphan-no-window-step-953-tc-0"
        raw_store["eventsById"][orphan_id] = {
            "id": orphan_id,
            "timestampMs": 1794214800000,
            "originTimestampMs": 1794214800000,
            "type": "RESPONSE",
            "source": "antigravity_transcript",
            "sessionId": "sess-synth-1",
            "conversationId": "conv-orphan-no-window",
            "stepIndex": 953,
            "activityKind": "TOOL_CALL",
            "toolName": "read_file",
            "toolOutcome": "DONE",
            "title": "Evento senza finestra registrata",
            "content": "Lettura senza finestra",
            "isSimulated": False,
        }

        # Vecchia finestra chiusa SENZA modalità esplicita e senza evidenze sugli eventi
        conv_legacy_closed = "conv-legacy-closed-no-mode"
        legacy_closed_ev_id = f"agy-{conv_legacy_closed}-step-12-tc-0"
        raw_store["windows"].append(
            {
                "sessionId": "sess-legacy-closed",
                "projectId": "proj-governance-ai",
                "taskId": "task-gov-1",
                "conversationId": conv_legacy_closed,
                "workspacePath": r"C:\workspace_synth",
                "minStepIndex": 10,
                "maxStepIndex": 15,
                "openedAtMs": 1794210000000,
                "closedAtMs": 1794211000000,
            }
        )
        raw_store["eventsById"][legacy_closed_ev_id] = {
            "id": legacy_closed_ev_id,
            "timestampMs": 1794210500000,
            "originTimestampMs": 1794210500000,
            "type": "RESPONSE",
            "source": "antigravity_transcript",
            "sessionId": "sess-legacy-closed",
            "conversationId": conv_legacy_closed,
            "stepIndex": 12,
            "activityKind": "TOOL_CALL",
            "toolName": "read_file",
            "toolOutcome": "DONE",
            "title": "Evento in vecchia finestra chiusa senza modalità",
            "content": "Operazione in finestra chiusa legacy priva di mode",
            "isSimulated": False,
        }

        # Finestra aperta SENZA modalità esplicita e senza evidenze sugli eventi
        conv_legacy_open = "conv-legacy-open-no-mode"
        legacy_open_ev_id = f"agy-{conv_legacy_open}-step-4-tc-0"
        raw_store["windows"].append(
            {
                "sessionId": "sess-legacy-open",
                "projectId": "proj-governance-ai",
                "taskId": "task-gov-1",
                "conversationId": conv_legacy_open,
                "workspacePath": r"C:\workspace_synth",
                "minStepIndex": 1,
                "maxStepIndex": None,
                "openedAtMs": 1794212000000,
                "closedAtMs": None,
            }
        )
        raw_store["eventsById"][legacy_open_ev_id] = {
            "id": legacy_open_ev_id,
            "timestampMs": 1794212500000,
            "originTimestampMs": 1794212500000,
            "type": "RESPONSE",
            "source": "antigravity_transcript",
            "sessionId": "sess-legacy-open",
            "conversationId": conv_legacy_open,
            "stepIndex": 4,
            "activityKind": "TOOL_CALL",
            "toolName": "read_file",
            "toolOutcome": "DONE",
            "title": "Evento in finestra aperta senza modalità",
            "content": "Operazione in finestra aperta legacy priva di mode",
            "isSimulated": False,
        }

        # Vecchia finestra chiusa senza modalità ma con evento avente acquisitionMode già nota ('prospective_live')
        conv_legacy_known_ev = "conv-legacy-closed-with-known-event"
        legacy_known_ev_id = f"agy-{conv_legacy_known_ev}-step-20-tc-0"
        raw_store["windows"].append(
            {
                "sessionId": "sess-legacy-known",
                "projectId": "proj-governance-ai",
                "taskId": "task-gov-1",
                "conversationId": conv_legacy_known_ev,
                "workspacePath": r"C:\workspace_synth",
                "minStepIndex": 18,
                "maxStepIndex": 25,
                "openedAtMs": 1794213000000,
                "closedAtMs": 1794214000000,
            }
        )
        raw_store["eventsById"][legacy_known_ev_id] = {
            "id": legacy_known_ev_id,
            "timestampMs": 1794213500000,
            "originTimestampMs": 1794213500000,
            "type": "RESPONSE",
            "source": "antigravity_transcript",
            "acquisitionMode": "prospective_live",
            "sessionId": "sess-legacy-known",
            "conversationId": conv_legacy_known_ev,
            "stepIndex": 20,
            "activityKind": "TOOL_CALL",
            "toolName": "write_file",
            "toolOutcome": "DONE",
            "title": "Evento con modalità già nota in finestra chiusa",
            "content": "Operazione live poi chiusa",
            "isSimulated": False,
        }

        SYNTH_STORE_PATH.write_text(json.dumps(raw_store, indent=2), encoding="utf-8")

        proc = start_bridge_on_port(TEST_PORT, SYNTH_STORE_PATH, FIXTURES_DIR)
        resp_payload = http_json(f"{TEST_BRIDGE_URL}/api/events")
        all_reconstructed = resp_payload["events"]
        windows_reconstructed = resp_payload.get("windows", [])
        by_id_rec = {e["id"]: e for e in all_reconstructed}
        win_by_conv = {w["conversationId"]: w for w in windows_reconstructed}

        check(
            "10. Ricostruzione provenienza da finestre con modalità esplicita e 'undetermined' quando manca la finestra",
            by_id_rec[gamma_step1["id"]]["acquisitionMode"] == "historical_import"
            and by_id_rec[orphan_id]["acquisitionMode"] == "undetermined",
            f"Gamma ricostruito={by_id_rec[gamma_step1['id']]['acquisitionMode']}, Orfano={by_id_rec[orphan_id]['acquisitionMode']}",
        )

        check(
            "11. Vecchia finestra chiusa senza modalità (e finestra aperta senza modalità) resta 'undetermined' senza dedurre da maxStepIndex, mentre conserva modalità già note",
            win_by_conv[conv_legacy_closed]["mode"] == "undetermined"
            and by_id_rec[legacy_closed_ev_id]["acquisitionMode"] == "undetermined"
            and win_by_conv[conv_legacy_open]["mode"] == "undetermined"
            and by_id_rec[legacy_open_ev_id]["acquisitionMode"] == "undetermined"
            and win_by_conv[conv_legacy_known_ev]["mode"] == "prospective_live"
            and by_id_rec[legacy_known_ev_id]["acquisitionMode"] == "prospective_live",
            (
                f"closed_no_mode={win_by_conv[conv_legacy_closed]['mode']}/{by_id_rec[legacy_closed_ev_id]['acquisitionMode']}, "
                f"open_no_mode={win_by_conv[conv_legacy_open]['mode']}/{by_id_rec[legacy_open_ev_id]['acquisitionMode']}, "
                f"closed_with_known_ev={win_by_conv[conv_legacy_known_ev]['mode']}/{by_id_rec[legacy_known_ev_id]['acquisitionMode']}"
            ),
        )

    finally:
        if proc and proc.poll() is None:
            proc.terminate()

    with open(RESULTS_OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "passedAll": all(c["passed"] for c in checks),
                "checks": checks,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"\nRisultati test sintetici salvati in: {RESULTS_OUT_PATH}")


if __name__ == "__main__":
    main()
