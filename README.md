<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand_identity_v1/svg_distribution/hexad/hexad_horizontal_dark_bg.svg" />
    <source media="(prefers-color-scheme: light)" srcset="brand_identity_v1/svg_distribution/hexad/hexad_horizontal_light_bg.svg" />
    <img alt="HEXAD Official Logo" src="brand_identity_v1/svg_distribution/hexad/hexad_horizontal_light_bg.svg" width="420" />
  </picture>

  <h3>Deterministic Governance &amp; Execution Control for AI Agents</h3>

  <p>
    Middleware locale in Python con <strong>server MCP stdio (30 tool)</strong> e <strong>piattaforma di supervisione React/TypeScript</strong> per governare agenti AI autonomi tramite controlli <strong>deterministici, verificabili e fail-closed</strong>.
  </p>

  <p>
    <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-1C1C23?style=flat-square&logo=python&logoColor=F4F1EC" />
    <img alt="MCP JSON-RPC 2.0" src="https://img.shields.io/badge/MCP-30%20Tools-B31B35?style=flat-square" />
    <img alt="Tests" src="https://img.shields.io/badge/Pytest-229%20Passed%20%7C%2034%20Subtests-2E9E6E?style=flat-square" />
    <img alt="License MIT" src="https://img.shields.io/badge/License-MIT-74152A?style=flat-square" />
  </p>
</div>

---

## Perché HEXAD

Gli agenti AI scrivono codice ed eseguono comandi ad alta velocità, ma senza un livello deterministico possono:
- alterare silenziosamente funzioni critiche di business o sicurezza;
- lanciare comandi distruttivi o uscire dal perimetro del workspace;
- ripetere alla cieca operazioni non idempotenti dopo un timeout;
- reintrodurre bug o pattern già vietati in passato.

**HEXAD** si colloca tra l'agente AI e il progetto locale applicando quattro controlli deterministici, ciascuno coperto da test automatici: **protezione AST del codice dell'autore**, **barriera pre-esecuzione su comandi**, **gestione fail-closed degli effetti incerti** e **memoria persistente delle anomalie**. Il layer **HEXAD 2.0 `cybernetic/`** aggiunge identità multi-agente con richieste firmate, quarantena chirurgica e un ledger di audit a catena di hash con ancora firmata.

