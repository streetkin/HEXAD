<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand_identity_v1/svg_distribution/hexad/hexad_horizontal_dark_bg.svg" />
    <source media="(prefers-color-scheme: light)" srcset="brand_identity_v1/svg_distribution/hexad/hexad_horizontal_light_bg.svg" />
    <img alt="HEXAD Official Logo" src="brand_identity_v1/svg_distribution/hexad/hexad_horizontal_light_bg.svg" width="420" />
  </picture>

  <h3>Deterministic Governance &amp; Execution Control for AI Agents</h3>

  <p>
    Middleware locale in Python con <strong>server MCP stdio (29 tool)</strong> e <strong>piattaforma di supervisione React/TypeScript</strong> per governare agenti AI autonomi tramite controlli <strong>deterministici, verificabili e fail-closed</strong>.
  </p>

  <p>
    <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-1C1C23?style=flat-square&logo=python&logoColor=F4F1EC" />
    <img alt="MCP JSON-RPC 2.0" src="https://img.shields.io/badge/MCP-29%20Tools%20Verified-B31B35?style=flat-square" />
    <img alt="Tests" src="https://img.shields.io/badge/Pytest-121%20Passed%20%7C%2034%20Subtests-2E9E6E?style=flat-square" />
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

**HEXAD** si colloca tra l'agente AI e il progetto locale applicando quattro garanzie verificabili in millisecondi: **protezione AST del codice dell'autore**, **barriera pre-esecuzione su comandi**, **gestione fail-closed degli effetti incerti** e **memoria persistente delle anomalie**.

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
    Agent["Agente AI / Client MCP (Antigravity, Claude Code, Cursor)"] --> MCP["Hexad-Engine/hexad_mcp.py (Server MCP stdio, 29 tool)"]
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
| **Author Invariance** | `Hexad-Engine/hexad_guardian.py` | Calcola hash strutturali AST di classi, funzioni e costanti di modulo (`.hexad/invariants.json`). Blocca mutazioni non autorizzate, segnala drift di costanti per revisione, respinge path-traversal fuori workspace e mantiene quarantena anti-regressione (`.hexad/antibodies.json`). |
| **Deterministic Action Gate** | `Demon-Engine/demon_action_gate.py` | Blocco pre-esecuzione basato su regole esplicite (firme MITRE ATT&CK `T1485`, `T1490`, `T1529`, `T1561`, `T1059`, `T1112`, `T1222`, `T1499`) e verifica del perimetro workspace. Override ammessi solo via variabile d'ambiente server-side (`HEXAD_AUTHORIZED_OVERRIDE_RULES`) e mai su regole catastrofiche. |
| **Uncertain-Effects Control** | `Hexad-Engine/hexad_core.py` + `Peira-Engine/peira_engine.py` | Distingue `OPERATION_NOT_STARTED`, `OUTCOME_UNKNOWN`, `VERIFIED_COMPLETION` e `UNVALIDATED_COMPLETION`. Impone auth hook fail-closed, validazione semantica stretta dell'evidenza JSON e congelamento in `HEXAD_HALTED_UNRESOLVED_OUTCOME` senza retry ciechi su servizi non idempotenti. |
| **Safe Subprocess Execution** | `Peira-Engine/peira_engine.py` | Esecuzione strutturata tramite lista `argv: List[str]` con `shell=False` (immune a command injection da metacaratteri shell) e flag `allow_shell=False` fail-closed. |
| **Persistent Anomaly Memory** | `Mneme-Engine/nemesis_thymus.py` | Scanner regex persistente su `.hexad/thymus_antibodies.json`, isolato dallo storage di `HexadGuardian` (zero collisioni di schema). |
| **Unified MCP Server** | `Hexad-Engine/hexad_mcp.py` | Server JSON-RPC 2.0 su `stdio` con 29 tool registrati, supporto completo al lifecycle MCP (`initialize`, `ping`, `tools/list`, `tools/call`, `resources/list`, `prompts/list`) e gestione errori fail-fast. |

