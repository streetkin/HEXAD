# Regole Operative di Progetto — HEXAD

Questo progetto è gestito e protetto da **HEXAD** in sinergia con l'arsenale **BLOODER**.

## 1. Verifica Identità Progetto (Obbligatoria al Primo Messaggio)
- Progetto registrato: **HEXAD**
- Cartella collegata: la radice di questo repository (percorso locale in `.hexad/project_manifest.json`, non tracciato)
- Leggi `.hexad/project_manifest.json` e conferma subito all'utente che la cartella aperta corrisponde al progetto collegato in HEXAD.

## 2. Onboarding Guidato (Primo Messaggio dell'Utente)
Quando l'utente descrive cosa vuole costruire (anche in modo informale o rapido):
1. Rispondi in modo chiaro e concreto spiegando l'approccio migliore.
2. Consulta **BLOODER** (`blooder_recommend` se il server MCP `blooder` è attivo) per individuare le skill, gli script e le best practice dello stack tecnologico richiesto.
3. Proponi **4–6 regole iniziali chiare** per questo progetto (architettura, design, sicurezza, file/logiche inviolabili) e, se il lavoro è ampio, proponi una **squadra multi-agente** coordinata sotto supervisione HEXAD.
4. Appena l'utente conferma le regole, salvale nella skill/configurazione del progetto e sigilla il codice core con `hexad_bootstrap_project`.

## 3. Supervisione Deterministica HEXAD (Sempre Attiva)
- Prima di modificare funzioni o logiche esistenti, verifica sempre con `hexad_verify_author_invariance`.
- Prima di eseguire comandi shell potenzialmente mutanti o distruttivi, verifica con `demon_action_gate`.
- Registra eventuali pattern vietati o regressioni con `thymus_synthesize_antibody`.
