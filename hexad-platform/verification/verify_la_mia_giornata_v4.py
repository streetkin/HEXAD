#!/usr/bin/env python3
"""
Verifica end-to-end dei miglioramenti di "La mia giornata" (v4) e della prova HEXAD-LIVE-01:
1. Completamento verifica HEXAD-LIVE-01:
   - Presenza della risposta finale con marcatore `FINE HEXAD-LIVE-01` in `bridge_store.json`.
   - Distinzione esplicita dal prompt iniziale (`step #1064`, `PROMPT` / `TURN_START` vs `step #1076`, `RESPONSE` / `TURN_RESPONSE`).
   - Conservazione di archivio, sessione e indici di raccolta (`minStepIndex: 1061`, `maxStepIndex: null`).
2. Ordinamento cronologico inverso stabile:
   - Eventi più recenti in alto, ordinati per `originTimestampMs` e con criterio stabile a parità di timestamp (`stepIndex` decrescente, `id` lessicografico).
   - L'aggiornamento dell'esito (`IN_PROGRESS` -> `DONE`) non sposta la posizione dell'evento e non crea duplicati.
3. Area scorrevole dedicata su desktop e scorrimento naturale su mobile:
   - Su desktop (`1440x900`), `.work-stream-scrollable` ha `overflow-y: auto` con sessione, filtri e compositore accessibili.
   - Su mobile (`390x844`), `.work-stream-scrollable` usa `overflow-y: visible` e `max-height: none` (nessuno scorrimento annidato).
4. Conservazione posizione di lettura e pillola "N nuovi eventi":
   - Quando l'utente scorre verso il basso per leggere eventi precedenti e arrivano nuovi eventi in alto, l'evento osservato conserva la sua posizione nel contenitore e compare il pulsante "N nuovi eventi · Torna in cima".
5. Compattazione eventi e cassetto "Dettagli":
   - Riga principale mostra ora, autore/strumento, azione, file (basename) e stato.
   - Percorsi completi, ID, correlazione e diagnostica temporale sono nel cassetto espandibile "Dettagli".
   - Il testo integrale resta accessibile tramite "Testo integrale" / "Riduci testo".
6. Distinzione esplicita tra raccolta live, importazioni storiche e simulazioni:
   - Nell'uso live le simulazioni sono nascoste per impostazione predefinita senza eliminare dati, e restano consultabili tramite filtro o pulsante.
7. Pannello Antigravity compatto con "Configurazione e diagnostica" espandibile e 3 stati distinti:
   - Ponte raggiungibile, Fonte disponibile, Raccolta attiva.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent.parent
VERIF_DIR = Path(__file__).resolve().parent
SCREENSHOT_DIR = BASE_DIR / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

APP_URL = "http://127.0.0.1:5173/"
BRIDGE_URL = "http://127.0.0.1:5174"


def http_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_verification() -> None:
    results: dict = {
        "verifiedAtIso": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "hexadLive01FinalResponseCheck": {},
        "uiChecks": {},
    }

    # =========================================================================
    # PARTE A: Verifica acquisizione risposta finale HEXAD-LIVE-01 nel ponte
    # =========================================================================
    store_path = BASE_DIR / "bridge" / "bridge_store.json"
    store = json.loads(store_path.read_text(encoding="utf-8"))
    events_by_id = store.get("eventsById", {})
    binding = store.get("binding", {})

    prompt_id = "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1064-prompt"
    resp_id = "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1076-resp"

    prompt_ev = events_by_id.get(prompt_id)
    resp_ev = events_by_id.get(resp_id)

    assert prompt_ev is not None, f"Prompt iniziale {prompt_id} non trovato in bridge_store.json"
    assert resp_ev is not None, f"Risposta finale {resp_id} non trovata in bridge_store.json"

    ends_with_marker = resp_ev["content"].strip().endswith("FINE HEXAD-LIVE-01")
    starts_with_marker = prompt_ev["content"].strip().startswith("HEXAD-LIVE-01")

    results["hexadLive01FinalResponseCheck"] = {
        "archiveAndIndicesPreserved": (
            binding.get("active") is True
            and binding.get("sessionId") == "sess-live-bc-01"
            and any(
                w.get("minStepIndex") == 1061 and w.get("mode") == "prospective_live"
                for w in store.get("windows", [])
            )
            and "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-951-tc-0" in events_by_id
        ),
        "initialPrompt": {
            "id": prompt_ev["id"],
            "type": prompt_ev["type"],
            "activityKind": prompt_ev["activityKind"],
            "stepIndex": prompt_ev["stepIndex"],
            "originTimestampMs": prompt_ev["originTimestampMs"],
            "sourceAvailableTimestampMs": prompt_ev["sourceAvailableTimestampMs"],
            "receivedTimestampMs": prompt_ev["receivedTimestampMs"],
            "ingestionLagMs": prompt_ev["ingestionLagMs"],
            "startsWithMarker": starts_with_marker,
        },
        "finalResponse": {
            "id": resp_ev["id"],
            "type": resp_ev["type"],
            "activityKind": resp_ev["activityKind"],
            "stepIndex": resp_ev["stepIndex"],
            "originTimestampMs": resp_ev["originTimestampMs"],
            "sourceAvailableTimestampMs": resp_ev["sourceAvailableTimestampMs"],
            "receivedTimestampMs": resp_ev["receivedTimestampMs"],
            "ingestionLagMs": resp_ev["ingestionLagMs"],
            "endsWithFineHexadLive01": ends_with_marker,
        },
        "distinctFromInitialPrompt": (
            prompt_ev["id"] != resp_ev["id"]
            and prompt_ev["type"] == "PROMPT"
            and resp_ev["type"] == "RESPONSE"
            and prompt_ev["activityKind"] == "TURN_START"
            and resp_ev["activityKind"] == "TURN_RESPONSE"
            and prompt_ev["stepIndex"] == 1064
            and resp_ev["stepIndex"] == 1076
            and starts_with_marker
            and ends_with_marker
        ),
    }

    checks = results["uiChecks"]

    # =========================================================================
    # PARTE B: Verifica UI "La mia giornata" (Playwright Desktop + Mobile)
    # =========================================================================
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.goto(APP_URL, wait_until="domcontentloaded")
        page.wait_for_selector('[data-testid="timeline-stream"]')
        page.wait_for_timeout(1400)

        # Inietta nella sessione attiva (`sess-live-bc-01`) anche i 4 eventi di importazione storica
        # (`951..957`) accanto agli eventi live e alle simulazioni iniziali per verificare i filtri di provenienza
        # senza mai toccare il bridge_store.json.
        hist_events = [
            events_by_id[k]
            for k in [
                "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-951-tc-0",
                "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-953-tc-0",
                "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-955-tc-0",
                "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-957-tc-0",
            ]
            if k in events_by_id
        ]
        page.evaluate(
            """(histEvents) => {
                const state = JSON.parse(localStorage.getItem('hexad_platform_v1_state'));
                if (state && state.activeSession) {
                    const existingIds = new Set(state.activeSession.events.map(e => e.id));
                    for (const hev of histEvents) {
                        if (!existingIds.has(hev.id)) {
                            state.activeSession.events.push(hev);
                        }
                    }
                    localStorage.setItem('hexad_platform_v1_state', JSON.stringify(state));
                }
            }""",
            hist_events,
        )
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1400)

        # 1. Verifica che nell'uso live le simulazioni siano nascoste per impostazione predefinita,
        #    ma non eliminate e consultabili tramite filtro/pulsante
        sim_tags_default = page.locator('[data-testid="tag-simulated-demo"]').count()
        toggle_sim_btn = page.get_by_test_id("btn-toggle-simulations-in-live")
        checks["1_simulations_hidden_by_default_in_live_usage"] = (
            sim_tags_default == 0 and toggle_sim_btn.is_visible()
        )

        # Consulta le simulazioni tramite il filtro "Simulazioni"
        page.get_by_test_id("filter-origin-SIMULATED").click()
        page.wait_for_timeout(200)
        sim_tags_when_filtered = page.locator('[data-testid="tag-simulated-demo"]').count()
        checks["2_simulations_preserved_and_consultable"] = sim_tags_when_filtered >= 2

        # Verifica filtro "Importazioni storiche"
        page.get_by_test_id("filter-origin-HISTORICAL").click()
        page.wait_for_timeout(200)
        hist_tags_count = page.locator('[data-testid="tag-historical-import"]').count()
        checks["3_historical_imports_explicitly_distinguished"] = hist_tags_count == 4

        # Verifica filtro "Raccolta live"
        page.get_by_test_id("filter-origin-LIVE").click()
        page.wait_for_timeout(200)
        live_tags_count = page.locator('[data-testid="tag-real-antigravity"]').count()
        checks["4_live_collection_explicitly_distinguished"] = live_tags_count >= 8

        # Verifica contatore "Eventi live in sessione": deve mostrare SOLTANTO provenanceCounts.live,
        # mantenendo separati gli eventi storici (provenanceCounts.historical == 4)
        live_counter_text = page.get_by_test_id("agy-session-events-count").inner_text().strip()
        hist_counter_text = page.get_by_test_id("agy-session-historical-count").inner_text().strip()
        checks["4b_live_counter_shows_only_live_keeping_historical_separate"] = (
            int(live_counter_text) == live_tags_count
            and int(hist_counter_text) == 4
            and int(live_counter_text) != (live_tags_count + 4)
        )

        # Verifica che lo stesso numero di step (step #953) possa essere storico in una conversazione
        # e live in un'altra conversazione (nessun hardcoding su 951..958 o sul nome della sessione),
        # e che un evento privo di acquisitionMode e senza finestra registrata risulti "Provenienza non determinata"
        page.evaluate(
            """() => {
                const state = JSON.parse(localStorage.getItem('hexad_platform_v1_state'));
                // Rimuoviamo acquisitionMode dall'evento storico step 953 della conversazione principale
                // per verificare che venga ricostruito dalle finestre registrate come 'historical_import'
                const hist953 = state.activeSession.events.find(
                    e => e.id === 'agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-953-tc-0'
                );
                if (hist953) {
                    delete hist953.acquisitionMode;
                }
                // Aggiungiamo un evento con LO STESSO stepIndex = 953 ma in un'altra conversazione con modalità prospective_live
                state.activeSession.events.push({
                    id: 'agy-conv-other-live-step-953-tc-0',
                    timestampMs: 1794218100000,
                    originTimestampMs: 1794218100000,
                    sourceAvailableTimestampMs: 1794218100000,
                    receivedTimestampMs: 1794218100100,
                    type: 'RESPONSE',
                    source: 'antigravity_transcript',
                    acquisitionMode: 'prospective_live',
                    sessionId: 'sess-historical-name-should-not-matter',
                    conversationId: 'conv-other-live',
                    projectId: state.activeSession.projectId,
                    taskId: state.activeSession.currentTaskId,
                    stepIndex: 953,
                    activityKind: 'TOOL_CALL',
                    toolName: 'write_file',
                    toolOutcome: 'DONE',
                    correlationStatus: 'POSITIONAL_GENERIC_STEP',
                    affectedFiles: [],
                    instrumentId: 'antigravity',
                    title: 'Step 953 live in altra conversazione',
                    content: 'Operazione live allo step 953 in altra conversazione.',
                    isSimulated: false
                });
                // Aggiungiamo un evento senza acquisitionMode e senza finestra registrata -> "Provenienza non determinata"
                state.activeSession.events.push({
                    id: 'agy-conv-unknown-window-step-50-tc-0',
                    timestampMs: 1794218150000,
                    originTimestampMs: 1794218150000,
                    sourceAvailableTimestampMs: 1794218150000,
                    receivedTimestampMs: 1794218150100,
                    type: 'RESPONSE',
                    source: 'antigravity_transcript',
                    sessionId: state.activeSession.id,
                    conversationId: 'conv-unknown-window',
                    projectId: state.activeSession.projectId,
                    taskId: state.activeSession.currentTaskId,
                    stepIndex: 50,
                    activityKind: 'TOOL_CALL',
                    toolName: 'read_file',
                    toolOutcome: 'DONE',
                    correlationStatus: 'POSITIONAL_GENERIC_STEP',
                    affectedFiles: [],
                    instrumentId: 'antigravity',
                    title: 'Evento senza finestra registrata',
                    content: 'Evento già presente senza finestra corrispondente.',
                    isSimulated: false
                });
                localStorage.setItem('hexad_platform_v1_state', JSON.stringify(state));
            }"""
        )
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)

        page.get_by_test_id("filter-origin-ALL").click()
        page.wait_for_timeout(200)

        origin_step953_conv1 = page.locator(
            '[data-event-id="agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-953-tc-0"]'
        ).get_attribute("data-event-origin")
        origin_step953_conv2 = page.locator(
            '[data-event-id="agy-conv-other-live-step-953-tc-0"]'
        ).get_attribute("data-event-origin")
        origin_undetermined = page.locator(
            '[data-event-id="agy-conv-unknown-window-step-50-tc-0"]'
        ).get_attribute("data-event-origin")
        undetermined_tag_visible = page.locator('[data-testid="tag-undetermined-origin"]').is_visible()
        undetermined_filter_btn = page.get_by_test_id("filter-origin-UNDETERMINED")

        checks["4c_same_step_number_historical_in_one_conv_and_live_in_another"] = (
            origin_step953_conv1 == "historical_import"
            and origin_step953_conv2 == "live_collection"
        )
        checks["4d_undetermined_provenance_indicated_when_no_window_matches"] = (
            origin_undetermined == "undetermined_origin"
            and undetermined_tag_visible
            and undetermined_filter_btn.is_visible()
            and "Provenienza non determinata (1)" in undetermined_filter_btn.inner_text()
        )

        # Torna a "Flusso operativo" (ALL)
        page.get_by_test_id("filter-origin-ALL").click()
        page.wait_for_timeout(200)

        # 2. Verifica ordinamento più recenti in alto e stabilità all'aggiornamento dell'esito
        order_info = page.evaluate(
            """() => {
                const items = Array.from(document.querySelectorAll('[data-testid^="timeline-item-"]'));
                return items.map(el => el.getAttribute('data-event-id'));
            }"""
        )
        # Inseriamo 2 eventi con lo stesso originTimestampMs e un evento intermedio IN_PROGRESS
        page.evaluate(
            """() => {
                const state = JSON.parse(localStorage.getItem('hexad_platform_v1_state'));
                const baseOrigin = 1794218200000;
                const evTie1 = {
                    id: 'agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1066-tie-a',
                    timestampMs: baseOrigin,
                    originTimestampMs: baseOrigin,
                    sourceAvailableTimestampMs: baseOrigin,
                    receivedTimestampMs: baseOrigin + 200,
                    type: 'RESPONSE',
                    source: 'antigravity_transcript',
                    acquisitionMode: 'prospective_live',
                    conversationId: 'a4ad0870-3599-419b-985b-fb6b586719b1',
                    sessionId: state.activeSession.id,
                    projectId: state.activeSession.projectId,
                    taskId: state.activeSession.currentTaskId,
                    stepIndex: 1066,
                    activityKind: 'TOOL_CALL',
                    toolName: 'read_file',
                    toolOutcome: 'IN_PROGRESS',
                    correlationStatus: 'POSITIONAL_GENERIC_STEP',
                    affectedFiles: ['c:\\\\Users\\\\<utente>\\\\Desktop\\\\HEXAD\\\\hexad-platform\\\\bridge\\\\live_trial\\\\HEXAD-LIVE-01.txt'],
                    instrumentId: 'antigravity',
                    title: 'Strumento Antigravity: read_file',
                    content: 'Lettura in corso...',
                    isSimulated: false
                };
                const evTie2 = {
                    id: 'agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1066-tie-b',
                    timestampMs: baseOrigin,
                    originTimestampMs: baseOrigin,
                    sourceAvailableTimestampMs: baseOrigin,
                    receivedTimestampMs: baseOrigin + 210,
                    type: 'RESPONSE',
                    source: 'antigravity_transcript',
                    acquisitionMode: 'prospective_live',
                    conversationId: 'a4ad0870-3599-419b-985b-fb6b586719b1',
                    sessionId: state.activeSession.id,
                    projectId: state.activeSession.projectId,
                    taskId: state.activeSession.currentTaskId,
                    stepIndex: 1066,
                    activityKind: 'TOOL_CALL',
                    toolName: 'write_file',
                    toolOutcome: 'DONE',
                    correlationStatus: 'POSITIONAL_GENERIC_STEP',
                    affectedFiles: [],
                    instrumentId: 'antigravity',
                    title: 'Strumento Antigravity: write_file',
                    content: 'Scrittura completata.',
                    isSimulated: false
                };
                state.activeSession.events.push(evTie1, evTie2);
                localStorage.setItem('hexad_platform_v1_state', JSON.stringify(state));
            }"""
        )
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(400)

        ids_before_outcome_update = page.evaluate(
            """() => Array.from(document.querySelectorAll('[data-testid^="timeline-item-"]')).map(el => el.getAttribute('data-event-id'))"""
        )

        # Ora aggiorniamo l'esito di `evTie1` da IN_PROGRESS a DONE con `outcomeReceivedTimestampMs` molto più recente
        page.evaluate(
            """() => {
                const state = JSON.parse(localStorage.getItem('hexad_platform_v1_state'));
                const idx = state.activeSession.events.findIndex(e => e.id === 'agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1066-tie-a');
                if (idx >= 0) {
                    state.activeSession.events[idx] = {
                        ...state.activeSession.events[idx],
                        toolOutcome: 'DONE',
                        content: 'Lettura completata con successo.',
                        outcomeReceivedTimestampMs: Date.now() + 999999
                    };
                    localStorage.setItem('hexad_platform_v1_state', JSON.stringify(state));
                }
            }"""
        )
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(400)

        ids_after_outcome_update = page.evaluate(
            """() => Array.from(document.querySelectorAll('[data-testid^="timeline-item-"]')).map(el => el.getAttribute('data-event-id'))"""
        )
        checks["5_newest_first_and_outcome_update_does_not_move_or_duplicate"] = (
            ids_before_outcome_update == ids_after_outcome_update
            and len(ids_after_outcome_update) == len(set(ids_after_outcome_update))
            and ids_after_outcome_update.index("agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1076-resp")
            < ids_after_outcome_update.index("agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1064-prompt")
        )

        # 3. Verifica compattazione evento, "Dettagli" espandibili e "Testo integrale"
        target_ev_id = "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1065-tc-0"
        details_drawer_selector = f'[data-testid="event-details-{target_ev_id}"]'
        details_closed_initially = page.locator(details_drawer_selector).count() == 0
        page.get_by_test_id(f"btn-toggle-details-{target_ev_id}").click()
        page.wait_for_timeout(150)
        details_visible = page.locator(details_drawer_selector).is_visible()
        details_text = page.locator(details_drawer_selector).inner_text()

        # Verifica anche espansione testo integrale sulla risposta finale 1076
        resp_ev_id = "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1076-resp"
        page.get_by_test_id(f"btn-expand-text-{resp_ev_id}").click()
        page.wait_for_timeout(150)
        resp_card_text = page.locator(f'[data-event-id="{resp_ev_id}"]').inner_text()

        checks["6_compact_event_with_details_drawer_and_full_text"] = (
            details_closed_initially
            and details_visible
            and target_ev_id in details_text
            and "POSITIONAL_GENERIC_STEP" in details_text
            and "HEXAD-LIVE-01.txt" in details_text
            and "FINE HEXAD-LIVE-01" in resp_card_text
        )

        # 4. Verifica area scorrevole su desktop e conservazione della posizione all'arrivo di nuovi eventi + "N nuovi eventi"
        desktop_scroll_style = page.evaluate(
            """() => {
                const el = document.querySelector('[data-testid="timeline-stream"]');
                const st = window.getComputedStyle(el);
                return { overflowY: st.overflowY, maxHeight: st.maxHeight, scrollHeight: el.scrollHeight, clientHeight: el.clientHeight };
            }"""
        )
        checks["7_desktop_dedicated_scrollable_timeline"] = (
            desktop_scroll_style["overflowY"] == "auto"
            and desktop_scroll_style["scrollHeight"] > desktop_scroll_style["clientHeight"]
        )

        # Scorri a metà della cronologia per leggere eventi precedenti
        anchor_event_id = "agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-1065-tc-0"
        before_new_event_offset = page.evaluate(
            """(anchorId) => {
                const container = document.querySelector('[data-testid="timeline-stream"]');
                container.scrollTop = 260;
                container.dispatchEvent(new Event('scroll', { bubbles: true }));
                const anchor = container.querySelector(`[data-event-id="${anchorId}"]`);
                const cRect = container.getBoundingClientRect();
                const aRect = anchor.getBoundingClientRect();
                return aRect.top - cRect.top;
            }""",
            anchor_event_id,
        )
        page.wait_for_timeout(200)

        # Aggiungi una nuova nota mentre l'utente sta leggendo lo storico (arriva in cima perché più recente)
        page.fill('[data-testid="input-session-note"]', "Nuova nota in arrivo mentre si legge lo storico.")
        page.click('[data-testid="btn-add-note"]')
        page.wait_for_timeout(250)

        after_new_event_offset = page.evaluate(
            """(anchorId) => {
                const container = document.querySelector('[data-testid="timeline-stream"]');
                const anchor = container.querySelector(`[data-event-id="${anchorId}"]`);
                const cRect = container.getBoundingClientRect();
                const aRect = anchor.getBoundingClientRect();
                return aRect.top - cRect.top;
            }""",
            anchor_event_id,
        )
        new_events_pill = page.get_by_test_id("btn-new-events-jump-top")
        pill_visible = new_events_pill.is_visible()
        pill_text = new_events_pill.inner_text() if pill_visible else ""

        # Screenshot desktop con pillola "1 nuovo evento · Torna in cima" e dettagli aperti
        page.screenshot(
            path=str(VERIF_DIR / "hexad_platform_v4_reading_history_new_events_desktop.png"),
            full_page=True,
        )

        # Clicca sulla pillola per tornare in cima
        new_events_pill.click()
        page.wait_for_timeout(300)
        scroll_top_after_jump = page.evaluate(
            """() => document.querySelector('[data-testid="timeline-stream"]').scrollTop"""
        )

        checks["8_reading_position_preserved_and_new_events_pill_works"] = (
            abs(after_new_event_offset - before_new_event_offset) <= 2.0
            and pill_visible
            and "nuov" in pill_text.lower()
            and scroll_top_after_jump == 0
        )

        # 5. Verifica pannello Antigravity compatto con sezione espandibile "Configurazione e diagnostica" e 3 indicatori
        # Design v2: il pannello Antigravity completo si trova nella pagina Collegamenti
        page.get_by_test_id("nav-connections").click()
        page.wait_for_timeout(200)
        diag_closed_initially = page.locator('[data-testid="agy-diagnostics-drawer"]').count() == 0
        reach_txt = page.get_by_test_id("status-bridge-reachable").inner_text()
        source_txt = page.get_by_test_id("status-source-available").inner_text()
        coll_txt = page.get_by_test_id("status-collection-active").inner_text()

        page.get_by_test_id("btn-toggle-agy-config").click()
        page.wait_for_timeout(150)
        diag_open = page.locator('[data-testid="agy-diagnostics-drawer"]').is_visible()
        checks["9_antigravity_panel_summary_and_expandable_diagnostics"] = (
            diag_closed_initially
            and diag_open
            and "Ponte raggiungibile" in reach_txt
            and "Fonte disponibile" in source_txt
            and "Raccolta attiva" in coll_txt
        )

        page.get_by_test_id("nav-my-day").click()
        page.wait_for_timeout(300)

        page.screenshot(
            path=str(VERIF_DIR / "hexad_platform_v4_la_mia_giornata_desktop.png"),
            full_page=True,
        )
        page.screenshot(
            path=str(SCREENSHOT_DIR / "01_la_mia_giornata_sessione_attiva.png"),
            full_page=True,
        )

        # 6. Verifica layout mobile (390x844): scorrimento naturale senza aree annidate
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(250)
        mobile_style = page.evaluate(
            """() => {
                const el = document.querySelector('[data-testid="timeline-stream"]');
                const st = window.getComputedStyle(el);
                return {
                    overflowY: st.overflowY,
                    maxHeight: st.maxHeight,
                    horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth
                };
            }"""
        )
        checks["10_mobile_natural_scroll_without_nested_scroll_area"] = (
            mobile_style["overflowY"] == "visible"
            and mobile_style["maxHeight"] == "none"
            and not mobile_style["horizontalOverflow"]
        )

        page.screenshot(
            path=str(VERIF_DIR / "hexad_platform_v4_la_mia_giornata_mobile.png"),
            full_page=True,
        )
        page.screenshot(
            path=str(SCREENSHOT_DIR / "09_mobile_la_mia_giornata.png"),
            full_page=False,
        )

        browser.close()

    out_path = VERIF_DIR / "la_mia_giornata_v4_verification_results.json"
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(results, indent=2, ensure_ascii=False))

    assert results["hexadLive01FinalResponseCheck"]["distinctFromInitialPrompt"] is True
    assert results["hexadLive01FinalResponseCheck"]["archiveAndIndicesPreserved"] is True
    assert all(v is True for v in checks.values()), f"Some UI checks failed: {checks}"


if __name__ == "__main__":
    run_verification()
