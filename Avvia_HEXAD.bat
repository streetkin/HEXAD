@echo off
setlocal
cd /d "%~dp0"
title HEXAD — Avvio Piattaforma e Ponte Antigravity

echo.
echo  =========================================================
echo    HEXAD — Deterministic Governance ^& AI Workspace
echo  =========================================================
echo.
echo  [1/3] Avvio Ponte Locale Antigravity (porta 5174)...
start "HEXAD Bridge (5174)" /min cmd /c "python "%~dp0hexad-platform\bridge\antigravity_bridge_server.py""

echo  [2/3] Avvio Piattaforma HEXAD (porta 5173)...
start "HEXAD Platform (5173)" /min cmd /c "cd /d "%~dp0hexad-platform" && npm run dev"

echo  [3/3] Attesa inizializzazione server...
timeout /t 3 /nobreak >nul

echo  Apertura di http://127.0.0.1:5173/ nel browser...
start "" "http://127.0.0.1:5173/"
echo.
echo  HEXAD avviato. Puoi chiudere questa finestra.
timeout /t 2 /nobreak >nul
endlocal
