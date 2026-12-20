# HEXAD Platform — Prototipo Navigabile v1 (`hexad-platform/`)

Primo prototipo locale navigabile di **HEXAD**, piattaforma aziendale che collega **sessioni di lavoro dichiarate**, **progetti e attività**, **interazioni con strumenti AI** e **consegne strutturate di fine sessione**.

Questa versione (`v0.1.0`) è realizzata come applicazione frontend autonoma in **React 18 + TypeScript + Vite**, in conformità con il contesto documentato in [`../STATO_HEXAD_2026-11-08.md`](../STATO_HEXAD_2026-11-08.md) e utilizzando gli asset vettoriali approvati in [`../brand_identity_v1/svg_distribution/`](../brand_identity_v1/svg_distribution/).

---

## 1. Avvio rapido, build e verifiche automatiche

### Prerequisiti
- **Node.js** `>= 20` (verificato con `Node.js v24.21.0` e `npm 11.19.0`)

### Installazione dipendenze
```powershell
cd hexad-platform
$env:NODE_OPTIONS="--use-system-ca"
npm install
```

### Avvio del server di sviluppo locale
```powershell
cd hexad-platform
npm run dev
```
- **URL locale**: `http://127.0.0.1:5173/`
- **Porta utilizzata**: `5173`

### Verifica dei tipi TypeScript, build di produzione e suite di test end-to-end
```powershell
npm run typecheck
npm run build

# Avvio del servizio ponte locale per il collegamento reale con Antigravity (porta 5174)
python bridge\antigravity_bridge_server.py

# Esecuzione delle suite di verifica end-to-end (ponte Antigravity + regressioni v2)
python verification\verify_antigravity_bridge.py
python verification\verify_platform_v2.py
```
I risultati delle verifiche automatiche vengono salvati localmente in `verification/verification_results.json` e `verification/antigravity_acceptance_trace.json` (file generati, esclusi da Git perché possono contenere percorsi e dati locali). L'analisi completa delle fonti disponibili in Antigravity e il confronto dettagliato della prova di accettazione sono documentati in [`FONTI_E_PROVA_ANTIGRAVITY.md`](FONTI_E_PROVA_ANTIGRAVITY.md).

---

## 2. Direzione visiva e architettura dell'interfaccia

- **Palette cromatica approvata**:
  - Grafite profondo (`#101013`) per il fondo principale e superfici sobrie (`#16161B`, `#1C1C23`);
  - Rosso Imperiale (`#B31B35`) e Bordeaux (`#74152A`) riservati alle azioni primarie e alle selezioni attive;
  - Bianco caldo (`#F4F1EC`) per il testo principale (`15,5–16px`) e grigio caldo ad alto contrasto (`#CDC9C2`, `13,5–14px`) per i testi secondari.
- **Asset del marchio**:
  - Gli SVG ufficiali approvati in `brand_identity_v1/svg_distribution/` sono serviti da `public/brand/` senza alcuna modifica ai tracciati.
- **Tutela dell'operatore e chiarezza**:
  - Distinzione tra **tempo attivo dichiarato**, **tempo in pausa** (mostrato come informazione secondaria) e **orari puntuali degli eventi**.
  - Nelle sessioni in corso viene mostrato **“Dalle [ora]”** senza orario finale fittizio; nelle liste le sessioni attive espongono il comando **“Vai alla sessione”**, mentre quelle concluse espongono **“Visualizza”**.
  - **Assenza totale di punteggi automatici di produttività** o metriche di sorveglianza.

---

## 3. Funzionalità realmente operative nel prototipo

1. **Attribuzione dei tempi per singolo intervallo (`SessionSegment`)**:
   - Ogni intervallo (`ACTIVE` o `PAUSE`) conserva esplicitamente sia `projectId` sia `taskId`.
   - Quando l'operatore cambia progetto o attività durante una sessione, l'intervallo precedente viene chiuso mantenendo il proprio `projectId` e viene aperto un nuovo intervallo sul nuovo progetto.
   - La vista **Report**, i filtri di **Sessioni** e le **Sessioni collegate** in **Progetti** aggregano i tempi per singolo intervallo (`computeActiveMsForProject`, `computePauseMsForProject`) e riconoscono le sessioni che attraversano più progetti (`sessionTouchesProject`), evitando qualsiasi spostamento retroattivo dei tempi.