> **Cosa HEXAD non è.** Non è una prova formale di sicurezza, non è un sandbox del sistema operativo e non elimina le allucinazioni dei modelli. Il gate sui comandi è basato su regole esplicite (blacklist + perimetro): blocca i pattern noti e testati, non tutto ciò che è pericoloso. I limiti noti sono elencati in [Limiti noti](#limiti-noti-dichiarati).

---

## Architettura dei 6 Motori

<table>
  <tr>
    <td align="center" width="16.6%">
      <img src="brand_identity_v1/svg_distribution/oculus/oculus_symbol_color.svg" width="42" alt="OCULUS" /><br />
      <strong>OCULUS</strong><br />
      <sub>Scansione AST &amp; topologia</sub>
    </td>
    <td align="center" width="16.6%">
      <img src="brand_identity_v1/svg_distribution/coris/coris_symbol_color.svg" width="42" alt="CORIS" /><br />
      <strong>CORIS</strong><br />
      <sub>Telemetria &amp; filtro contesto</sub>
    </td>
    <td align="center" width="16.6%">
      <img src="brand_identity_v1/svg_distribution/anima/anima_symbol_color.svg" width="42" alt="ANIMA" /><br />
      <strong>ANIMA</strong><br />
      <sub>Ranking rami candidati</sub>
    </td>
    <td align="center" width="16.6%">
      <img src="brand_identity_v1/svg_distribution/mneme/mneme_symbol_color.svg" width="42" alt="MNEME" /><br />
      <strong>MNEME</strong><br />
      <sub>Stabilità &amp; memoria anomalie</sub>
    </td>
    <td align="center" width="16.6%">
      <img src="brand_identity_v1/svg_distribution/demon/demon_symbol_color.svg" width="42" alt="DEMON" /><br />
      <strong>DEMON</strong><br />
      <sub>Action Gate &amp; firme MITRE</sub>
    </td>
    <td align="center" width="16.6%">
      <img src="brand_identity_v1/svg_distribution/peira/peira_symbol_color.svg" width="42" alt="PEIRA" /><br />
      <strong>PEIRA</strong><br />
      <sub>Esecuzione argv &amp; validazione</sub>
    </td>
  </tr>
</table>

```mermaid
flowchart TD
    Agent["Agente AI / Client MCP (Antigravity, Claude Code, Cursor)"] --> MCP["Hexad-Engine/hexad_mcp.py (Server MCP stdio, 30 tool)"]
    Agent --> Direct["API Python (HexadOracle / HexadGuardian)"]

    MCP --> Oracle["HexadOracle (hexad_core.py)"]
    Direct --> Oracle

    Oracle --> Guard["1. HexadGuardian\nAST Hashing · Constant Drift · Path Guard"]
    Oracle --> Thymus["2. NemesisThymusEngine\nRegex Anomaly Memory (.hexad/thymus_antibodies.json)"]
    Oracle --> Gate["3. DemonActionGate\nFirme MITRE · Perimetro Workspace · Server-Side Override"]

    Gate -- "BLOCK" --> Halt["Arresto Deterministico / Audit"]
    Gate -- "ALLOW" --> Auth["4. Pre-Write Auth Hook\n(Fail-Closed in modalità governata)"]

    Auth -- "Negato / Assente" --> Halt
    Auth -- "Autorizzato" --> Peira["5. PeiraEngine\nEsecuzione argv (shell=False) + Evidence Validator"]

    Peira -- "Prova JSON validata" --> Done["VERIFIED_COMPLETION"]
    Peira -- "Timeout / Errore su WRITE" --> Unknown["OUTCOME_UNKNOWN"]
    Unknown --> Probe["Sonda READ_PROBE (Riconciliazione)"]
    Probe -- "Entità verificata" --> Done
    Probe -- "Idempotenza garantita" --> Retry["Retry controllato (stesso op_id)"]
    Probe -- "ABSENT non provato" --> Freeze["HEXAD_HALTED_UNRESOLVED_OUTCOME\n(Nessun retry cieco)"]
```

---

## Separazione dei Componenti (Core Certificabile vs Sperimentale vs UI)

### 1. Core Deterministico Certificabile (verificato da test automatici)
| Componente | Modulo | Garanzia deterministica implementata |
| :--- | :--- | :--- |
| **Author Invariance** | `Hexad-Engine/hexad_guardian.py` | Calcola hash strutturali AST di classi, funzioni e costanti di modulo dei file Python (`.hexad/invariants.json`). Blocca mutazioni non autorizzate, segnala drift di costanti per revisione, respinge path-traversal fuori workspace e mantiene quarantena anti-regressione (`.hexad/antibodies.json`). Baseline corrotta o file non parsabili -> fail-closed (`INTEGRITY_FAILURE`, `REJECTED_UNVERIFIABLE_BASELINE`). Via MCP il prompt dell'agente **non** autorizza mai modifiche a simboli protetti: serve `override_token` uguale a `HEXAD_MCP_OVERRIDE_TOKEN` configurato sul server. |
| **Deterministic Action Gate** | `Demon-Engine/demon_action_gate.py` | Blocco pre-esecuzione basato su regole esplicite (firme MITRE ATT&CK `T1485`, `T1490`, `T1529`, `T1561`, `T1059`, `T1112`, `T1222`, `T1499`) e verifica del perimetro workspace. Override ammessi solo via variabile d'ambiente server-side (`HEXAD_AUTHORIZED_OVERRIDE_RULES`) e mai su regole catastrofiche. |
| **Uncertain-Effects Control** | `Hexad-Engine/hexad_core.py` + `Peira-Engine/peira_engine.py` | Distingue `OPERATION_NOT_STARTED`, `OUTCOME_UNKNOWN`, `VERIFIED_COMPLETION` e `UNVALIDATED_COMPLETION`. Impone auth hook fail-closed, validazione semantica stretta dell'evidenza JSON e congelamento in `HEXAD_HALTED_UNRESOLVED_OUTCOME` senza retry ciechi su servizi non idempotenti. |
| **Safe Subprocess Execution** | `Peira-Engine/peira_engine.py` | Esecuzione strutturata tramite lista `argv: List[str]` con `shell=False`. Le stringhe vengono convertite in argv con `shlex`; metacaratteri di concatenazione (`; & \| < >` backtick, newline), lanciatori di shell (`cmd`, `powershell`, `bash`, ...) e script `.bat/.cmd` vengono rifiutati. Il tool MCP `peira_execute_sandboxed_trial` passa sempre prima dal gate DEMON ed è fail-closed se il gate non è importabile. Nota: `shell=False` non è un sandbox; il comando gira con i permessi dell'utente. |
| **Persistent Anomaly Memory** | `Mneme-Engine/nemesis_thymus.py` | Scanner regex persistente su `.hexad/thymus_antibodies.json`, separato dallo storage di `HexadGuardian`. Scrittura atomica; file corrotto -> copia `.corrupt-<ts>` e stato `INTEGRITY_FAILURE` (fail-closed). |
| **HEXAD 2.0 Cybernetic Layer** | `Hexad-Engine/cybernetic/` | Vedi [sezione dedicata](#hexad-20--layer-cybernetic-multi-agente). |
| **Unified MCP Server** | `Hexad-Engine/hexad_mcp.py` | Server JSON-RPC 2.0 su `stdio` con 30 tool registrati e lifecycle MCP (`initialize`, `ping`, `tools/list`, `tools/call`, `resources/list`, `prompts/list`). I privilegi sovrani (`explicit_override`, `force_refresh`) non sono mai concessi dagli argomenti dell'agente: richiedono `HEXAD_MCP_OVERRIDE_TOKEN` lato server (o `HEXAD_MCP_ALLOW_BASELINE_REFRESH=1` per il solo refresh). `hexad_bootstrap_project` può spostare il workspace solo dentro le radici del server (`HEXAD_MCP_WORKSPACE_ROOTS`, default: cartella di avvio) o con lo stesso token. |

### 2. Moduli Euristici e Sperimentali (ricerca / supporto)
Funzionanti e coperti da test come componenti di scoring, indicizzazione e prototipazione. **Non** sono prove formali, non hanno basi fisiche (la terminologia "quantistica", "termodinamica" o "geometrica" dei nomi è metaforica) e non vanno usati come garanzia di sicurezza:
- **`OculusEngine`** (`Oculus-Engine/oculus_engine.py`): scansione AST Python, selezione di snippet focali e misura reale della riduzione caratteri.
- **`CorisEngine` / `PolypusEngine`** (`Coris-Engine/`): indice euristico di stress operativo, filtraggio del contesto e memoria pattern locale.
- **`AnimaEngine`** (`Anima-Engine/anima_engine.py`): ranking $O(N)$ di rami candidati pesato su entropie fornite dal chiamante.
- **`MnemeEngine`** (`Mneme-Engine/mneme_engine.py`): controllo di decrescita di una funzione quadratica di Lyapunov su un vettore fornito dal chiamante, autovalori dello Jacobiano (NumPy) e una regolarizzazione euristica di matrici simmetriche (non è un flusso di Ricci geometrico). Dettagli in [`Mneme-Engine/README.md`](Mneme-Engine/README.md).
- **`DemonEngine`** (`Demon-Engine/demon_engine.py`): punteggio deterministico di ipotesi candidate a partire da invarianti/antipattern dichiarati dal chiamante. Dettagli in [`Demon-Engine/README.md`](Demon-Engine/README.md).
- **`LunarEngine`** (`Coris-Engine/lunar_engine.py`): reset deterministico di vettori di stato con misurazione reale del wall-time.
- **`DaedalusEngine`** (`Anima-Engine/daedalus_engine.py`): BFS + flood-fill su griglia 2D `24x24` (sperimentale).

### 3. Piattaforma UI & Bridge Antigravity (`hexad-platform/`)
Applicazione frontend in **React 18 + TypeScript + Vite** (`hexad-platform/`) con **ponte HTTP locale** (`hexad-platform/bridge/antigravity_bridge_server.py`, porta `5174`) che raccoglie le tracce delle sessioni **Antigravity** (`transcript.jsonl`) e offre provisioning dei progetti. Il ponte accetta solo Host/Origin locali, richiede il token di sessione `X-Hexad-Token` (generato all'avvio, iniettato dal frontend), accetta solo `application/json` sui POST e opera solo dentro le radici consentite (`HEXAD_ALLOWED_ROOTS`). Dettagli in [`hexad-platform/README.md`](hexad-platform/README.md).

---

## HEXAD 2.0 - Layer Cybernetic Multi-Agente

`Hexad-Engine/cybernetic/` (solo standard library) governa più agenti autonomi nello stesso workspace. Stato persistito in `<workspace>/.hexad/cybernetic/`.

| Componente | Modulo | Cosa fa davvero |
| :--- | :--- | :--- |
| **Keyring crypto-agile** | `cybernetic/crypto.py` | Chiavi HMAC-SHA256/SHA512/SHA3-256 per agente, rotazione a caldo, TTL, revoca. Persistenza atomica in `keyring.json` (sopravvive al riavvio). I provider integrati non sono sostituibili; `register_provider` rifiuta nomi già registrati. Verifica storica di firme passate anche per chiavi ruotate, revocate o scadute, riportando sempre `key_status`. |
| **Registro identità** | `cybernetic/identity.py` | Passaporto per agente (ruolo, scope consentiti/negati, versione di policy, chiave attiva, stato, strike). Il file è autenticato con HMAC: qualsiasi modifica manuale (es. QUARANTINED->ACTIVE, scope aggiunto con hash ricalcolato) solleva `PolicyTamperingError`. |
| **Ledger di audit** | `cybernetic/ledger.py` | JSONL a catena SHA-256 + ancora firmata (`<ledger>_anchor.json`, HMAC su `seq` e `head_hash`): modifiche, riordini, troncamento in coda e svuotamento rendono `valid=False`. Append O(1) (verifica integrale all'apertura). Ogni voce è firmata dal gateway. |
| **Gateway** | `cybernetic/gateway.py` | Ogni richiesta richiede `key_id` + `nonce` univoco (anti-replay, persistito via ledger) + firma sul JSON canonico `{agent_id, action_scope, action_detail, nonce}`. Gli scope che richiedono un umano sono configurati lato server; l'approvazione è una firma di un approvatore registrato (`register_human_approver`) legata a quella specifica richiesta. Solo violazioni di policy di richieste **autenticate** accumulano strike (anti-DoS): alla soglia l'agente va in quarantena, le sue chiavi vengono revocate e nasce un anticorpo normalizzato (`rm  -rf /`, `RM -RF /`, `rm -rf //` coincidono), persistito con HMAC. Il rilascio richiede la firma di un approvatore e vale solo da QUARANTINED (REVOKED è permanente). All'avvio confronta registro e ledger e, se non coincidono, si blocca. |
| **Verifica in sola lettura** | `verify_cybernetic_workspace()` · tool MCP `cybernetic_verify_integrity` | Verifica keyring, registro, anticorpi, ledger, firme e coerenza registro/ledger **senza creare né modificare file**; se il layer non è presente risponde `present=false`. |

Demo riproducibile (5 pilastri, workspace temporaneo, nessun file lasciato su disco):
```bash
python demo_hexad_2_multiagent.py
```

---

## Limiti noti (dichiarati)

Questa sezione è parte integrante della documentazione: un auditor deve leggerla prima delle tabelle sopra.

1. **HMAC simmetrico, non firme asimmetriche.** Il layer `cybernetic/` usa HMAC: c'è autenticazione, **non** non-ripudio. Il gateway conosce tutti i segreti e può firmare a nome di qualsiasi agente o approvatore. I segreti sono salvati **in chiaro** in `.hexad/cybernetic/keyring.json` (permessi 0600 dove il sistema li supporta): chi legge quel file può impersonare chiunque. Va tenuto fuori dalla portata degli agenti governati. Upgrade previsto: provider Ed25519 e poi post-quantum (ML-DSA) tramite l'interfaccia `CryptoProvider` già presente.
2. **Single-writer locale.** Lock in-process: un solo processo per workspace deve scrivere nel layer `cybernetic/`. Nessuna replica o consenso distribuito.
3. **Rollback coordinato.** Il ripristino simultaneo di copie precedenti e integre di *tutti* i file (`keyring`, registro, ledger e ancora) non è rilevabile localmente; serve un'ancora esterna (notarizzazione / WORM), non ancora implementata. Un crash tra la scrittura di una riga e quella dell'ancora invece è recuperabile: l'ancora porta un intento `pending` firmato e `recover_interrupted_append()` completa o tronca solo ciò che quell'intento autentica.
4. **Gate a regole + allowlist.** `demon_action_gate.py` riconosce pattern espliciti (blacklist + normalizzazione + perimetro workspace). Nei server MCP PEIRA applica in più un'**allowlist stretta** (`check_command_allowlist`): python solo `--version`/`-m pytest|unittest|py_compile|compileall`/script del workspace, git solo in lettura, node/npm limitati, builtin di sola lettura. Gli script del workspace e le suite di test eseguono comunque codice del progetto con i permessi dell'utente: `shell=False` e l'allowlist non sono un sandbox.
5. **Author Invariance solo Python.** Gli hash AST coprono i file `.py`; gli altri linguaggi non sono protetti a livello di simbolo.
6. **Effetti collaterali all'import.** Il singleton `nemesis_thymus` crea/legge `.hexad/` nella directory corrente quando il modulo viene importato.
7. **Script di verifica del bridge.** I test pytest `hexad-platform/verification/test_*.py` usano `X-Hexad-Token` e dati sintetici in cartelle temporanee. Gli script Playwright `verify_*.py` e `prepare_prospective_live.py` chiamano ancora il bridge senza token e ricevono `401`: vanno aggiornati.
8. **Moduli euristici.** I motori elencati come sperimentali producono punteggi e metriche euristiche: non certificano proprietà di stabilità, sicurezza o assenza di allucinazioni.

---

## Avvio Rapido (Macchina Pulita)

### Prerequisiti
- **Python `>= 3.10`** (verificato su Python `3.12`)
- **Node.js `>= 20`** (solo se vuoi avviare anche la piattaforma UI `hexad-platform/`)

### 1. Installazione dipendenze core
```bash
pip install -r requirements.txt
```
*(Il core e l'intera suite di test richiedono solo `numpy` e `pytest`. Le dipendenze facoltative sono in `requirements-optional.txt`.)*

### 2. Demo auditabile in 60 secondi (4 pilastri deterministici)
```bash
python demo_hexad_audit.py
# Oppure output JSON machine-readable:
python demo_hexad_audit.py --json
```
La demo gira in ~1–2 secondi in una `TemporaryDirectory` isolata, verifica live tutti e 4 i pilastri e termina con exit code `0` solo se ogni controllo passa.

### 3. Suite completa di test automatici (229 test, 34 subtest)
```bash
python -m pytest -q
```

### 4. Audit live del server MCP (30 tool)
```bash
python Hexad-Engine/audit_all_mcp_tools.py
```
*(Attenzione: lo script invoca tutti i tool con `Hexad-Engine/` come workspace e aggiorna lo stato locale in `Hexad-Engine/.hexad/`, ignorato da git.)*

### 5. Configurazione MCP (Antigravity, Claude Code, Cursor, Windsurf)
Il file [`.mcp.json`](.mcp.json) alla radice espone il server `hexad-master`:
```json
{
  "mcpServers": {
    "hexad-master": {
      "command": "python",
      "args": ["Hexad-Engine/hexad_mcp.py"]
    }
  }
}
```

### 6. Avvio della piattaforma UI + Bridge Antigravity (opzionale)
```bash
# Terminale 1 — Bridge locale Antigravity (porta 5174)
python hexad-platform/bridge/antigravity_bridge_server.py

# Terminale 2 — Frontend HEXAD Platform (porta 5173)
cd hexad-platform
npm install
npm run dev
```

### 7. App Desktop Windows (1 clic)
Per avviare HEXAD 2.0 come app desktop dedicata su Windows (senza finestre di console e con spegnimento automatico di `127.0.0.1:5173` e `127.0.0.1:5174` alla chiusura):

```cmd
cd hexad-platform
npm install
npm run build
cd ..
installa_app_desktop.bat
```

- `installa_app_desktop.bat` è portatile (`%~dp0`), individua `pythonw.exe` nel `PATH` e crea i collegamenti **`HEXAD.lnk`** su Desktop e Menu Start usando `hexad_desktop.ico`.
- `launch_hexad.pyw` avvia silenziosamente il bridge locale (`127.0.0.1:5174`), serve `hexad-platform/dist/` su `127.0.0.1:5173` e apre Chrome o Edge in `--app` mode; alla chiusura della finestra libera entrambe le porte.

---

## Matrice di Verificabilità (Claim → Modulo → Prova)

| Claim tecnico | Modulo responsabile | Verifica automatica / Demo |
| :--- | :--- | :--- |
| Mutazioni non autorizzate di funzioni/classi autore bloccate via AST | `Hexad-Engine/hexad_guardian.py` | `Hexad-Engine/test_hexad.py` · `demo_hexad_audit.py` |
| Drift di costanti di modulo rilevato e distinto da estensioni sicure | `Hexad-Engine/hexad_guardian.py` | `Hexad-Engine/test_hexad.py` · `demo_hexad_audit.py` |
| Blocco deterministico comandi distruttivi MITRE e path-traversal | `Demon-Engine/demon_action_gate.py` | `Demon-Engine/test_demon_action_gate.py` · `demo_hexad_audit.py` |
| Override possibili solo via env server-side, mai su regole catastrofiche | `Demon-Engine/demon_action_gate.py` | `Demon-Engine/test_demon_action_gate.py` |
| Nessun retry cieco su timeout di scrittura non idempotente (`UNRESOLVED_OUTCOME`) | `Hexad-Engine/hexad_core.py` + `Peira-Engine/peira_engine.py` | `Hexad-Engine/test_uncertain_effects_control.py` · `demo_hexad_audit.py` |
| Esecuzione strutturata `argv` (`shell=False`) immune a command injection | `Peira-Engine/peira_engine.py` + `Hexad-Engine/hexad_core.py` | `Hexad-Engine/test_p0_regressions.py` · `demo_hexad_audit.py` |
| Coesistenza persistente `.hexad/antibodies.json` e `.hexad/thymus_antibodies.json` | `Hexad-Engine/hexad_guardian.py` + `Mneme-Engine/nemesis_thymus.py` | `Hexad-Engine/test_p0_regressions.py` · `demo_hexad_audit.py` |
| Tutti i 30 tool MCP + lifecycle JSON-RPC verificati end-to-end | `Hexad-Engine/hexad_mcp.py` | `Hexad-Engine/audit_all_mcp_tools.py` · `Hexad-Engine/test_p0_regressions.py` |
| Peira via MCP: gate DEMON sempre applicato, nessuna shell, fail-closed senza gate | `Hexad-Engine/hexad_mcp.py` + `Peira-Engine/peira_engine.py` | `Hexad-Engine/test_mcp_peira_security.py` |
| Bridge HTTP: Host/Origin locali, token di sessione, 415, radici consentite | `hexad-platform/bridge/antigravity_bridge_server.py` | `Hexad-Engine/test_bridge_http_security.py` |
| Persistenza fail-closed di guardian e thymus | `Hexad-Engine/hexad_guardian.py` + `Mneme-Engine/nemesis_thymus.py` | `Hexad-Engine/test_fail_closed_persistence.py` · `Hexad-Engine/test_audit_fixes.py` |
| Nessuna auto-autorizzazione MCP (override, refresh, intento nel prompt) | `Hexad-Engine/hexad_mcp.py` + `Hexad-Engine/hexad_guardian.py` | `Hexad-Engine/test_sprint_c_mcp_hardening.py` · `Hexad-Engine/test_cybernetic_sprint_b_attacks.py` |
| HEXAD 2.0: richieste firmate, anti-replay, anti-DoS, quarantena, REVOKED permanente | `Hexad-Engine/cybernetic/` | `Hexad-Engine/test_cybernetic_*.py` · `demo_hexad_2_multiagent.py` |
| Ledger: manomissione, troncamento e svuotamento rilevati; stato sopravvive al riavvio | `Hexad-Engine/cybernetic/ledger.py` + `crypto.py` | `Hexad-Engine/test_cybernetic_sprint_b_attacks.py` · `Hexad-Engine/test_sprint_c_mcp_hardening.py` |
| `demon_pipeline` standalone: gate fail-closed, solo azioni in allowlist via argv `shell=False`, nessun comando distruttivo | `Demon-Engine/demon_gateway.py` + `demon_safe_actuator.py` | `Demon-Engine/test_demon_pipeline_security.py` |
| Motori importati solo dalle cartelle root (nessuna copia duplicata) | `Hexad-Engine/engine_paths.py` | `Hexad-Engine/test_mcp_peira_security.py` |

---

## Struttura del Repository

```text
HEXAD/
├── Hexad-Engine/          # Orchestratore HexadOracle, HexadGuardian, server MCP (30 tool) e suite di test
│   ├── cybernetic/        # HEXAD 2.0: keyring, identità, ledger ancorato, gateway multi-agente
│   └── engine_paths.py    # Unica fonte dei percorsi dei motori (cartelle root)
├── Oculus-Engine/         # Scansione AST e topologia simboli
├── Coris-Engine/          # Telemetria, filtraggio contesto e LunarEngine
├── Anima-Engine/          # Ranking candidati e navigazione Daedalus
├── Mneme-Engine/          # Stabilità Lyapunov e memoria anomalie NemesisThymus
├── Demon-Engine/          # Action Gate deterministico (firme MITRE + perimetro workspace)
├── Peira-Engine/          # Esecuzione sandboxed argv (shell=False) e validazione evidenze
├── hexad-platform/        # Piattaforma UI React/TypeScript + Antigravity Bridge (porta 5174)
├── brand_identity_v1/     # Asset ufficiali SVG e linee guida del brand HEXAD
├── demo_hexad_audit.py    # Demo deterministica riproducibile (4 pilastri)
├── demo_hexad_2_multiagent.py # Demo HEXAD 2.0 multi-agente (5 pilastri)
├── launch_hexad.pyw       # Launcher App Desktop Windows (1 clic, senza console)
├── installa_app_desktop.bat # Installer portatile collegamenti Desktop/Menu Start
├── hexad_desktop.ico      # Icona Windows multi-risoluzione (16..256 px)
├── .mcp.json              # Configurazione MCP pronta all'uso
├── requirements.txt       # Dipendenze core (numpy, pytest)
└── LICENSE                # Licenza MIT
```

---

## Brand Identity & Licenza

- Gli asset vettoriali ufficiali approvati (versioni scure, chiare e monocromatiche per HEXAD e tutti i 6 motori) sono disponibili in [`brand_identity_v1/svg_distribution/`](brand_identity_v1/svg_distribution/) insieme alle linee guida in [`brand_identity_v1/BRAND_GUIDELINES.md`](brand_identity_v1/BRAND_GUIDELINES.md).
- Rilasciato sotto licenza **[MIT License](LICENSE)**.
