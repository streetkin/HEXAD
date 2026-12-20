# HEXAD Platform — Design v2 (10 novembre 2026)

Nuovo design e layout dell'interfaccia. Logica, dati, chiavi di salvataggio e `data-testid` esistenti sono invariati.

## Cosa cambia per chi usa la piattaforma

- **Menu** in tre gruppi (Lavoro, Insieme, Sistema) con la nuova pagina **Collegamenti**. Su mobile diventa una riga scorrevole sotto il logo.
- **La mia giornata**: riquadro della sessione con timer grande; nota rapida sopra al filo del lavoro; a destra documenti, consegne recenti e un riepilogo compatto di Antigravity che porta a Collegamenti.
- **Collegamenti**: strumenti AI, "Simula attività AI" e pannello completo del ponte Antigravity (prima nella colonna destra di "La mia giornata").
- **Team** a schede, con l'ultima consegna apribile; **Report** con barra attivo/pausa per progetto.
- **Timer della sessione** sempre visibile in alto nelle altre pagine: un clic riporta a "La mia giornata".
- **Tema chiaro** (bianco grigio caldo) dal pulsante in alto a destra. La scelta è salvata nel browser (`hexad_theme`), predefinito scuro.
- Esito degli strumenti in italiano ("Completato", "In corso", ...); il valore tecnico resta in `data-outcome` e nel suggerimento al passaggio del mouse.

## File modificati

- `src/App.tsx`, `src/index.css`, `src/types.ts` (`NavSectionId` include `connections`).
- `verification/verify_platform_v2.py`, `verify_la_mia_giornata_v4.py`, `verify_antigravity_bridge.py`: aggiunti solo i clic di navigazione verso Collegamenti dove il test usa il pannello Antigravity o "Simula attività AI".

Nuovi `data-testid`: `nav-connections`, `btn-open-connections`, `topbar-session-pill`, `btn-toggle-theme`.

## Stato delle verifiche

- `npm run typecheck` e `npm run build`: superati.
- `verify_platform_v2.py`: 21 controlli su 21 superati (eseguito su una copia, senza ponte).
- `verify_la_mia_giornata_v4.py` e `verify_antigravity_bridge.py`: adattati ma **non eseguiti per intero**, perché richiedono il ponte Antigravity reale in ascolto sulla porta 5174. Da rieseguire sul computer con il ponte attivo.

## Ripristino

Gli originali pre-redesign sono nella cronologia Git (commit `574f848`); la copia locale `_backup_pre_design_v2/` non è più tracciata.
