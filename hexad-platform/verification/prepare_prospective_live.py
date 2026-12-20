#!/usr/bin/env python3
"""
Prepara la prova prospettica live su `hexad-platform` (porta 5173) e sul ponte
locale Antigravity v2 (porta 5174):
1. Conserva i 4 eventi della prova di importazione storica (step 951..958)
   associati alla sessione storica `sess-historical-import-951-958`.
2. Attraverso il normale flusso UI della piattaforma (`http://127.0.0.1:5173`),
   seleziona il progetto "Governance e Contratti AI" sulla sessione corrente
   (`sess-live-bc-01`) e fa clic su "Attiva raccolta nella sessione"
   (`btn-toggle-agy-collection`), senza modificare retroattivamente alcun indice.
3. Verifica e salva lo stato di prontezza in `prospective_live_ready_status.json`
   e cattura lo screenshot `hexad_platform_v3_prospective_ready_desktop.png`.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5173"
BRIDGE_URL = "http://127.0.0.1:5174"
CONVERSATION_ID = "a4ad0870-3599-419b-985b-fb6b586719b1"
WORKSPACE_PATH = str(Path(__file__).resolve().parents[2])

VERIF_DIR = Path(__file__).resolve().parent
READY_JSON_PATH = VERIF_DIR / "prospective_live_ready_status.json"
READY_SHOT_PATH = VERIF_DIR / "hexad_platform_v3_prospective_ready_desktop.png"


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    # 1. Reset pulito e registrazione della finestra storica chiusa (951..958) sotto `sess-historical-import-951-958`
    # così resta conservata nell'archivio del ponte separatamente dalla sessione prospettica live `sess-live-bc-01`.
    http_json(f"{BRIDGE_URL}/api/clear", method="POST", payload={})
    http_json(
        f"{BRIDGE_URL}/api/binding",
        method="POST",
        payload={
            "active": True,
            "sessionId": "sess-historical-import-951-958",
            "projectId": "proj-governance-ai",
            "taskId": "task-gov-1",
            "conversationId": CONVERSATION_ID,
            "workspacePath": WORKSPACE_PATH,
            "minStepIndex": 951,
            "maxStepIndex": 958,
        },
    )
    http_json(
        f"{BRIDGE_URL}/api/binding",
        method="POST",
        payload={
            "active": False,
            "sessionId": "sess-historical-import-951-958",
            "projectId": "proj-governance-ai",
            "taskId": "task-gov-1",
            "conversationId": CONVERSATION_ID,
            "workspacePath": WORKSPACE_PATH,
        },
    )

    # 2. Ora apriamo la piattaforma nel browser e attiviamo la raccolta prospettica attraverso il normale flusso UI
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 920})
        page = context.new_page()

        page.goto(BASE_URL, wait_until="networkidle")
        page.evaluate("() => window.localStorage.clear()")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(1200)

        # Passa al progetto "Governance e Contratti AI"
        page.get_by_test_id("btn-toggle-context-editor").click()
        page.get_by_test_id("select-project").select_option("proj-governance-ai")
        page.get_by_test_id("btn-close-context-editor").click()
        page.wait_for_timeout(400)

        # Clic normale sul pulsante "Attiva raccolta nella sessione"
        page.get_by_test_id("btn-toggle-agy-collection").click()
        page.wait_for_timeout(1200)

        page.screenshot(path=str(READY_SHOT_PATH), full_page=True)
        browser.close()

    status_now = http_json(f"{BRIDGE_URL}/api/status?sessionId=sess-live-bc-01")
    with open(READY_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(status_now, f, ensure_ascii=False, indent=2)

    print("PROSPECTIVE LIVE COLLECTION READY:")
    print(json.dumps(status_now, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
