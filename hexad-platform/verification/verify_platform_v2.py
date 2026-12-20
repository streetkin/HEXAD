import json
import os
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = str(Path(__file__).resolve().parents[1])
SCREENSHOT_DIR = os.path.join(BASE_DIR, "screenshots")
VERIFICATION_DIR = os.path.join(BASE_DIR, "verification")
os.makedirs(SCREENSHOT_DIR, exist_ok=True)
os.makedirs(VERIFICATION_DIR, exist_ok=True)

URL = "http://127.0.0.1:5173/"


def parse_clock(clock_str: str) -> int:
    parts = [int(p) for p in clock_str.strip().split(":")]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def run_verification():
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.goto(URL, wait_until="networkidle")
        page.wait_for_selector('[data-testid="session-status-badge"]')

        # =========================================================================
        # TEST 1: Attribuzione dei tempi ai progetti (60 min su A, 30 min su B)
        # =========================================================================
        page.evaluate(
            """() => {
                const now = Date.now();
                const startA = now - 90 * 60 * 1000;
                const switchToB = now - 30 * 60 * 1000;
                const state = JSON.parse(localStorage.getItem('hexad_platform_v1_state'));
                state.archivedSessions = [];
                state.activeSession = {
                    id: 'sess-multi-ab',
                    title: 'Sessione multi-progetto A e B',
                    projectId: 'proj-governance-ai',
                    currentTaskId: 'task-gov-1',
                    ownerName: 'Marco Valeri',
                    status: 'ACTIVE',
                    declaredStartMs: startA,
                    declaredEndMs: null,
                    segments: [
                        {
                            id: 'seg-a-60',
                            kind: 'ACTIVE',
                            projectId: 'proj-business-call',
                            taskId: 'task-bc-1',
                            startMs: startA,
                            endMs: switchToB
                        },
                        {
                            id: 'seg-b-30',
                            kind: 'ACTIVE',
                            projectId: 'proj-governance-ai',
                            taskId: 'task-gov-1',
                            startMs: switchToB,
                            endMs: null
                        }
                    ],
                    events: [
                        {
                            id: 'ev-a',
                            timestampMs: startA,
                            type: 'SESSION_STATE',
                            projectId: 'proj-business-call',
                            taskId: 'task-bc-1',
                            title: 'Sessione avviata',
                            content: 'Avvio su Business Call.',
                            isSimulated: false
                        },
                        {
                            id: 'ev-b',
                            timestampMs: switchToB,
                            type: 'SESSION_STATE',
                            projectId: 'proj-governance-ai',
                            taskId: 'task-gov-1',
                            title: 'Cambio progetto',
                            content: 'Passaggio a Governance e Contratti AI.',
                            isSimulated: false
                        }
                    ],
                    draftHandover: {
                        activitiesCompleted: '',
                        resultsAchieved: '',
                        openIssues: '',
                        nextSteps: ''
                    },
                    hasDraftEdits: false,
                    isClosingDraft: false,
                    finalHandover: null
                };
                localStorage.setItem('hexad_platform_v1_state', JSON.stringify(state));
            }"""
        )
        page.reload(wait_until="networkidle")

        # Check Report BEFORE closing
        page.click('[data-testid="nav-reports"]')
        rep_a_before = page.inner_text('[data-testid="report-active-proj-business-call"]').strip()
        rep_b_before = page.inner_text('[data-testid="report-active-proj-governance-ai"]').strip()
        results["case1_before_close_projA_60m"] = rep_a_before == "1h"
        results["case1_before_close_projB_30m"] = rep_b_before == "30 min"

        # Check Progetti linked sessions for both A and B
        page.click('[data-testid="nav-projects"]')
        page.click('[data-testid="project-card-proj-business-call"]')
        proj_a_sessions = page.inner_text('[data-testid="project-linked-sessions"]')
        page.click('[data-testid="project-card-proj-governance-ai"]')
        proj_b_sessions = page.inner_text('[data-testid="project-linked-sessions"]')
        results["case1_linked_in_both_projects"] = (
            "Sessione multi-progetto A e B" in proj_a_sessions
            and "1h" in proj_a_sessions
            and "Sessione multi-progetto A e B" in proj_b_sessions
            and "30 min" in proj_b_sessions
            and "Vai alla sessione" in proj_b_sessions
        )

        # Check Sessioni filter for both A and B + "Dalle [ora]" + "Vai alla sessione"
        page.click('[data-testid="nav-sessions"]')
        page.click('[data-testid="filter-sessions-proj-business-call"]')
        sess_filter_a = page.inner_text('[data-testid="sessions-list"]')
        page.click('[data-testid="filter-sessions-proj-governance-ai"]')
        sess_filter_b = page.inner_text('[data-testid="sessions-list"]')
        results["case1_filter_matches_both_projects"] = (
            "Sessione multi-progetto A e B" in sess_filter_a
            and "Sessione multi-progetto A e B" in sess_filter_b
            and "Dalle " in sess_filter_a
            and "(in corso)" not in sess_filter_a
            and "Vai alla sessione" in sess_filter_a
        )
        page.click('[data-testid="filter-sessions-ALL"]')

        # Close the multi-project session and verify Report AFTER close & AFTER reload
        page.click('[data-testid="nav-my-day"]')
        page.click('[data-testid="btn-end-session"]')
        page.wait_for_selector('[data-testid="handover-drawer"]')
        ho_act_multi = page.input_value("#ho-activities")
        results["case1_handover_lists_both_projects_with_times"] = (
            "Business Call — 1h" in ho_act_multi
            and "Governance e Contratti AI — 30 min" in ho_act_multi
        )
        page.click('[data-testid="btn-confirm-close-session"]')
        page.wait_for_selector('[data-testid="modal-session-readonly"]')
        page.click('[data-testid="btn-close-session-modal"]')

        page.click('[data-testid="nav-reports"]')
        rep_a_after_close = page.inner_text('[data-testid="report-active-proj-business-call"]').strip()
        rep_b_after_close = page.inner_text('[data-testid="report-active-proj-governance-ai"]').strip()
        results["case1_after_close_projA_60m"] = rep_a_after_close == "1h"
        results["case1_after_close_projB_30m"] = rep_b_after_close == "30 min"

        page.reload(wait_until="networkidle")
        page.click('[data-testid="nav-reports"]')
        rep_a_after_reload = page.inner_text('[data-testid="report-active-proj-business-call"]').strip()
        rep_b_after_reload = page.inner_text('[data-testid="report-active-proj-governance-ai"]').strip()
        results["case1_after_reload_projA_60m"] = rep_a_after_reload == "1h"
        results["case1_after_reload_projB_30m"] = rep_b_after_reload == "30 min"

        # =========================================================================
        # TEST 2 & 3: Consegne fondate sui dati + Persistenza della bozza
        # =========================================================================
        page.click('[data-testid="nav-my-day"]')
        # Start a brand new session with zero notes, zero docs, zero AI events
        page.click('[data-testid="btn-start-session"]')
        page.click('[data-testid="btn-end-session"]')
        page.wait_for_selector('[data-testid="handover-drawer"]')

        empty_results = page.input_value("#ho-results")
        empty_issues = page.input_value("#ho-issues")
        empty_next = page.input_value("#ho-next")
        results_placeholder = page.get_attribute("#ho-results", "placeholder") or ""
        issues_placeholder = page.get_attribute("#ho-issues", "placeholder") or ""
        next_placeholder = page.get_attribute("#ho-next", "placeholder") or ""

        results["case2_no_canned_results_when_empty"] = empty_results == ""
        results["case2_no_canned_issues_when_empty"] = empty_issues == ""
        results["case2_no_canned_next_steps_when_empty"] = empty_next == ""
        results["case2_placeholders_present"] = (
            len(results_placeholder) > 10
            and len(issues_placeholder) > 10
            and len(next_placeholder) > 10
        )

        # Close draft without editing, add a real note + simulated AI event, reopen draft
        page.click('[data-testid="btn-cancel-close-draft"]')
        page.fill('[data-testid="input-session-note"]', "Nota reale inserita per verifica consegna.")
        page.click('[data-testid="btn-add-note"]')
        # Design v2: "Simula attività AI" si trova nella pagina Collegamenti
        page.click('[data-testid="nav-connections"]')
        page.click('[data-testid="btn-simulate-ai"]')
        time.sleep(0.2)
        page.click('[data-testid="nav-my-day"]')

        page.click('[data-testid="btn-end-session"]')
        page.wait_for_selector('[data-testid="handover-drawer"]')
        populated_act = page.input_value("#ho-activities")
        populated_res = page.input_value("#ho-results")
        still_empty_issues = page.input_value("#ho-issues")
        still_empty_next = page.input_value("#ho-next")

        results["case2_derived_from_actual_events_and_marks_simulated"] = (
            "[Simulato · Demo]" in populated_act
            and "[Simulato · Demo]" in populated_res
            and 'Nota operatore: "Nota reale inserita per verifica consegna."' in populated_res
            and still_empty_issues == ""
            and still_empty_next == ""
        )

        # TEST 3: Edit draft fields -> Close & Reopen editor -> Reload browser
        custom_issues = "Problema aperto scritto manualmente in bozza dall'operatore."
        custom_next = "Prossimo passo scritto manualmente in bozza dall'operatore."
        page.fill("#ho-issues", custom_issues)
        page.fill("#ho-next", custom_next)

        # Close editor ("Continua sessione") and reopen ("Termina sessione")
        page.click('[data-testid="btn-continue-session-from-draft"]')
        assert page.locator('[data-testid="handover-drawer"]').count() == 0
        page.click('[data-testid="btn-end-session"]')
        page.wait_for_selector('[data-testid="handover-drawer"]')

        results["case3_draft_persisted_after_close_and_reopen"] = (
            page.input_value("#ho-issues") == custom_issues
            and page.input_value("#ho-next") == custom_next
        )

        # Reload browser while handover editor is open
        page.reload(wait_until="networkidle")
        page.wait_for_selector('[data-testid="handover-drawer"]')
        session_count_after_reload = page.evaluate(
            """() => {
                const s = JSON.parse(localStorage.getItem('hexad_platform_v1_state'));
                return (s.activeSession ? 1 : 0) + s.archivedSessions.length;
            }"""
        )
        results["case3_draft_persisted_across_reload_without_duplication"] = (
            page.input_value("#ho-issues") == custom_issues
            and page.input_value("#ho-next") == custom_next
            and session_count_after_reload == 2
        )

        # =========================================================================
        # TEST 4: Allineamento Team, 5 Viste, Flussi esistenti e Screenshot
        # =========================================================================
        page.evaluate("() => { localStorage.removeItem('hexad_platform_v1_state'); }")
        page.reload(wait_until="networkidle")
        time.sleep(0.2)

        # Desktop screenshot 1: La mia giornata
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "01_la_mia_giornata_sessione_attiva.png"),
            full_page=True,
        )
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "la_mia_giornata_v2_desktop.png"),
            full_page=True,
        )

        # Check Team alignment before and after changing activity & pausing
        page.click('[data-testid="nav-team"]')
        team_act_initial = page.inner_text('[data-testid="team-me-activity"]')
        team_status_initial = page.inner_text('[data-testid="team-me-status"]')

        page.click('[data-testid="nav-my-day"]')
        page.click('[data-testid="btn-toggle-context-editor"]')
        page.select_option('[data-testid="select-task"]', "task-bc-2")
        page.click('[data-testid="btn-toggle-pause"]')
        time.sleep(0.2)

        page.click('[data-testid="nav-team"]')
        team_act_updated = page.inner_text('[data-testid="team-me-activity"]')
        team_status_updated = page.inner_text('[data-testid="team-me-status"]')
        results["case4_team_user_aligned_with_live_session"] = (
            "Proposta tecnica e livelli di servizio" in team_act_initial
            and team_status_initial == "Sessione in corso"
            and "Risposte su sicurezza e isolamento dati" in team_act_updated
            and team_status_updated == "Sessione in pausa"
        )

        # Resume session in La mia giornata and verify Pause/Resume timer freeze
        page.click('[data-testid="nav-my-day"]')
        act_t1 = parse_clock(page.locator('[data-testid="timer-active"]').inner_text())
        pau_t1 = parse_clock(page.locator('[data-testid="timer-pause"]').inner_text())
        time.sleep(2.2)
        act_t2 = parse_clock(page.locator('[data-testid="timer-active"]').inner_text())
        pau_t2 = parse_clock(page.locator('[data-testid="timer-pause"]').inner_text())
        results["pause_freezes_active_and_advances_pause"] = (
            act_t1 == act_t2 and (pau_t2 - pau_t1) >= 2
        )
        page.click('[data-testid="btn-toggle-pause"]')

        # Reset for clean screenshots across all 5 views
        page.evaluate("() => { localStorage.removeItem('hexad_platform_v1_state'); }")
        page.reload(wait_until="networkidle")
        time.sleep(0.2)

        # Screenshot 2: Document preview modal
        page.click('[data-testid="btn-doc-preview-doc-bc-brief"]')
        page.wait_for_selector('[data-testid="modal-doc-preview"]')
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "02_anteprima_documento_locale.png"),
            full_page=False,
        )
        page.click('[data-testid="btn-close-doc-modal"]')

        # Screenshot 3: Handover draft drawer
        page.click('[data-testid="btn-end-session"]')
        page.wait_for_selector('[data-testid="handover-drawer"]')
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "03_chiusura_sessione_bozza_consegna.png"),
            full_page=True,
        )
        page.click('[data-testid="btn-cancel-close-draft"]')

        # Screenshot 4: Read-only archived session modal
        page.click('[data-testid="btn-reopen-session-sess-arch-gov-02"]')
        page.wait_for_selector('[data-testid="modal-session-readonly"]')
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "04_storico_sessione_sola_lettura.png"),
            full_page=False,
        )
        page.click('[data-testid="btn-close-session-modal"]')

        # Screenshot 5: Progetti
        page.click('[data-testid="nav-projects"]')
        time.sleep(0.2)
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "05_sezione_progetti.png"),
            full_page=True,
        )

        # Screenshot 6: Sessioni
        page.click('[data-testid="nav-sessions"]')
        time.sleep(0.2)
        sessions_view_text = page.inner_text('[data-testid="sessions-list"]')
        results["sessions_view_buttons_correct"] = (
            "Vai alla sessione" in sessions_view_text and "Visualizza" in sessions_view_text
        )
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "06_sezione_sessioni_storico.png"),
            full_page=True,
        )

        # Screenshot 7: Team
        page.click('[data-testid="nav-team"]')
        time.sleep(0.2)
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "07_sezione_team.png"),
            full_page=True,
        )

        # Screenshot 8: Report (verify 6 engines architecture removed)
        page.click('[data-testid="nav-reports"]')
        time.sleep(0.2)
        report_text = page.inner_text("main")
        results["report_engines_removed"] = (
            "OCULUS" not in report_text and "Architettura di riferimento HEXAD" not in report_text
        )
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "08_sezione_report.png"),
            full_page=True,
        )

        # Screenshot 9: Mobile viewport (390x844)
        page.click('[data-testid="nav-my-day"]')
        page.set_viewport_size({"width": 390, "height": 844})
        time.sleep(0.25)
        mobile_overflow = page.evaluate(
            "document.documentElement.scrollWidth > window.innerWidth"
        )
        results["mobile_no_overflow"] = not mobile_overflow
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "09_mobile_la_mia_giornata.png"),
            full_page=False,
        )
        page.screenshot(
            path=os.path.join(SCREENSHOT_DIR, "la_mia_giornata_v2_mobile.png"),
            full_page=True,
        )

        browser.close()

    results_path = os.path.join(VERIFICATION_DIR, "verification_results.json")
    with open(results_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print(json.dumps(results, indent=2, ensure_ascii=False))
    assert all(
        v is True for k, v in results.items() if isinstance(v, bool)
    ), f"Alcune verifiche non sono passate: {results}"


if __name__ == "__main__":
    run_verification()
