# Verifica delle fonti Antigravity, Correzioni v2 e Prove di Acquisizione (`hexad-platform`)

## 1. Fonti verificate nell'installazione locale di Antigravity 2.0

Prima di realizzare il collegamento con `hexad-platform`, sono state esaminate la documentazione ufficiale integrata in Antigravity (`agy-customizations`, `hooks.md`, `antigravity_guide/references/app.md`, `cli.md`) e le interfacce effettivamente presenti nell'ambiente locale (`C:\Users\stree\.gemini\antigravity`).

### 1.1 Fonte primaria utilizzata: Transcript strutturato della conversazione (`transcript.jsonl` + `transcript_full.jsonl`)
- **Percorso documentato**: `<appDataDir>\brain\<conversation-id>\.system_generated\logs\transcript.jsonl` (con `transcript_full.jsonl` per le righe in cui `truncated_fields` segnala il troncamento di `content`, `thinking` o `tool_calls`).
- **Modalità di scrittura**: Append incrementale durante l'esecuzione del turno:
  - `USER_INPUT` (`source: "USER_EXPLICIT"`): scritto all'invio del prompt utente (`step_index`, `created_at`, `content`).
  - `PLANNER_RESPONSE` (`source: "MODEL"`): scritto quando l'agente invoca strumenti (`tool_calls: [{ name, args }]`, `created_at`) oppure quando emette la risposta testuale (`content`, `created_at`).
  - `GENERIC` (`source: "MODEL"`): scritto quando uno strumento termina (sincrono) o viene passato in background (asincrono), con `Created At`, `Completed At`, `status` e riepilogo dell'esito.
  - `SYSTEM_MESSAGE` (`source: "SYSTEM"`): notifiche asincrone di completamento o cancellazione di task in background (`Task id "..." finished with result:` / `was canceled`).

---

## 2. Correzioni architetturali v2 (in risposta alla revisione di Dot)