### 2. Moduli Euristici e Sperimentali (ricerca / supporto)
Funzionanti e coperti da test come componenti di scoring, indicizzazione e prototipazione (non prove formali di fisica o sicurezza crittografica):
- **`OculusEngine`** (`Oculus-Engine/oculus_engine.py`): scansione AST Python, selezione di snippet focali e misura reale della riduzione caratteri.
- **`CorisEngine` / `PolypusEngine`** (`Coris-Engine/`): indice euristico di stress operativo, filtraggio del contesto e memoria pattern locale.
- **`AnimaEngine`** (`Anima-Engine/anima_engine.py`): ranking $O(N)$ di rami candidati pesato su entropie fornite dal chiamante.
- **`MnemeEngine`** (`Mneme-Engine/mneme_engine.py`): verifica quadratica di contrazione lineare e regolarizzazione matriciale con NumPy.
- **`LunarEngine`** (`Hexad-Engine/lunar_engine.py`): reset deterministico di vettori di stato con misurazione reale del wall-time.
- **`DaedalusEngine`** (`Anima-Engine/daedalus_engine.py`): BFS + flood-fill su griglia 2D `24x24` (sperimentale).

### 3. Piattaforma UI & Bridge Antigravity (`hexad-platform/`)
Applicazione frontend in **React 18 + TypeScript + Vite** (`hexad-platform/`) dotata di **ponte locale in sola lettura** (`hexad-platform/bridge/antigravity_bridge_server.py`, porta `5174`) che raccoglie in tempo reale le tracce dalle sessioni **Antigravity** (`transcript.jsonl`) e le mostra nella timeline operativa. Tutti i dettagli sono documentati in [`hexad-platform/README.md`](hexad-platform/README.md).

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

### 3. Suite completa di test automatici (121 test, 34 subtest)
```bash
python -m pytest -q
```

### 4. Audit live del server MCP (29 tool)
```bash
python Hexad-Engine/audit_all_mcp_tools.py
```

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
| Tutti i 29 tool MCP + lifecycle JSON-RPC verificati end-to-end | `Hexad-Engine/hexad_mcp.py` | `Hexad-Engine/audit_all_mcp_tools.py` · `Hexad-Engine/test_p0_regressions.py` |

---

## Struttura del Repository

```text
HEXAD/
├── Hexad-Engine/          # Orchestratore HexadOracle, HexadGuardian, server MCP (29 tool) e suite di test
├── Oculus-Engine/         # Scansione AST e topologia simboli
├── Coris-Engine/          # Telemetria e filtraggio contesto
├── Anima-Engine/          # Ranking candidati e navigazione Daedalus
├── Mneme-Engine/          # Stabilità Lyapunov e memoria anomalie NemesisThymus
├── Demon-Engine/          # Action Gate deterministico (firme MITRE + perimetro workspace)
├── Peira-Engine/          # Esecuzione sandboxed argv (shell=False) e validazione evidenze
├── hexad-platform/        # Piattaforma UI React/TypeScript + Antigravity Bridge (porta 5174)
├── brand_identity_v1/     # Asset ufficiali SVG e linee guida del brand HEXAD
├── demo_hexad_audit.py    # Demo deterministica riproducibile in 60 secondi
├── .mcp.json              # Configurazione MCP pronta all'uso
├── requirements.txt       # Dipendenze core (numpy, pytest)
└── LICENSE                # Licenza MIT
```

---

## Brand Identity & Licenza

- Gli asset vettoriali ufficiali approvati (versioni scure, chiare e monocromatiche per HEXAD e tutti i 6 motori) sono disponibili in [`brand_identity_v1/svg_distribution/`](brand_identity_v1/svg_distribution/) insieme alle linee guida in [`brand_identity_v1/BRAND_GUIDELINES.md`](brand_identity_v1/BRAND_GUIDELINES.md).
- Rilasciato sotto licenza **[MIT License](LICENSE)**.
