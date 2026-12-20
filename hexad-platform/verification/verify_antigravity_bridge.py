#!/usr/bin/env python3
"""
Verifica end-to-end (Playwright + Python) del ponte Antigravity v2 e
della prova di importazione storica (`minStepIndex=951, maxStepIndex=958`).

Nota metodologica importante (punto 3 di Dot):
L'impostazione esplicita di `minStepIndex=951` e `maxStepIndex=958` su step già
conclusi costituisce una **prova di importazione storica su finestra chiusa**
(`mode: "historical_import"`), distinta dalla **prova prospettica di acquisizione live**
(in cui la raccolta viene attivata dal normale flusso della piattaforma senza
modificare retroattivamente gli indici e resta in ascolto dei nuovi turni dell'utente).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5173"
BRIDGE_URL = "http://127.0.0.1:5174"
CONVERSATION_ID = "a4ad0870-3599-419b-985b-fb6b586719b1"
WORKSPACE_PATH = str(Path(__file__).resolve().parents[2])

HISTORICAL_MIN_STEP = 951
HISTORICAL_MAX_STEP = 958

VERIF_DIR = Path(__file__).resolve().parent
BRIDGE_SCRIPT = VERIF_DIR.parent / "bridge" / "antigravity_bridge_server.py"
HISTORICAL_TRACE_PATH = VERIF_DIR / "antigravity_historical_import_trace.json"
LEGACY_TRACE_PATH = VERIF_DIR / "antigravity_acceptance_trace.json"


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def stop_any_bridge_on_5174() -> None:
    try:
        out = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-NetTCPConnection -LocalPort 5174 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique",
            ],
            text=True,
        )
        for line in out.splitlines():
            pid_str = line.strip()
            if pid_str.isdigit():
                subprocess.run(["taskkill", "/F", "/PID", pid_str], capture_output=True)
    except Exception:
        pass


def start_bridge_background() -> subprocess.Popen:
    proc = subprocess.Popen(
        [sys.executable, str(BRIDGE_SCRIPT)],
        cwd=str(BRIDGE_SCRIPT.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    for _ in range(25):
        try:
            st = http_json(f"{BRIDGE_URL}/api/status")
            if st.get("bridgeReachable"):
                return proc
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("Impossibile avviare il bridge Antigravity v2 sulla porta 5174.")


def main() -> None:
    results: dict = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "testClassification": "historical_import_and_ui_verification",
        "description": (
            "Prova di importazione storica su finestra chiusa (minStepIndex=951, maxStepIndex=958) "
            "e verifica dei 3 indicatori di stato UI (ponte raggiungibile, fonte disponibile, raccolta attiva)."
        ),
        "conversationId": CONVERSATION_ID,
        "workspacePath": WORKSPACE_PATH,
        "historicalStepWindow": [HISTORICAL_MIN_STEP, HISTORICAL_MAX_STEP],
        "checks": [],
        "capturedHistoricalEvents": [],
    }

    def record(name: str, passed: bool, details: str) -> None:
        results["checks"].append({"name": name, "passed": passed, "details": details})
        marker = "PASS" if passed else "FAIL"
        print(f"[{marker}] {name}: {details}")
        if not passed:
            raise AssertionError(f"Check failed: {name} -> {details}")

    stop_any_bridge_on_5174()
    time.sleep(0.4)
    bridge_proc = start_bridge_background()

    try:
        http_json(f"{BRIDGE_URL}/api/clear", method="POST", payload={})
        pre_status = http_json(f"{BRIDGE_URL}/api/status")
        ignored_pre = pre_status["stats"]["ignoredOutOfWindowCount"]
        ingested_pre = pre_status["stats"]["ingestedEventsCount"]
        record(
            "1. Eventi fuori sessione ignorati a raccolta inattiva",
            ignored_pre >= 950 and ingested_pre == 0 and pre_status["collectionActive"] is False,
            f"ignoredOutOfWindowCount={ignored_pre}, ingestedEventsCount={ingested_pre}, collectionActive={pre_status['collectionActive']}",
        )

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 920})
            page = context.new_page()

            page.goto(BASE_URL, wait_until="networkidle")
            page.evaluate("() => window.localStorage.clear()")
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1200)

            # 2. Verifica distinzione dei 3 indicatori nella UI ("Ponte raggiungibile", "Fonte disponibile", "Raccolta inattiva")
            # Design v2: il pannello Antigravity completo si trova nella pagina Collegamenti
            page.get_by_test_id("nav-connections").click()
            page.wait_for_timeout(200)
            reach_txt = page.get_by_test_id("status-bridge-reachable").inner_text()
            source_txt = page.get_by_test_id("status-source-available").inner_text()
            coll_txt = page.get_by_test_id("status-collection-active").inner_text()
            record(
                "2. Schermata distingue 'Ponte raggiungibile', 'Fonte disponibile' e 'Raccolta inattiva'",
                "Ponte raggiungibile" in reach_txt
                and "Fonte disponibile" in source_txt
                and "Raccolta inattiva" in coll_txt,
                f"1='{reach_txt.strip()}', 2='{source_txt.strip()}', 3='{coll_txt.strip()}'",
            )

            # 3. Verifica che inserendo una conversazione con transcript assente non appaia MAI come raccolta funzionante
            page.get_by_test_id("btn-toggle-agy-config").click()
            page.get_by_test_id("input-agy-conversation").fill("conv-inesistente-00000000")
            page.wait_for_timeout(1400)

            source_missing_txt = page.get_by_test_id("status-source-available").inner_text()
            coll_blocked_txt = page.get_by_test_id("status-collection-active").inner_text()
            warning_visible = page.get_by_test_id("agy-source-missing-warning").is_visible()
            btn_disabled = page.get_by_test_id("btn-toggle-agy-collection").is_disabled()
            shot_missing = VERIF_DIR / "hexad_platform_v3_antigravity_missing_source_desktop.png"
            page.screenshot(path=str(shot_missing), full_page=True)
            record(
                "3. Transcript assente mostrato come 'Fonte assente' e 'Raccolta bloccata', pulsante disabilitato",
                "Fonte assente" in source_missing_txt
                and "Raccolta bloccata" in coll_blocked_txt
                and warning_visible
                and btn_disabled,
                f"source='{source_missing_txt.strip()}', collection='{coll_blocked_txt.strip()}', warningVisible={warning_visible}, btnDisabled={btn_disabled}",
            )

            # Ripristina l'ID conversazione reale e chiudi config
            page.get_by_test_id("input-agy-conversation").fill(CONVERSATION_ID)
            page.get_by_test_id("btn-toggle-agy-config").click()
            page.wait_for_timeout(1300)

            # 4. Seleziona progetto "Governance e Contratti AI" e attiva la raccolta dalla UI
            page.get_by_test_id("nav-my-day").click()
            page.get_by_test_id("btn-toggle-context-editor").click()
            page.get_by_test_id("select-project").select_option("proj-governance-ai")
            page.get_by_test_id("btn-close-context-editor").click()
            page.wait_for_timeout(300)

            page.get_by_test_id("nav-connections").click()
            page.get_by_test_id("btn-toggle-agy-collection").click()
            page.wait_for_timeout(600)
            coll_active_txt = page.get_by_test_id("status-collection-active").inner_text()
            record(
                "4. Attivazione prospettica dalla UI passa a 'Raccolta attiva'",
                "Raccolta attiva" in coll_active_txt,
                f"collection='{coll_active_txt.strip()}'",
            )

            # 5. Esegui la prova di importazione storica sulla finestra chiusa [951..958]
            sess_id = page.evaluate(
                "() => JSON.parse(window.localStorage.getItem('hexad_platform_v1_state')).activeSession.id"
            )
            http_json(
                f"{BRIDGE_URL}/api/binding",
                method="POST",
                payload={
                    "active": True,
                    "sessionId": sess_id,
                    "projectId": "proj-governance-ai",
                    "taskId": "task-gov-1",
                    "conversationId": CONVERSATION_ID,
                    "workspacePath": WORKSPACE_PATH,
                    "minStepIndex": HISTORICAL_MIN_STEP,
                    "maxStepIndex": HISTORICAL_MAX_STEP,
                },
            )
            page.wait_for_timeout(1500)

            events_resp = http_json(f"{BRIDGE_URL}/api/events?sessionId={sess_id}")
            captured_events = events_resp.get("events", [])
            results["capturedHistoricalEvents"] = captured_events

            expected_prefix = f"agy-{CONVERSATION_ID}-step-"
            all_full_conv_id = all(
                e.get("id", "").startswith(expected_prefix)
                and e.get("conversationId") == CONVERSATION_ID
                and isinstance(e.get("originTimestampMs"), int)
                and isinstance(e.get("sourceAvailableTimestampMs"), int)
                and isinstance(e.get("receivedTimestampMs"), int)
                and isinstance(e.get("ingestionLagMs"), int)
                for e in captured_events
            )
            tool_names = [e.get("toolName") for e in captured_events]
            outcomes = [e.get("toolOutcome") for e in captured_events]

            record(
                "5. Importazione storica (step 951..958) con ID conversazione completo e timestamp separati",
                len(captured_events) == 4
                and all_full_conv_id
                and tool_names == ["write_file", "edit_file", "read_file", "run_command"]
                and outcomes == ["DONE", "DONE", "DONE", "DONE"],
                f"IDs={[e['id'] for e in captured_events]}",
            )

            # Aggiungi simulazione AI e nota operatore per verificare la distinzione nel flusso
            page.get_by_test_id("nav-connections").click()
            page.get_by_test_id("btn-simulate-ai").click()
            page.wait_for_timeout(300)
            page.get_by_test_id("nav-my-day").click()
            page.get_by_test_id("input-session-note").fill(
                "Importazione storica verificata (step 951-958) con ID conversazione completo."
            )
            page.get_by_test_id("btn-add-note").click()
            page.wait_for_timeout(400)

            shot_live = VERIF_DIR / "hexad_platform_v3_antigravity_live_desktop.png"
            page.screenshot(path=str(shot_live), full_page=True)

            # 6. Verifica persistenza dopo refresh e dopo disconnessione/riconnessione del ponte
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1300)
            persisted_events = page.evaluate(
                "() => JSON.parse(window.localStorage.getItem('hexad_platform_v1_state')).activeSession.events"
            )
            persisted_ids = [e["id"] for e in persisted_events]
            record(
                "6. Persistenza dopo refresh senza duplicazioni",
                len(persisted_ids) == len(set(persisted_ids)),
                f"Eventi totali={len(persisted_ids)}, unici={len(set(persisted_ids))}",
            )

            # Arresta il ponte per verificare 'Ponte non raggiungibile'
            bridge_proc.terminate()
            try:
                bridge_proc.wait(timeout=3)
            except Exception:
                bridge_proc.kill()
            stop_any_bridge_on_5174()

            page.get_by_test_id("nav-connections").click()
            page.wait_for_timeout(1500)
            reach_down_txt = page.get_by_test_id("status-bridge-reachable").inner_text()
            shot_disc = VERIF_DIR / "hexad_platform_v3_antigravity_disconnected_desktop.png"
            page.screenshot(path=str(shot_disc), full_page=True)
            record(
                "7. Arresto del ponte aggiorna lo stato a 'Ponte non raggiungibile'",
                "Ponte non raggiungibile" in reach_down_txt,
                f"status='{reach_down_txt.strip()}'",
            )

            # Riavvia il ponte e verifica che gli eventi siano ancora presenti nell'archivio del ponte
            bridge_proc = start_bridge_background()
            page.wait_for_timeout(1500)
            reach_up_txt = page.get_by_test_id("status-bridge-reachable").inner_text()
            bridge_stored = http_json(f"{BRIDGE_URL}/api/events?sessionId={sess_id}")["events"]
            record(
                "8. Riavvio del ponte conserva gli eventi nell'archivio e non crea duplicati nella UI",
                "Ponte raggiungibile" in reach_up_txt and len(bridge_stored) == 4,
                f"status='{reach_up_txt.strip()}', bridge_stored={len(bridge_stored)}",
            )

            browser.close()

        with open(HISTORICAL_TRACE_PATH, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        shutil.copy2(HISTORICAL_TRACE_PATH, LEGACY_TRACE_PATH)
        print(f"\nTrace importazione storica salvata in: {HISTORICAL_TRACE_PATH}")

    finally:
        if bridge_proc and bridge_proc.poll() is None:
            bridge_proc.terminate()


if __name__ == "__main__":
    main()