Nel servizio ponte [`bridge/antigravity_bridge_server.py`](file:///c:/Users/stree/Desktop/HEXAD/hexad-platform/bridge/antigravity_bridge_server.py) e nel frontend [`src/App.tsx`](file:///c:/Users/stree/Desktop/HEXAD/hexad-platform/src/App.tsx) sono state implementate e verificate le seguenti correzioni:

1. **Persistenza multi-conversazione e resilienza a letture parziali/rotazioni (`_sync_single_conversation`)**:
   - `store["eventsById"]` non viene mai sovrascritto ma aggiornato in modalità **merge/upsert**, conservando tutti gli eventi acquisiti dalle altre conversazioni e preservando gli eventi già registrati anche in caso di lettura parziale (riga JSON incompleta durante un append), rotazione/svuotamento del transcript o riavvio del ponte.
   - Tutti gli ID evento includono l'**identificativo completo della conversazione**: `agy-<conversationId>-step-<stepIndex>-...` (es. `agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-951-tc-0`).
2. **Stati di esito fedeli, comandi asincroni e correlazione dichiarata (`summarize_generic_outcome`)**:
   - Nessuno stato diverso da `DONE`/`ERROR` viene mai convertito in `DONE`.
   - Stati preservati esplicitamente:
     - `IN_PROGRESS`: chiamata allo strumento registrata in `PLANNER_RESPONSE`, in attesa del passo `GENERIC` (o con `status` in `IN_PROGRESS` / `RUNNING` / `PENDING`). Quando il passo `GENERIC` arriva, l'evento esistente viene aggiornato sul posto (`IN_PROGRESS` → `DONE` / `ERROR`) **senza creare duplicati**.
     - `RUNNING_ASYNC`: quando un comando (`run_command`) viene avviato come processo in background (`Tool is running as a background task with task id: <taskId>`). Il ponte distingue esplicitamente l'**avvio del processo asincrono (`RUNNING_ASYNC`)** dalla sua **conclusione effettiva (`ASYNC_TASK_COMPLETION`)**, che viene registrata solo all'arrivo del successivo passo `SYSTEM_MESSAGE` (`Task id "<taskId>" finished with result: ...`).
     - `UNKNOWN(<status>)`: qualsiasi stato non standard presente nel transcript viene conservato invariato (es. `UNKNOWN(RATE_LIMITED_RETRY)`).
     - `UNCORRELATED`: poiché `transcript.jsonl` non espone un `tool_call_id` esplicito nei passi `GENERIC`, la correlazione tra `PLANNER_RESPONSE.tool_calls[i]` e lo step `idx + 1 + i` è posizionale (`POSITIONAL_GENERIC_STEP`). Se allo step `idx + 1 + i` è presente un passo di tipo diverso da `GENERIC`, il ponte dichiara esplicitamente `toolOutcome: "UNCORRELATED"` (`correlationStatus: "UNCORRELATED_STEP_MISMATCH"`).
3. **Misurazione separata dei timestamp e del ritardo fonte → ponte**:
   - `originTimestampMs`: timestamp di inizio dell'operazione (`created_at` dello step in `transcript.jsonl`).
   - `sourceAvailableTimestampMs`: timestamp in cui l'evento/esito è diventato disponibile nella fonte (`Completed At` del passo `GENERIC` quando presente, altrimenti istante di disponibilità della riga).
   - `receivedTimestampMs` / `outcomeReceivedTimestampMs`: timestamp di ricezione nel ponte locale (campionato anche da un thread watcher ogni `250 ms`).
   - `ingestionLagMs`: `max(0, outcomeReceivedTimestampMs - sourceAvailableTimestampMs)`, che misura il ritardo tra disponibilità dell'evento nella fonte e ricezione nel ponte, distinguendolo dalla durata dell'operazione (`sourceAvailableTimestampMs - originTimestampMs`).
4. **Distinzione a 3 stati nella schermata e blocco su transcript assente**:
   - Il pannello **“Collegamento Antigravity”** espone tre indicatori distinti:
     1. `1. Ponte locale`: **`Ponte raggiungibile`** / **`Ponte non raggiungibile`** (`data-testid="status-bridge-reachable"`)
     2. `2. Fonte (transcript.jsonl)`: **`Fonte disponibile`** / **`Fonte assente (transcript non trovato)`** (`data-testid="status-source-available"`)
     3. `3. Stato raccolta`: **`Raccolta attiva (da step #N)`** / **`Raccolta inattiva`** / **`Raccolta bloccata (fonte assente)`** (`data-testid="status-collection-active"`)
   - Se il file `transcript.jsonl` per la conversazione indicata non esiste, il ponte rifiuta l'attivazione (`effectiveCollectionWorking: false`) e la schermata mostra un avviso esplicito disabilitando il pulsante di avvio.

---

## 3. Suite di test riproducibili su transcript sintetici privi di dati personali

- **Script**: [`verification/test_bridge_synthetic_transcripts.py`](file:///c:/Users/stree/Desktop/HEXAD/hexad-platform/verification/test_bridge_synthetic_transcripts.py)
- **Fixture sintetiche**: `verification/fixtures/synthetic_transcripts/` (`conv-synth-alpha-0001-aaaa-111122223333` e `conv-synth-beta-0002-bbbb-444455556666`)
- **Risultati salvati**: [`verification/synthetic_bridge_test_results.json`](file:///c:/Users/stree/Desktop/HEXAD/hexad-platform/verification/synthetic_bridge_test_results.json) (`8/8 PASS`):
  1. Transcript assente non risulta mai come raccolta funzionante (`PASS`).
  2. Attivazione prospettica normale (`minStepIndex = current_max + 1`) senza modifiche retroattive (`PASS`).
  3. ID con `conversationId` completo e stato `IN_PROGRESS` prima dell'arrivo del passo `GENERIC` (`PASS`).
  4. Transizione `IN_PROGRESS` → `DONE` senza duplicati e distinzione `originTimestampMs` vs `sourceAvailableTimestampMs` vs `receivedTimestampMs` (`PASS`).
  5. Distinzione tra avvio comando asincrono (`RUNNING_ASYNC`) e conclusione effettiva (`ASYNC_TASK_COMPLETION` da `SYSTEM_MESSAGE`) (`PASS`).
  6. Stati `UNKNOWN(RATE_LIMITED_RETRY)` e `UNCORRELATED` (`UNCORRELATED_STEP_MISMATCH`) preservati senza forzare `DONE` (`PASS`).
  7. Cambio conversazione (`Alpha` → `Beta`) conserva integralmente gli eventi di `Alpha` nell'archivio del ponte (`PASS`).
  8. Resilienza a lettura parziale (riga JSON tronca), rotazione del transcript e riavvio del ponte (`PASS`).

---

## 4. Prova 1 (conservata separatamente): Importazione storica su finestra chiusa (`minStepIndex=951, maxStepIndex=958`)

- **Classificazione corretta**: Poiché imposta `minStepIndex=951` e `maxStepIndex=958` su operazioni già concluse in questa conversazione (`a4ad0870-3599-419b-985b-fb6b586719b1`), questa verifica costituisce una **prova di importazione storica su finestra chiusa (`mode: "historical_import"`)**, non una prova di acquisizione prospettica live.
- **Traccia salvata**: [`verification/antigravity_historical_import_trace.json`](file:///c:/Users/stree/Desktop/HEXAD/hexad-platform/verification/antigravity_historical_import_trace.json) (`8/8 PASS` in [`verification/verify_antigravity_bridge.py`](file:///c:/Users/stree/Desktop/HEXAD/hexad-platform/verification/verify_antigravity_bridge.py)), con ID completi `agy-a4ad0870-3599-419b-985b-fb6b586719b1-step-951-tc-0` .. `step-957-tc-0`.

---

## 5. Prova 2 (in corso): Acquisizione prospettica live nella conversazione corrente

La piattaforma e il ponte locale (`http://127.0.0.1:5174`) sono stati predisposti per la **prova prospettica live** in questa stessa chat (`a4ad0870-3599-419b-985b-fb6b586719b1`) e workspace (`c:\Users\stree\Desktop\HEXAD`):
- La raccolta è stata attivata attraverso il normale flusso della piattaforma (`mode: "prospective_live"`, `maxStepIndex: null`), senza modificare retroattivamente gli indici (`minStepIndex` punta al primo step successivo all'attivazione).
- Al prossimo messaggio dell'utente in questa chat, il ponte acquisirà in tempo reale il prompt (`USER_INPUT`), le operazioni eseguite (`PLANNER_RESPONSE` + `GENERIC`) e la risposta finale, misurando per ciascun evento `originTimestampMs`, `sourceAvailableTimestampMs`, `receivedTimestampMs` e `ingestionLagMs`.