2. **Consegne di fine sessione fondate esclusivamente sui dati (`composeDeterministicHandover`)**:
   - La bozza di consegna non inserisce mai risultati, problemi aperti o prossimi passi predefiniti/inventati.
   - *Attività svolte* e *Risultati* sono ricavati esclusivamente dagli intervalli registrati, dalle note inserite dall'operatore, dai documenti collegati e dalle risposte registrate nella sessione, mantenendo esplicitamente la marcatura `[Simulato · Demo]` per gli eventi simulati.
   - Dove non sono presenti informazioni registrate (es. *Problemi aperti*, *Prossimi passi*, o *Risultati* in assenza di note/eventi), il campo resta vuoto con un suggerimento di compilazione (`placeholder`).
3. **Persistenza della bozza di consegna prima della conferma**:
   - Ogni modifica ai quattro campi della bozza viene salvata immediatamente in `activeSession.draftHandover` (`localStorage`) con il flag `hasDraftEdits: true` e `isClosingDraft: true`.
   - Chiudendo e riaprendo l'editor (`Continua sessione` -> `Termina sessione`) oppure eseguendo il refresh del browser, il testo inserito dall'operatore viene recuperato integralmente senza duplicare la sessione o alterare i tempi.
4. **Allineamento live della vista Team**:
   - La riga dell'utente corrente (`Marco Valeri (Tu)`) in **Team** legge direttamente lo stato della sessione attiva (`activeSession`) e l'ultima consegna confermata (`archivedSessions`), aggiornando in tempo reale stato (`Sessione in corso`, `Sessione in pausa`, `Fuori sessione`), progetto, attività e tempi.

---

## 4. Parti dimostrative e simulate (`Modalità demo`)

Il frontend è **indipendente dal core Python** e segnala la modalità dimostrativa con l'indicatore discreto **“Modalità demo”**:

- **Connettori agli strumenti AI (`ChatGPT`, `Claude`, `Antigravity`)**: non effettuano chiamate di rete né richiedono chiavi API. Il comando **“Simula attività AI”** genera coppie coerenti di eventi *Prompt* + *Risposta* contrassegnate come `Simulato`.
- **Profili degli altri membri del Team**: le righe dei colleghi (*Elena Ferri*, *Giulia Conti*, *Luca De Santis*) mostrano dati dimostrativi realistici coerenti con i progetti aziendali.

---

## 5. Struttura della cartella `hexad-platform/`

- `index.html`, `package.json`, `tsconfig.json`, `vite.config.ts`: configurazione React + TypeScript + Vite.
- `public/brand/` e `public/fonts/`: asset SVG approvati e font tipografici.
- `src/types.ts`: modelli dati TypeScript (`SessionSegment` con `projectId` e `taskId`, `WorkSession` con `draftHandover`, `hasDraftEdits`, `isClosingDraft`).
- `src/timeUtils.ts`: calcolo dei tempi da timestamp e aggregazione per progetto/attività.
- `src/demoData.ts`: contenuti dimostrativi in italiano e compositore di consegna fondato sui soli dati registrati.
- `src/App.tsx` e `src/index.css`: interfaccia utente completa sulle 5 viste (**La mia giornata**, **Progetti**, **Sessioni**, **Team**, **Report**).
- `verification/verify_platform_v2.py` (risultati in `verification/verification_results.json`, generato e non tracciato): suite di verifica automatica Playwright sui casi richiesti e sulle regressioni.
- `screenshots/`: schermate desktop e mobile generate in locale dagli script `verification/verify_*.py` (non tracciate: possono mostrare percorsi e conversazioni reali).
