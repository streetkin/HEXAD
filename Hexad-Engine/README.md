# HEXAD Engine

**Orchestratore deterministico di governance, invarianza AST e controllo degli effetti incerti per agenti AI.**

`Hexad-Engine` è il nucleo operativo del workspace HEXAD: coordina `HexadGuardian`, `DemonActionGate`, `PeiraEngine`, `NemesisThymusEngine` e i moduli euristici ausiliari, esponendo sia un'API Python (`HexadOracle`) sia un server **MCP stdio** unificato (`hexad_mcp.py`).

---

## 1. Architettura e Flusso di Controllo

```mermaid
flowchart LR
    Call["Proposta / Intento Agente"] --> Guard["HexadGuardian\n(AST Lock & Constant Drift)"]
    Guard --> Thymus["NemesisThymusEngine\n(Regex Anomaly Memory)"]
    Thymus --> Gate["DemonActionGate\n(MITRE + Workspace Perimeter)"]
    Gate -- "BLOCK" --> Stop["Arresto Fail-Closed"]
    Gate -- "ALLOW" --> Auth["Auth Hook Pre-Write\n(Obbligatorio in modalità governata)"]
    Auth -- "ALLOW" --> Peira["PeiraEngine\n(argv shell=False + JSON Evidence Validator)"]
    Peira -- "OUTCOME_UNKNOWN" --> Recon["Sonda READ_PROBE"]
    Recon -- "Non provato / Non idempotente" --> Freeze["HEXAD_HALTED_UNRESOLVED_OUTCOME"]
    Recon -- "Verificato" --> Ok["VERIFIED_COMPLETION"]
    Peira -- "Verificato" --> Ok
```

---

## 2. Separazione dei Componenti

### Core Deterministico Certificabile
- **`hexad_guardian.py` (`HexadGuardian`)**:
  - Hashing strutturale AST di classi, funzioni e costanti di modulo (`.hexad/invariants.json`).
  - Verifica pre-scrittura con verdetti graduati: `REJECTED_AUTHOR_VIOLATION`, `APPROVED_CONSTANT_DRIFT_REVIEW`, `APPROVED_SAFE_EXTENSION`, `APPROVED_SOVEREIGN_OVERRIDE`.
  - Canonicalizzazione percorsi anti path-traversal e quarantena anti-regressione (`.hexad/antibodies.json`).
- **`hexad_core.py` (`HexadOracle`) + `engines/Peira-Engine/peira_engine.py` (`PeiraEngine`)**:
  - Macchina a stati per operazioni con effetti incerti: `OPERATION_NOT_STARTED`, `OUTCOME_UNKNOWN`, `VERIFIED_COMPLETION`, `UNVALIDATED_COMPLETION`.
  - Auth hook fail-closed prima di ogni scrittura/retry in modalità governata.
  - Riconciliazione tramite `READ_PROBE` e congelamento in `HEXAD_HALTED_UNRESOLVED_OUTCOME` se l'esito non è dimostrabile su servizi non idempotenti.
  - Esecuzione strutturata tramite lista `argv: List[str]` (`shell=False`) con guard `allow_shell=False`.
- **`engines/Demon-Engine/demon_action_gate.py` (`evaluate_command`)**:
  - Barriera deterministica pre-esecuzione (firme distruttive MITRE ATT&CK + perimetro workspace + override server-side via `HEXAD_AUTHORIZED_OVERRIDE_RULES`).
- **`engines/Mneme-Engine/nemesis_thymus.py` (`NemesisThymusEngine`)**:
  - Memoria persistente di pattern bloccati su `.hexad/thymus_antibodies.json` (separata da `.hexad/antibodies.json`).
- **`hexad_mcp.py`**:
  - Server MCP JSON-RPC 2.0 su `stdio` con 29 tool registrati.

### Moduli Euristici / Sperimentali (`engines/` e `lunar_engine.py`)
Caricati condizionalmente da `HexadOracle` per scoring, compressione o prototipazione:
- `OculusEngine` (AST scan + compressione reale `1 - comp/orig`), `CorisEngine` / `PolypusEngine` (indice di stress euristico + filtraggio contesto), `AnimaEngine` (ranking $O(N)$ pesato), `MnemeEngine` (contrazione quadratica NumPy), `LunarEngine` (reset deterministico con wall-time reale), `DaedalusEngine` (BFS griglia 2D) e moduli ausiliari (`prometheus`, `chronos`, `nous`, `keryx`, `myia`, `self_awareness`).

---

## 3. Matrice Claim → Modulo → Test

| Garanzia | Modulo | Test di verifica |
| :--- | :--- | :--- |
| Protezione invarianti AST, costanti e path-traversal | `hexad_guardian.py` | `test_hexad.py` |
| Gestione effetti incerti, auth fail-closed, riconciliazione, no blind retry | `hexad_core.py` + `engines/Peira-Engine/peira_engine.py` | `test_uncertain_effects_control.py` |
| Esecuzione sicura `argv` (`shell=False`) e rifiuto `allow_shell=False` | `engines/Peira-Engine/peira_engine.py` + `hexad_core.py` | `test_p0_regressions.py` |
| Nessuna collisione tra `.hexad/antibodies.json` e `.hexad/thymus_antibodies.json` | `hexad_guardian.py` + `engines/Mneme-Engine/nemesis_thymus.py` | `test_p0_regressions.py` |
| Integrità JSON-RPC di tutti i 29 tool MCP | `hexad_mcp.py` | `audit_all_mcp_tools.py` + `test_p0_regressions.py` |
| Calibrazione, quarantena fratture semantiche e bootstrap motori | `hexad_core.py` | `test_all_integrated_engines.py`, `test_calibration_and_repair.py`, `test_semantic_fracture_antibodies.py`, `test_myia_heuristic_calibration_trigger.py` |

---

## 4. Installazione, Test e Server MCP

```bash
pip install -r requirements.txt

# Test suite di Hexad-Engine
python -m pytest -q

# Audit completo dei 29 tool MCP
python audit_all_mcp_tools.py
```

### Configurazione Client MCP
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

---

## Licenza
MIT License (vedi `LICENSE`).
