#!/usr/bin/env python3
"""
HEXAD Platform — Local Antigravity Bridge Service (Port 5174) — v2
==================================================================
Servizio locale in sola lettura che collega la fonte documentata di Antigravity 2.0
(`transcript.jsonl` + `transcript_full.jsonl`) con `hexad-platform`.

Correzioni e garanzie implementate (v2):
1. Persistenza multi-conversazione e resilienza a letture parziali/rotazioni:
   - `sync_from_transcript` aggiorna `store["eventsById"]` in modalità merge/upsert
     senza MAI sovrascrivere o cancellare gli eventi acquisiti da altre conversazioni
     o da letture precedenti (anche se il file transcript viene ruotato, troncato
     o diventa temporaneamente non disponibile).
   - Gli ID degli eventi usano l'identificativo completo della conversazione:
     `agy-<conversationId>-step-<stepIndex>-...`.
2. Fedeltà degli stati di esito e correlazione esplicita:
   - `summarize_generic_outcome` NON converte mai stati sconosciuti o intermedi in `DONE`.
   - Stati supportati e preservati:
     * `DONE`: completato con successo confermato nel passo `GENERIC`.
     * `ERROR`: errore o cancellazione confermata nel passo `GENERIC`.
     * `IN_PROGRESS`: chiamata allo strumento registrata in `PLANNER_RESPONSE`, in attesa del passo `GENERIC` (o `GENERIC.status` in `IN_PROGRESS` / `PENDING`).
     * `RUNNING_ASYNC`: comando avviato in background (`Tool is running as a background task with task id: ...`); distingue l'avvio del processo dalla sua conclusione effettiva (che arriva in un successivo passo `SYSTEM_MESSAGE`).
     * `UNKNOWN(<status>)`: qualsiasi stato non standard presente nel transcript viene conservato esplicitamente.
     * `UNCORRELATED`: quando allo step `idx + 1 + tc_i` è presente un passo di tipo diverso da `GENERIC` (poiché `transcript.jsonl` non espone un `tool_call_id` esplicito nei passi `GENERIC`, la correlazione posizionale non è verificabile in quel caso e viene dichiarato `UNCORRELATED`).
3. Misurazione separata dei tempi e del ritardo di acquisizione:
   - `originTimestampMs`: inizio dell'operazione (`created_at` dello step in `transcript.jsonl`).
   - `sourceAvailableTimestampMs`: istante in cui l'evento/esito è diventato disponibile nella fonte (`Completed At` del passo `GENERIC` quando presente, altrimenti istante di scrittura/rilevamento della riga nel file).
   - `receivedTimestampMs`: istante di prima acquisizione dell'evento/esito nel ponte locale.
   - `ingestionLagMs`: `max(0, receivedTimestampMs - sourceAvailableTimestampMs)` (ritardo tra disponibilità nella fonte e ricezione nel ponte, distinto dal timestamp di inizio operazione).
4. Distinzione rigorosa tra:
   - `bridgeReachable` (ponte raggiungibile),
   - `transcriptExists` / `sourceAvailable` (fonte disponibile su disco),
   - `collectionActive` / `effectiveCollectionWorking` (raccolta attiva e funzionante: se il transcript è assente, l'attivazione viene rifiutata con errore esplicito e `effectiveCollectionWorking` è `False`).
"""

from __future__ import annotations

import argparse
import copy
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

if os.name == "nt":
    import msvcrt
else:
    import fcntl

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 5174

BRIDGE_DIR = Path(__file__).resolve().parent
DEFAULT_STORE_PATH = BRIDGE_DIR / "bridge_store.json"
DEFAULT_APP_DATA_DIR = Path(
    os.environ.get("ANTIGRAVITY_APP_DATA_DIR", str(Path.home() / ".gemini" / "antigravity"))
)
DEFAULT_CONVERSATION_ID = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")
DEFAULT_WORKSPACE_PATH = os.environ.get(
    "HEXAD_WORKSPACE_DIR", str(BRIDGE_DIR.parents[1])
)

# Configurazione runtime (personalizzabile nei test con fixture sintetiche)
RUNTIME_CONFIG: dict = {
    "store_path": DEFAULT_STORE_PATH,
    "app_data_dir": DEFAULT_APP_DATA_DIR,
    "custom_transcript_dir": None,  # Se impostato, cerca <custom_transcript_dir>/<conv_id>/transcript.jsonl
    "lock_fh": None,
    "session_token": None,  # Generato all'avvio (secrets.token_urlsafe(32)), mai persistito
    "allowed_roots": None,  # Lista di Path; None = HEXAD_ALLOWED_ROOTS o default (Desktop, Documenti, workspace)
}

# =============================================================================
# SICUREZZA HTTP: Host/Origin locali, token di sessione, radici consentite
# =============================================================================
TOKEN_HEADER = "X-Hexad-Token"
SESSION_TOKEN_PATH = "/api/session-token"
MAX_BODY_BYTES = 8 * 1024 * 1024
_LOCAL_HOSTNAMES = ("127.0.0.1", "localhost", "[::1]")
_ALLOWED_ORIGIN_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$", re.IGNORECASE)


def get_session_token() -> str:
    """Token di sessione del processo: generato una sola volta, confrontato in tempo costante."""
    if not RUNTIME_CONFIG.get("session_token"):
        RUNTIME_CONFIG["session_token"] = secrets.token_urlsafe(32)
    return RUNTIME_CONFIG["session_token"]


def is_allowed_origin(origin: str | None) -> bool:
    return bool(origin) and bool(_ALLOWED_ORIGIN_RE.match(origin.strip()))


def is_allowed_host(host_header: str | None, port: int) -> bool:
    """Difesa da DNS rebinding: l'Host deve essere esattamente un nome locale con la porta del ponte."""
    if not host_header:
        return False
    return host_header.strip().lower() in {f"{h}:{port}" for h in _LOCAL_HOSTNAMES}


def get_allowed_roots() -> list[Path]:
    configured = RUNTIME_CONFIG.get("allowed_roots")
    if configured is None:
        env_roots = os.environ.get("HEXAD_ALLOWED_ROOTS", "").strip()
        if env_roots:
            configured = [Path(r) for r in env_roots.split(os.pathsep) if r.strip()]
        else:
            configured = [Path.home() / "Desktop", Path.home() / "Documents", Path(DEFAULT_WORKSPACE_PATH)]
    roots: list[Path] = []
    for r in configured:
        try:
            rp = Path(r).expanduser().resolve()
        except Exception:
            continue
        if rp.is_dir() and rp not in roots:
            roots.append(rp)
    return roots


def is_within_allowed_roots(path: Path) -> bool:
    try:
        rp = Path(path).expanduser().resolve()
    except Exception:
        return False
    return any(rp == root or root in rp.parents for root in get_allowed_roots())

# Stato di leggibilità dell'archivio e timestamp volatili di polling (non riscrivono il disco a vuoto)
STORE_STATE: dict = {
    "readable": True,
    "status": "OK",  # "OK" | "ABSENT_INITIALIZED" | "CORRUPTED_UNREADABLE"
    "error": None,
    "lastPollAtMs": None,
    "lastSyncByConv": {},
    "writeCount": 0,
}

LOCK = threading.Lock()
STOP_BG_THREAD = threading.Event()


def now_ms() -> int:
    return int(time.time() * 1000)


def parse_iso_to_ms(iso_str: str | None, fallback_ms: int | None = None) -> int | None:
    if not iso_str or not isinstance(iso_str, str):
        return fallback_ms
    try:
        cleaned = iso_str.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(cleaned)
        return int(dt.timestamp() * 1000)
    except Exception:
        return fallback_ms


def sanitize_conv_id(conversation_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9\-_]", "", (conversation_id or "").strip())


def get_transcript_paths(conversation_id: str) -> tuple[Path, Path]:
    safe_conv = sanitize_conv_id(conversation_id) or DEFAULT_CONVERSATION_ID
    custom_dir = RUNTIME_CONFIG.get("custom_transcript_dir")
    if custom_dir:
        base = Path(custom_dir) / safe_conv
        return base / "transcript.jsonl", base / "transcript_full.jsonl"
    app_data = Path(RUNTIME_CONFIG["app_data_dir"])
    logs_dir = app_data / "brain" / safe_conv / ".system_generated" / "logs"
    return logs_dir / "transcript.jsonl", logs_dir / "transcript_full.jsonl"


def read_transcript_steps(conversation_id: str) -> tuple[bool, list[dict], int | None]:
    """
    Legge gli step dal transcript della conversazione indicata.
    Restituisce (transcript_exists, steps, file_mtime_ms).
    Non solleva eccezioni in caso di lettura parziale o riga incompleta durante un append.
    """
    compact_path, full_path = get_transcript_paths(conversation_id)
    if not compact_path.exists():
        return False, [], None

    try:
        file_mtime_ms = int(compact_path.stat().st_mtime * 1000)
        with open(compact_path, "r", encoding="utf-8", errors="replace") as f:
            compact_lines = f.readlines()
    except Exception:
        return False, [], None

    full_lines: list[str] | None = None
    steps: list[dict] = []

    for idx, raw_line in enumerate(compact_lines):
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            # Riga parziale durante scrittura concorrente: ignorala senza perdere il resto
            continue

        if not isinstance(obj, dict):
            continue

        if obj.get("truncated_fields") and full_path.exists():
            if full_lines is None:
                try:
                    with open(full_path, "r", encoding="utf-8", errors="replace") as ff:
                        full_lines = ff.readlines()
                except Exception:
                    full_lines = []
            if full_lines and idx < len(full_lines):
                try:
                    full_obj = json.loads(full_lines[idx].strip())
                    if isinstance(full_obj, dict) and full_obj.get("step_index") == obj.get("step_index"):
                        obj = full_obj
                except Exception:
                    pass

        steps.append(obj)

    return True, steps, file_mtime_ms


def clean_user_prompt(raw_content: str) -> str:
    if not raw_content:
        return ""
    m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", raw_content, flags=re.DOTALL)
    return m.group(1).strip() if m else raw_content.strip()


def unwrap_arg(val):
    if isinstance(val, str):
        s = val.strip()
        if (s.startswith('"') and s.endswith('"')) or s in ("true", "false", "null"):
            try:
                return json.loads(s)
            except Exception:
                return s.strip('"')
        try:
            if s.isdigit():
                return int(s)
        except Exception:
            pass
    return val


def parse_generic_timestamps(raw_content: str) -> tuple[int | None, int | None]:
    """
    Estrae `Created At` e `Completed At` dall'intestazione del passo GENERIC, se presenti.
    """
    created_ms: int | None = None
    completed_ms: int | None = None
    if not raw_content:
        return None, None
    for ln in raw_content.splitlines()[:5]:
        s = ln.strip()
        if s.startswith("Created At:"):
            iso_val = s.replace("Created At:", "", 1).strip()
            created_ms = parse_iso_to_ms(iso_val, None)
        elif s.startswith("Completed At:"):
            iso_val = s.replace("Completed At:", "", 1).strip()
            completed_ms = parse_iso_to_ms(iso_val, None)
    return created_ms, completed_ms


def summarize_generic_outcome(
    raw_content: str,
    raw_status: str | None,
) -> tuple[str, str, list[str], str | None]:
    """
    Analizza il passo GENERIC senza MAI forzare stati diversi da DONE/ERROR a DONE.
    Restituisce:
      (outcome_state, summary_text, affected_files, async_task_id)

    Stati possibili:
      - 'RUNNING_ASYNC': il tool ha avviato un task in background (non è ancora concluso!).
      - 'DONE': completato con `status == "DONE"` (e non in background).
      - 'ERROR': fallito con `status == "ERROR"`.
      - 'IN_PROGRESS': `status` in ("IN_PROGRESS", "RUNNING", "PENDING").
      - 'UNKNOWN(<raw_status>)': stato sconosciuto o non previsto, preservato fedelmente.
    """
    status_str = str(raw_status).strip() if raw_status is not None else ""
    text = raw_content or ""

    # Verifica se si tratta dell'avvio di un comando asincrono in background
    m_bg = re.search(
        r"Tool is running as a background task with task id:\s*([^\s\r\n]+)",
        text,
    )
    async_task_id = m_bg.group(1).strip() if m_bg else None

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    summary_parts: list[str] = []
    files_found: list[str] = []

    for ln in lines:
        if ln.startswith("Created At:") or ln.startswith("Completed At:"):
            continue
        if (
            ln.startswith("Exit code ")
            or ln.startswith("Created file")
            or ln.startswith("Overwrote file")
            or ln.startswith("Made ")
            or ln.startswith("Showing lines ")
            or ln.startswith("Command exited with code")
            or ln.startswith("Tool is running as a background task")
        ):
            summary_parts.append(ln)
            for m in re.finditer(r"([a-zA-Z]:[\\/][^\s\"']+)", ln):
                files_found.append(os.path.normpath(m.group(1).rstrip(".,;)")))
        elif len(summary_parts) < 2 and not ln.startswith("Standard Output:") and not ln.startswith("YOU MUST TAKE"):
            summary_parts.append(ln[:180])

    if async_task_id:
        outcome_state = "RUNNING_ASYNC"
        summary_text = (
            f"Avvio processo asincrono in background (task `{async_task_id}`): "
            f"operazione avviata ma non ancora conclusa."
        )
        return outcome_state, summary_text, files_found, async_task_id

    if status_str == "DONE":
        outcome_state = "DONE"
    elif status_str == "ERROR":
        outcome_state = "ERROR"
    elif status_str in ("IN_PROGRESS", "RUNNING", "PENDING"):
        outcome_state = "IN_PROGRESS"
    elif not status_str:
        outcome_state = "UNKNOWN(missing_status)"
    else:
        outcome_state = f"UNKNOWN({status_str})"

    summary_text = (
        " · ".join(summary_parts[:2])
        if summary_parts
        else f"Stato registrato nella fonte: {outcome_state}"
    )
    return outcome_state, summary_text, files_found, None


def parse_system_task_completion(raw_content: str) -> tuple[str | None, str, str]:
    """
    Riconosce nei passi SYSTEM_MESSAGE la conclusione o cancellazione di un task asincrono:
    es. `Task id "..." finished with result: Command exited with code 0.`
    oppure `Task id "..." was canceled with result: ...`
    """
    if not raw_content:
        return None, "UNKNOWN", ""
    m_fin = re.search(
        r'Task id "([^"]+)"\s+(finished|was canceled)\s+with result:\s*(.*)',
        raw_content,
        flags=re.DOTALL,
    )
    if not m_fin:
        return None, "UNKNOWN", ""
    task_id = m_fin.group(1).strip()
    verb = m_fin.group(2).strip()
    rest = m_fin.group(3).strip()
    first_line = rest.splitlines()[0].strip() if rest else ""
    if verb == "was canceled":
        return task_id, "CANCELED", first_line or "Task asincrono terminato/annullato."
    if "exited with code 0" in first_line:
        return task_id, "DONE", first_line
    if "exited with code" in first_line:
        return task_id, "ERROR", first_line
    return task_id, "DONE", first_line or "Task asincrono completato."


def extract_tool_details(tc: dict) -> tuple[str, str, list[str]]:
    name = str(tc.get("name") or "tool")
    raw_args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
    args = {k: unwrap_arg(v) for k, v in raw_args.items()}
    affected: list[str] = []

    path_val = args.get("Path") or args.get("TargetFile") or args.get("File")
    if isinstance(path_val, str) and path_val.strip():
        affected.append(os.path.normpath(path_val.strip()))

    if name == "write_file":
        bname = os.path.basename(affected[0]) if affected else "file"
        desc = f"Scrittura file `{bname}` ({affected[0] if affected else ''})"
    elif name == "edit_file":
        bname = os.path.basename(affected[0]) if affected else "file"
        desc = f"Modifica file `{bname}` ({affected[0] if affected else ''})"
    elif name == "read_file":
        bname = os.path.basename(affected[0]) if affected else "file"
        start_ln = args.get("StartLine")
        end_ln = args.get("EndLine")
        range_str = f" (righe {start_ln}-{end_ln})" if start_ln or end_ln else ""
        desc = f"Lettura file `{bname}`{range_str}"
    elif name == "run_command":
        summary = args.get("toolSummary") or "Comando terminale"
        cmd = str(args.get("CommandLine") or "").strip()
        short_cmd = cmd if len(cmd) <= 140 else cmd[:140] + "…"
        is_daemon = bool(args.get("IsDaemon"))
        daemon_tag = " [IsDaemon=true]" if is_daemon else ""
        desc = f"Esecuzione comando{daemon_tag} — {summary}: `{short_cmd}`"
    elif name == "manage_task":
        action = args.get("Action") or "status"
        t_id = args.get("TaskId") or ""
        desc = f"Gestione task background (`{action}`{' su ' + str(t_id) if t_id else ''})"
    else:
        desc = f"Chiamata strumento `{name}`"

    return name, desc, affected


def default_store() -> dict:
    return {
        "version": 2,
        "binding": {
            "active": False,
            "sessionId": None,
            "projectId": None,
            "taskId": None,
            "conversationId": DEFAULT_CONVERSATION_ID,
            "workspacePath": DEFAULT_WORKSPACE_PATH,
            "collectionStartedAtMs": None,
            "collectionStoppedAtMs": None,
            "minStepIndex": None,
            "lastError": None,
        },
        "windows": [],
        "eventsById": {},
        "statsByConversation": {},
        "stats": {
            "lastSeenStepIndex": -1,
            "ignoredOutOfWindowCount": 0,
            "ingestedEventsCount": 0,
            "lastPollAtMs": None,
        },
    }


def _resolve_event_acquisition_mode(ev: dict, windows: list[dict]) -> str:
    """
    Determina la modalità di acquisizione (`acquisitionMode`) di un evento:
    - Se l'evento possiede già `acquisitionMode` valido (`prospective_live` | `historical_import`), lo conserva
      senza mai trasformare retroattivamente un'importazione storica in evento live.
    - Altrimenti ricostruisce la provenienza cercando una finestra registrata in `windows`
      per la stessa conversazione (`conversationId`) e `stepIndex` (`minStepIndex <= stepIndex <= maxStepIndex`).
    - Se nessuna finestra registrata consente di ricostruirla con certezza, restituisce `'undetermined'`.
    """
    existing_mode = ev.get("acquisitionMode")
    if existing_mode in ("prospective_live", "historical_import"):
        return existing_mode

    conv_id = sanitize_conv_id(str(ev.get("conversationId") or ""))
    step_idx = ev.get("stepIndex")
    if conv_id and isinstance(step_idx, int):
        for w in windows:
            w_conv = sanitize_conv_id(str(w.get("conversationId") or ""))
            if w_conv != conv_id:
                continue
            min_idx = w.get("minStepIndex", 0)
            max_idx = w.get("maxStepIndex")
            if step_idx >= min_idx and (max_idx is None or step_idx <= max_idx):
                w_mode = w.get("mode")
                if w_mode in ("prospective_live", "historical_import"):
                    return w_mode
    return "undetermined"


def _reconstruct_missing_provenance(store: dict) -> bool:
    """
    Per tutti gli eventi e le finestre già presenti nello store:
    - Conserva eventi e modalità già note (`prospective_live` | `historical_import`).
    - NON deduce mai `historical_import` dalla presenza di `maxStepIndex`, né `prospective_live`
      dalla sua assenza (poiché anche una finestra live poi chiusa possiede `maxStepIndex`).
    - Per finestre prive di modalità esplicita, ricostruisce `mode` soltanto se esistono nel
      registro eventi appartenenti a quella finestra con `acquisitionMode` già nota e concorde;
      altrimenti lascia la provenienza non determinata (`'undetermined'`).
    Restituisce True se almeno un evento o una finestra è stato aggiornato.
    """
    changed = False
    windows: list[dict] = store.setdefault("windows", [])
    events_by_id: dict[str, dict] = store.setdefault("eventsById", {})

    for w in windows:
        if w.get("mode") in ("prospective_live", "historical_import"):
            continue
        w_conv = sanitize_conv_id(str(w.get("conversationId") or ""))
        w_sess = w.get("sessionId")
        min_idx = w.get("minStepIndex", 0)
        max_idx = w.get("maxStepIndex")
        recorded_modes: set[str] = set()
        if w_conv and isinstance(min_idx, int):
            for ev in events_by_id.values():
                if ev.get("source") != "antigravity_transcript":
                    continue
                ev_conv = sanitize_conv_id(str(ev.get("conversationId") or ""))
                ev_step = ev.get("stepIndex")
                ev_mode = ev.get("acquisitionMode")
                if (
                    ev_conv == w_conv
                    and (not w_sess or ev.get("sessionId") == w_sess)
                    and isinstance(ev_step, int)
                    and ev_step >= min_idx
                    and (max_idx is None or ev_step <= max_idx)
                    and ev_mode in ("prospective_live", "historical_import")
                ):
                    recorded_modes.add(ev_mode)
        inferred_mode = next(iter(recorded_modes)) if len(recorded_modes) == 1 else "undetermined"
        if w.get("mode") != inferred_mode:
            w["mode"] = inferred_mode
            changed = True

    for ev in events_by_id.values():
        if ev.get("source") == "antigravity_transcript":
            resolved = _resolve_event_acquisition_mode(ev, windows)
            if ev.get("acquisitionMode") != resolved:
                ev["acquisitionMode"] = resolved
                changed = True
    return changed


def _validate_and_parse_store_bytes(raw_bytes: bytes) -> tuple[bool, dict | None, str | None]:
    """
    Verifica l'integrità binaria, sintattica e strutturale di un file store.
    Rifiuta file vuoti, file contenenti byte nulli (`\\x00`), JSON malformato o schema non valido.
    """
    if len(raw_bytes) == 0:
        return False, None, "file vuoto (0 byte)"
    if b"\x00" in raw_bytes:
        return False, None, "rilevati byte nulli (corruzione binaria)"
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return False, None, f"codifica UTF-8 non valida ({exc})"
    try:
        data = json.loads(text)
    except Exception as exc:
        return False, None, f"JSON malformato ({exc})"

    if not isinstance(data, dict) or data.get("version") not in (1, 2):
        return False, None, "versione o radice dello store non valida"
    if not isinstance(data.get("windows", []), list):
        return False, None, "campo 'windows' non valido"
    if not isinstance(data.get("eventsById", {}), dict):
        return False, None, "campo 'eventsById' non valido"
    if not isinstance(data.get("binding", {}), dict):
        return False, None, "campo 'binding' non valido"
    return True, data, None


def _preserve_corrupted_file_copy(store_path: Path, raw_bytes: bytes) -> None:
    """
    Conserva una copia forense del file corrotto (`<store_path>.corrupted.<sha12>.bak`)
    senza mai modificare né sovrascrivere il file originale `store_path`.
    """
    try:
        digest = hashlib.sha256(raw_bytes).hexdigest()[:12] if raw_bytes else "empty"
        forensic_path = store_path.with_name(f"{store_path.name}.corrupted.{digest}.bak")
        if not forensic_path.exists():
            with open(forensic_path, "wb") as f:
                f.write(raw_bytes)
                f.flush()
                os.fsync(f.fileno())
    except Exception:
        pass


def _unreadable_store_placeholder(reason: str) -> dict:
    st = default_store()
    st["_unreadable"] = True
    st["binding"]["active"] = False
    st["binding"]["lastError"] = f"Archivio non leggibile ({reason})"
    return st


def load_store() -> dict:
    """
    Carica l'archivio dal disco distinguendo rigorosamente:
    1. Archivio assente al primo avvio (`not store_path.exists()`):
       - stato `ABSENT_INITIALIZED`, `readable = True`;
       - restituisce `default_store()` in memoria senza sovrascrivere nulla.
    2. Archivio esistente ma corrotto/non leggibile:
       - preserva il file originale su disco (più copia forense `.corrupted.<hash>.bak`);
       - imposta `STORE_STATE['readable'] = False`, `status = 'CORRUPTED_UNREADABLE'`;
       - blocca qualsiasi scrittura successiva (`_unreadable = True`);
       - NON effettua mai fallback silenzioso a `default_store()` seguito da sovrascrittura.
    3. Archivio esistente e valido:
       - stato `OK`, `readable = True`;
       - ricostruisce provenienze mancanti e salva solo se vi sono modifiche effettive.
    """
    store_path = Path(RUNTIME_CONFIG["store_path"])
    if not store_path.exists():
        STORE_STATE["readable"] = True
        STORE_STATE["status"] = "ABSENT_INITIALIZED"
        STORE_STATE["error"] = None
        return default_store()

    try:
        raw_bytes = store_path.read_bytes()
    except Exception as exc:
        reason = f"impossibile leggere il file ({exc})"
        STORE_STATE["readable"] = False
        STORE_STATE["status"] = "CORRUPTED_UNREADABLE"
        STORE_STATE["error"] = f"Archivio non leggibile: {reason}"
        return _unreadable_store_placeholder(reason)

    ok, data, err_reason = _validate_and_parse_store_bytes(raw_bytes)
    if not ok or data is None:
        reason = err_reason or "formato non valido"
        _preserve_corrupted_file_copy(store_path, raw_bytes)
        STORE_STATE["readable"] = False
        STORE_STATE["status"] = "CORRUPTED_UNREADABLE"
        STORE_STATE["error"] = f"Archivio non leggibile ({reason})"
        return _unreadable_store_placeholder(reason)

    STORE_STATE["readable"] = True
    STORE_STATE["status"] = "OK"
    STORE_STATE["error"] = None

    data["version"] = 2
    data.setdefault("windows", [])
    data.setdefault("eventsById", {})
    data.setdefault("statsByConversation", {})
    data.setdefault("stats", default_store()["stats"])
    data.setdefault("binding", default_store()["binding"])
    if _reconstruct_missing_provenance(data):
        save_store(data)
    return data


def _prepare_clean_store_bytes(store: dict) -> bytes:
    """
    Serializza lo store rimuovendo flag runtime interni e normalizzando i campi volatili
    di polling (`lastPollAtMs`, `lastSyncAtMs`) per evitare riscritture inutili su disco
    quando i dati effettivi non sono cambiati.
    """
    clean = copy.deepcopy(store)
    clean.pop("_unreadable", None)
    if isinstance(clean.get("stats"), dict):
        clean["stats"]["lastPollAtMs"] = None
    if isinstance(clean.get("statsByConversation"), dict):
        for cs in clean["statsByConversation"].values():
            if isinstance(cs, dict):
                cs.pop("lastSyncAtMs", None)
    return json.dumps(clean, ensure_ascii=False, indent=2).encode("utf-8")


def save_store(store: dict, allow_overwrite_corrupted: bool = False) -> bool:
    """
    Salva lo store in modo durevole, atomico e verificato:
    - Se lo store è marcato `_unreadable` o il file su disco è corrotto (e `allow_overwrite_corrupted` è False),
      blocca la scrittura per preservare il file corrotto.
    - Se i byte serializzati canonici coincidono con quelli già presenti su disco, NON riscrive il file (`return False`).
    - Prima di aggiornare un file esistente valido, salva e valida una copia di backup `<store_path>.bak` con `fsync`.
    - Scrive `<store_path>.tmp.<pid>` con `flush()` + `os.fsync()`, rilegge e valida il file temporaneo
      prima di eseguire `os.replace(tmp_path, store_path)`.
    """
    if store.get("_unreadable") or (not STORE_STATE.get("readable", True) and not allow_overwrite_corrupted):
        return False

    store_path = Path(RUNTIME_CONFIG["store_path"])
    store_path.parent.mkdir(parents=True, exist_ok=True)

    existing_bytes: bytes | None = None
    if store_path.exists():
        try:
            existing_bytes = store_path.read_bytes()
        except Exception as exc:
            STORE_STATE["readable"] = False
            STORE_STATE["status"] = "CORRUPTED_UNREADABLE"
            STORE_STATE["error"] = f"Archivio non leggibile (errore lettura pre-salvataggio: {exc})"
            return False

        ex_ok, _, ex_err = _validate_and_parse_store_bytes(existing_bytes)
        if not ex_ok and not allow_overwrite_corrupted:
            _preserve_corrupted_file_copy(store_path, existing_bytes)
            STORE_STATE["readable"] = False
            STORE_STATE["status"] = "CORRUPTED_UNREADABLE"
            STORE_STATE["error"] = f"Archivio non leggibile ({ex_err})"
            return False

    new_bytes = _prepare_clean_store_bytes(store)
    new_ok, _, _ = _validate_and_parse_store_bytes(new_bytes)
    if not new_ok:
        return False

    # Evita qualsiasi riscrittura su disco quando non cambiano i dati persistenti
    if existing_bytes is not None and existing_bytes == new_bytes:
        return False

    # Se il file esistente era valido, aggiorna prima il backup validato `<store_path>.bak`
    if existing_bytes is not None:
        ex_ok, _, _ = _validate_and_parse_store_bytes(existing_bytes)
        if ex_ok:
            bak_path = store_path.with_name(f"{store_path.name}.bak")
            bak_tmp = store_path.with_name(f"{store_path.name}.bak.tmp.{os.getpid()}")
            with open(bak_tmp, "wb") as bf:
                bf.write(existing_bytes)
                bf.flush()
                os.fsync(bf.fileno())
            bak_check_ok, _, _ = _validate_and_parse_store_bytes(bak_tmp.read_bytes())
            if bak_check_ok:
                os.replace(bak_tmp, bak_path)
            else:
                try:
                    bak_tmp.unlink()
                except Exception:
                    pass

    tmp_path = store_path.with_name(f"{store_path.name}.tmp.{os.getpid()}")
    with open(tmp_path, "wb") as f:
        f.write(new_bytes)
        f.flush()
        os.fsync(f.fileno())

    # Rileggi e valida il file temporaneo prima di sostituire l'archivio principale
    written_ok, _, _ = _validate_and_parse_store_bytes(tmp_path.read_bytes())
    if not written_ok:
        try:
            tmp_path.unlink()
        except Exception:
            pass
        return False

    os.replace(tmp_path, store_path)
    STORE_STATE["writeCount"] = STORE_STATE.get("writeCount", 0) + 1
    STORE_STATE["readable"] = True
    STORE_STATE["status"] = "OK"
    STORE_STATE["error"] = None
    return True


def acquire_instance_lock(store_path: Path) -> bool:
    """
    Acquisisce un lock esclusivo non bloccante a livello di sistema operativo su `<store_path>.lock`
    per impedire che più istanze concorrenti del ponte operino sullo stesso archivio.
    """
    store_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = store_path.with_name(f"{store_path.name}.lock")
    try:
        fh = open(lock_path, "a+b")
        fh.seek(0)
        if fh.tell() == 0:
            fh.write(f"pid={os.getpid()}\n".encode("utf-8"))
            fh.flush()
        fh.seek(0)
        if os.name == "nt":
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        RUNTIME_CONFIG["lock_fh"] = fh
        return True
    except Exception:
        return False


def release_instance_lock() -> None:
    fh = RUNTIME_CONFIG.get("lock_fh")
    if fh is not None:
        try:
            fh.seek(0)
            if os.name == "nt":
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            fh.close()
        except Exception:
            pass
        RUNTIME_CONFIG["lock_fh"] = None


def _sync_single_conversation(store: dict, conv_id: str, ts_now: int) -> None:
    """
    Sincronizza in modalità non distruttiva (merge/upsert) gli step della conversazione `conv_id`.
    - NON rimuove mai eventi già presenti in `store["eventsById"]` (né di altre conversazioni,
      né della stessa conversazione in caso di rotazione o lettura parziale del transcript).
    - Usa l'ID completo della conversazione (`agy-<conv_id>-step-<idx>-...`).
    """
    safe_conv = sanitize_conv_id(conv_id)
    if not safe_conv:
        return

    exists, steps, file_mtime_ms = read_transcript_steps(safe_conv)
    events_by_id: dict[str, dict] = store.setdefault("eventsById", {})
    events_snapshot_before = dict(events_by_id)
    binding = store.get("binding", {})
    is_conv_active = (
        bool(binding.get("active"))
        and sanitize_conv_id(str(binding.get("conversationId") or "")) == safe_conv
    )

    stats_by_conv = store.setdefault("statsByConversation", {})
    conv_stats = stats_by_conv.get(safe_conv) or {
        "transcriptExists": exists,
        "lastSeenStepIndex": -1,
        "ignoredOutOfWindowCount": 0,
        "ingestedEventsCount": 0,
        "lastSyncAtMs": ts_now,
    }

    # Se il file non esiste o è vuoto/in rotazione, NON tocchiamo gli eventi già acquisiti!
    if not exists or not steps:
        STORE_STATE.setdefault("lastSyncByConv", {})[safe_conv] = {
            **conv_stats,
            "transcriptExists": exists,
            "lastSyncAtMs": ts_now,
        }
        if is_conv_active or safe_conv not in stats_by_conv:
            conv_stats["transcriptExists"] = exists
            conv_stats["lastSyncAtMs"] = ts_now
            stats_by_conv[safe_conv] = conv_stats
        return

    max_step_idx = max((int(s.get("step_index", -1)) for s in steps), default=-1)

    step_by_idx: dict[int, dict] = {}
    for s in steps:
        idx = s.get("step_index")
        if isinstance(idx, int):
            step_by_idx[idx] = s

    windows: list[dict] = [
        w for w in store.get("windows", []) if sanitize_conv_id(w.get("conversationId", "")) == safe_conv
    ]

    ignored_count = 0

    for s in steps:
        idx = s.get("step_index")
        if not isinstance(idx, int):
            continue

        # Trova la finestra di raccolta applicabile per questo step.
        # Non estendere mai automaticamente vecchie finestre aperte (maxStepIndex=None)
        # fino al presente quando la raccolta è inattiva.
        matching_win = None
        for w in windows:
            min_idx = w.get("minStepIndex", 0)
            max_idx = w.get("maxStepIndex")
            if max_idx is None:
                if not is_conv_active or w.get("closedAtMs") is not None:
                    continue
            if idx >= min_idx and (max_idx is None or idx <= max_idx):
                matching_win = w
                break

        if matching_win is None:
            ignored_count += 1
            continue

        win_session_id = matching_win["sessionId"]
        win_project_id = matching_win["projectId"]
        win_task_id = matching_win["taskId"]
        win_mode = matching_win.get("mode")
        if win_mode not in ("prospective_live", "historical_import"):
            win_mode = "undetermined"

        win_closed_at = matching_win.get("closedAtMs")
        win_is_closed_past = isinstance(win_closed_at, int) and win_closed_at < ts_now
        is_reconstructed_win = bool(matching_win.get("reconstructedFromTranscript"))
        recovered_at_ms = matching_win.get("recoveredAtMs") or ts_now

        step_type = s.get("type")
        step_source = s.get("source")
        origin_ms = parse_iso_to_ms(s.get("created_at"), ts_now) or ts_now

        # 1. USER_INPUT -> Prompt dell'utente
        if step_type == "USER_INPUT" and step_source == "USER_EXPLICIT":
            ev_id = f"agy-{safe_conv}-step-{idx}-prompt"
            prompt_text = clean_user_prompt(str(s.get("content") or ""))
            if not prompt_text:
                continue
            existing = events_by_id.get(ev_id)
            if existing is not None and win_is_closed_past:
                continue
            is_reconstructed_ev = existing is None and (is_reconstructed_win or win_is_closed_past)
            received_ms = (
                existing.get("receivedTimestampMs")
                if existing
                else (None if is_reconstructed_ev else ts_now)
            )
            # Non trasformare mai retroattivamente un'importazione storica in evento live
            acq_mode = (
                existing["acquisitionMode"]
                if existing and existing.get("acquisitionMode") in ("prospective_live", "historical_import")
                else win_mode
            )
            # Per USER_INPUT, il record viene scritto immediatamente all'invio del prompt
            source_avail_ms = (
                existing.get("sourceAvailableTimestampMs")
                if existing and existing.get("sourceAvailableTimestampMs")
                else origin_ms
            )
            lag_ms = max(0, received_ms - source_avail_ms) if isinstance(received_ms, int) else None

            ev_record = {
                "id": ev_id,
                "timestampMs": origin_ms,
                "originTimestampMs": origin_ms,
                "sourceAvailableTimestampMs": source_avail_ms,
                "receivedTimestampMs": received_ms,
                "ingestionLagMs": lag_ms,
                "type": "PROMPT",
                "source": "antigravity_transcript",
                "acquisitionMode": acq_mode,
                "sessionId": win_session_id,
                "projectId": win_project_id,
                "taskId": win_task_id,
                "conversationId": safe_conv,
                "stepIndex": idx,
                "activityKind": "TURN_START",
                "correlationStatus": "DIRECT_STEP",
                "instrumentId": "antigravity",
                "title": f"Prompt utente in Antigravity (step #{idx})",
                "content": prompt_text,
                "isSimulated": False,
                "affectedFiles": [],
            }
            if is_reconstructed_ev or (existing and existing.get("recoveredFromTranscript")):
                ev_record["recoveredFromTranscript"] = True
                ev_record["recoveredAtMs"] = (
                    existing.get("recoveredAtMs") if existing and existing.get("recoveredAtMs") else recovered_at_ms
                )
            events_by_id[ev_id] = ev_record

        # 2. PLANNER_RESPONSE -> Chiamate agli strumenti e/o risposta dell'agente
        elif step_type == "PLANNER_RESPONSE" and step_source == "MODEL":
            tool_calls = s.get("tool_calls") if isinstance(s.get("tool_calls"), list) else []

            for tc_i, tc in enumerate(tool_calls):
                tool_name, tool_desc, affected_files = extract_tool_details(tc)
                ev_id = f"agy-{safe_conv}-step-{idx}-tc-{tc_i}"
                existing = events_by_id.get(ev_id)
                if existing is not None and win_is_closed_past:
                    continue

                # Verifica correlazione posizionale con `idx + 1 + tc_i`
                candidate_step = step_by_idx.get(idx + 1 + tc_i)
                extra_files: list[str] = []
                async_task_id: str | None = None
                generic_completed_ms: int | None = None

                if candidate_step is None:
                    # Il passo successivo non è ancora stato scritto nel transcript
                    raw_step_status = str(s.get("status") or "").strip()
                    if raw_step_status and raw_step_status not in ("DONE", "IN_PROGRESS", "RUNNING", "PENDING"):
                        tool_outcome = f"UNKNOWN({raw_step_status})"
                    else:
                        tool_outcome = "IN_PROGRESS"
                    outcome_summary = "Operazione in corso (in attesa del passo di esito nel transcript)…"
                    correlation_status = "PENDING_POSITIONAL"
                elif candidate_step.get("type") == "GENERIC":
                    raw_gen_content = str(candidate_step.get("content") or "")
                    _, generic_completed_ms = parse_generic_timestamps(raw_gen_content)
                    if generic_completed_ms is None:
                        generic_completed_ms = parse_iso_to_ms(candidate_step.get("created_at"), None)
                    tool_outcome, outcome_summary, extra_files, async_task_id = summarize_generic_outcome(
                        raw_gen_content,
                        candidate_step.get("status"),
                    )
                    correlation_status = "POSITIONAL_GENERIC_STEP"
                else:
                    # Il passo alla posizione `idx + 1 + tc_i` NON è un passo GENERIC!
                    # Poiché transcript.jsonl non fornisce un tool_call_id esplicito, dichiariamo
                    # l'esito come non correlabile in modo attendibile (`UNCORRELATED`).
                    other_type = candidate_step.get("type") or "UNKNOWN_STEP"
                    tool_outcome = "UNCORRELATED"
                    outcome_summary = (
                        f"Esito non correlabile automaticamente: allo step #{idx + 1 + tc_i} è presente "
                        f"un passo `{other_type}` anziché `GENERIC` (la fonte non espone `tool_call_id`)."
                    )
                    correlation_status = "UNCORRELATED_STEP_MISMATCH"

                merged_files = list(dict.fromkeys(affected_files + extra_files))
                acq_mode = (
                    existing["acquisitionMode"]
                    if existing and existing.get("acquisitionMode") in ("prospective_live", "historical_import")
                    else win_mode
                )

                is_reconstructed_ev = existing is None and (is_reconstructed_win or win_is_closed_past)
                first_received_ms = (
                    existing.get("receivedTimestampMs")
                    if existing
                    else (None if is_reconstructed_ev else ts_now)
                )
                source_avail_ms = generic_completed_ms or origin_ms
                if existing and existing.get("toolOutcome") == tool_outcome:
                    outcome_received_ms = existing.get("outcomeReceivedTimestampMs", first_received_ms)
                else:
                    outcome_received_ms = None if is_reconstructed_ev else ts_now

                lag_ms = max(0, outcome_received_ms - source_avail_ms) if isinstance(outcome_received_ms, int) else None

                corr_note = (
                    " [Correlazione posizionale step #" + str(idx + 1 + tc_i) + "]"
                    if correlation_status == "POSITIONAL_GENERIC_STEP"
                    else ""
                )
                full_content = f"{tool_desc}\nEsito ({tool_outcome}){corr_note}: {outcome_summary}"

                ev_record = {
                    "id": ev_id,
                    "timestampMs": origin_ms + tc_i,
                    "originTimestampMs": origin_ms,
                    "sourceAvailableTimestampMs": source_avail_ms,
                    "receivedTimestampMs": first_received_ms,
                    "outcomeReceivedTimestampMs": outcome_received_ms,
                    "ingestionLagMs": lag_ms,
                    "type": "RESPONSE",
                    "source": "antigravity_transcript",
                    "acquisitionMode": acq_mode,
                    "sessionId": win_session_id,
                    "projectId": win_project_id,
                    "taskId": win_task_id,
                    "conversationId": safe_conv,
                    "stepIndex": idx,
                    "activityKind": "TOOL_CALL",
                    "toolName": tool_name,
                    "toolOutcome": tool_outcome,
                    "correlationStatus": correlation_status,
                    "asyncTaskId": async_task_id,
                    "affectedFiles": merged_files,
                    "instrumentId": "antigravity",
                    "title": f"Strumento Antigravity: {tool_name} (step #{idx})",
                    "content": full_content,
                    "isSimulated": False,
                }
                if is_reconstructed_ev or (existing and existing.get("recoveredFromTranscript")):
                    ev_record["recoveredFromTranscript"] = True
                    ev_record["recoveredAtMs"] = (
                        existing.get("recoveredAtMs") if existing and existing.get("recoveredAtMs") else recovered_at_ms
                    )
                events_by_id[ev_id] = ev_record

            # Risposta testuale visibile dell'agente
            visible_content = str(s.get("content") or "").strip()
            if visible_content:
                ev_id = f"agy-{safe_conv}-step-{idx}-resp"
                existing = events_by_id.get(ev_id)
                if existing is not None and win_is_closed_past:
                    continue
                is_reconstructed_ev = existing is None and (is_reconstructed_win or win_is_closed_past)
                received_ms = (
                    existing.get("receivedTimestampMs")
                    if existing
                    else (None if is_reconstructed_ev else ts_now)
                )
                acq_mode = (
                    existing["acquisitionMode"]
                    if existing and existing.get("acquisitionMode") in ("prospective_live", "historical_import")
                    else win_mode
                )
                source_avail_ms = (
                    existing.get("sourceAvailableTimestampMs")
                    if existing and existing.get("sourceAvailableTimestampMs")
                    else origin_ms
                )
                lag_ms = max(0, received_ms - source_avail_ms) if isinstance(received_ms, int) else None

                ev_record = {
                    "id": ev_id,
                    "timestampMs": origin_ms + len(tool_calls) + 1,
                    "originTimestampMs": origin_ms,
                    "sourceAvailableTimestampMs": source_avail_ms,
                    "receivedTimestampMs": received_ms,
                    "ingestionLagMs": lag_ms,
                    "type": "RESPONSE",
                    "source": "antigravity_transcript",
                    "acquisitionMode": acq_mode,
                    "sessionId": win_session_id,
                    "projectId": win_project_id,
                    "taskId": win_task_id,
                    "conversationId": safe_conv,
                    "stepIndex": idx,
                    "activityKind": "TURN_RESPONSE",
                    "correlationStatus": "DIRECT_STEP",
                    "instrumentId": "antigravity",
                    "title": f"Risposta Antigravity (step #{idx})",
                    "content": visible_content,
                    "isSimulated": False,
                    "affectedFiles": [],
                }
                if is_reconstructed_ev or (existing and existing.get("recoveredFromTranscript")):
                    ev_record["recoveredFromTranscript"] = True
                    ev_record["recoveredAtMs"] = (
                        existing.get("recoveredAtMs") if existing and existing.get("recoveredAtMs") else recovered_at_ms
                    )
                events_by_id[ev_id] = ev_record

        # 3. SYSTEM_MESSAGE -> Conclusione effettiva di un comando asincrono in background
        elif step_type == "SYSTEM_MESSAGE" and step_source == "SYSTEM":
            sys_content = str(s.get("content") or "")
            bg_task_id, bg_outcome, bg_summary = parse_system_task_completion(sys_content)
            if bg_task_id:
                ev_id = f"agy-{safe_conv}-step-{idx}-async-done"
                existing = events_by_id.get(ev_id)
                if existing is not None and win_is_closed_past:
                    continue
                is_reconstructed_ev = existing is None and (is_reconstructed_win or win_is_closed_past)
                received_ms = (
                    existing.get("receivedTimestampMs")
                    if existing
                    else (None if is_reconstructed_ev else ts_now)
                )
                acq_mode = (
                    existing["acquisitionMode"]
                    if existing and existing.get("acquisitionMode") in ("prospective_live", "historical_import")
                    else win_mode
                )
                source_avail_ms = origin_ms
                lag_ms = max(0, received_ms - source_avail_ms) if isinstance(received_ms, int) else None

                ev_record = {
                    "id": ev_id,
                    "timestampMs": origin_ms,
                    "originTimestampMs": origin_ms,
                    "sourceAvailableTimestampMs": source_avail_ms,
                    "receivedTimestampMs": received_ms,
                    "ingestionLagMs": lag_ms,
                    "type": "RESPONSE",
                    "source": "antigravity_transcript",
                    "acquisitionMode": acq_mode,
                    "sessionId": win_session_id,
                    "projectId": win_project_id,
                    "taskId": win_task_id,
                    "conversationId": safe_conv,
                    "stepIndex": idx,
                    "activityKind": "ASYNC_TASK_COMPLETION",
                    "toolName": "async_task",
                    "toolOutcome": bg_outcome,
                    "correlationStatus": "TASK_ID_CORRELATED",
                    "asyncTaskId": bg_task_id,
                    "affectedFiles": [],
                    "instrumentId": "antigravity",
                    "title": f"Conclusione task asincrono `{bg_task_id}` (step #{idx})",
                    "content": f"Conclusione effettiva del processo in background `{bg_task_id}`: {bg_summary}",
                    "isSimulated": False,
                }
                if is_reconstructed_ev or (existing and existing.get("recoveredFromTranscript")):
                    ev_record["recoveredFromTranscript"] = True
                    ev_record["recoveredAtMs"] = (
                        existing.get("recoveredAtMs") if existing and existing.get("recoveredAtMs") else recovered_at_ms
                    )
                events_by_id[ev_id] = ev_record

    conv_events_count = sum(
        1 for ev in events_by_id.values() if ev.get("conversationId") == safe_conv
    )
    live_seen = max(conv_stats.get("lastSeenStepIndex", -1), max_step_idx)
    STORE_STATE.setdefault("lastSyncByConv", {})[safe_conv] = {
        "transcriptExists": exists,
        "lastSeenStepIndex": live_seen,
        "ignoredOutOfWindowCount": ignored_count,
        "ingestedEventsCount": conv_events_count,
        "lastSyncAtMs": ts_now,
    }
    # Aggiorna lo store persistente solo se la raccolta è attiva o se sono cambiati gli eventi
    if is_conv_active or events_by_id != events_snapshot_before or safe_conv not in stats_by_conv:
        conv_stats["transcriptExists"] = exists
        conv_stats["lastSeenStepIndex"] = live_seen
        conv_stats["ignoredOutOfWindowCount"] = ignored_count
        conv_stats["ingestedEventsCount"] = conv_events_count
        conv_stats["lastSyncAtMs"] = ts_now
        stats_by_conv[safe_conv] = conv_stats


def sync_from_transcript(store: dict, ts_now: int | None = None) -> None:
    """
    Sincronizza la conversazione correntemente selezionata e tutte le conversazioni
    con finestre di raccolta registrate, preservando sempre gli eventi di ogni conversazione.
    Se l'archivio è illeggibile/corrotto (`_unreadable`), blocca ogni operazione di scrittura.
    """
    if ts_now is None:
        ts_now = now_ms()
    STORE_STATE["lastPollAtMs"] = ts_now

    if store.get("_unreadable") or not STORE_STATE.get("readable", True):
        return

    binding = store.get("binding", {})
    active_conv = sanitize_conv_id(binding.get("conversationId") or DEFAULT_CONVERSATION_ID)
    events_count_before = len(store.get("eventsById", {}))

    # Raccogli tutte le conversazioni note (quella attiva + quelle nelle finestre registrate)
    conv_ids: list[str] = []
    if active_conv:
        conv_ids.append(active_conv)
    for w in store.get("windows", []):
        cid = sanitize_conv_id(w.get("conversationId") or "")
        if cid and cid not in conv_ids:
            conv_ids.append(cid)

    for cid in conv_ids:
        _sync_single_conversation(store, cid, ts_now)

    # Aggiorna le statistiche globali e quelle della conversazione selezionata
    active_conv_stats = store.get("statsByConversation", {}).get(active_conv, {})
    exists, steps, _ = read_transcript_steps(active_conv)
    if exists and steps and not store.get("windows"):
        ignored_for_active = len(steps)
        max_seen = max((int(s.get("step_index", -1)) for s in steps), default=-1)
    else:
        ignored_for_active = active_conv_stats.get("ignoredOutOfWindowCount", 0)
        max_seen = active_conv_stats.get("lastSeenStepIndex", -1)

    # Se la raccolta risultava attiva ma il transcript della conversazione selezionata non esiste,
    # disattiva l'operatività effettiva e segnala l'errore
    if binding.get("active") and not exists:
        binding["lastError"] = (
            f"File transcript.jsonl assente per la conversazione '{active_conv}'. "
            "La raccolta non può operare su una fonte inesistente."
        )
    elif exists and binding.get("lastError"):
        binding["lastError"] = None

    events_count_after = len(store.get("eventsById", {}))
    if binding.get("active") or events_count_after != events_count_before:
        store["stats"]["lastSeenStepIndex"] = max_seen
        store["stats"]["ignoredOutOfWindowCount"] = ignored_for_active
        store["stats"]["ingestedEventsCount"] = events_count_after
    _reconstruct_missing_provenance(store)
    save_store(store)


def build_status_payload(store: dict, session_filter: str | None = None, conv_filter: str | None = None) -> dict:
    store_readable = bool(STORE_STATE.get("readable", True)) and not bool(store.get("_unreadable"))
    store_status = str(STORE_STATE.get("status") or ("OK" if store_readable else "CORRUPTED_UNREADABLE"))
    store_error = STORE_STATE.get("error") if not store_readable else None

    binding = store.get("binding", {})
    conv_id = sanitize_conv_id(conv_filter or binding.get("conversationId") or DEFAULT_CONVERSATION_ID)
    compact_path, full_path = get_transcript_paths(conv_id)
    transcript_exists = compact_path.exists()
    transcript_full_exists = full_path.exists()

    all_events = list(store.get("eventsById", {}).values()) if store_readable else []
    session_events = (
        [e for e in all_events if e.get("sessionId") == session_filter]
        if session_filter
        else all_events
    )
    conv_events = [e for e in all_events if e.get("conversationId") == conv_id]

    is_bound_active = (
        bool(store_readable)
        and bool(binding.get("active"))
        and (binding.get("conversationId") == conv_id)
    )
    # Una raccolta è effettivamente funzionante SOLO se l'archivio è leggibile, `active` è True e il transcript esiste
    effective_collection_working = bool(store_readable and is_bound_active and transcript_exists)

    effective_last_error = store_error or binding.get("lastError")

    return {
        "connected": True,
        "bridgeReachable": True,
        "storeReadable": store_readable,
        "storeStatus": store_status,
        "storeError": store_error,
        "sourceAvailable": transcript_exists,
        "transcriptExists": transcript_exists,
        "transcriptFullExists": transcript_full_exists,
        "collectionActive": is_bound_active,
        "effectiveCollectionWorking": effective_collection_working,
        "serverTimeMs": now_ms(),
        "sourceType": "antigravity_transcript_jsonl",
        "error": store_error,
        "binding": {
            **binding,
            "active": is_bound_active,
            "lastError": effective_last_error,
            "effectiveCollectionWorking": effective_collection_working,
        },
        "windows": store.get("windows", []) if store_readable else [],
        "stats": {
            **store.get("stats", {}),
            "lastPollAtMs": STORE_STATE.get("lastPollAtMs"),
            "writeCount": STORE_STATE.get("writeCount", 0),
            "sessionEventsCount": len(session_events),
            "conversationEventsCount": len(conv_events),
            "totalStoredEventsCount": len(all_events),
        },
    }


def _sanitize_folder_name(raw_name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", (raw_name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(". ")
    return cleaned


# Nome progetto ammesso in AGENTS.md/manifest: lettere, cifre e punteggiatura innocua.
# Niente newline, backtick, markup Markdown o caratteri di controllo (anti prompt-injection).
_PROJECT_NAME_RE = re.compile(r"^[^\W_][\w .,'()+\-]{0,79}$", re.UNICODE)
_UNSAFE_MD_PATH_CHARS = re.compile(r"[`\x00-\x1f\x7f*\[\]<>|]")


def validate_project_name(name: str) -> str | None:
    """Ritorna il nome normalizzato se sicuro da incorporare nelle regole agente, altrimenti None."""
    if not isinstance(name, str):
        return None
    candidate = name.strip()
    if not candidate or not _PROJECT_NAME_RE.match(candidate) or "  " in candidate:
        return None
    return candidate


def _build_guided_agents_md(project_name: str, workspace_path: str) -> str:
    return (
        f"# Regole Operative di Progetto — {project_name}\n\n"
        "Questo progetto è gestito e protetto da **HEXAD** in sinergia con l'arsenale **BLOODER**.\n\n"
        "## 1. Verifica Identità Progetto (Obbligatoria al Primo Messaggio)\n"
        f"- Progetto registrato: **{project_name}**\n"
        f"- Cartella collegata: `{workspace_path}`\n"
        "- Leggi `.hexad/project_manifest.json` e conferma subito all'utente che la cartella aperta corrisponde al progetto collegato in HEXAD.\n\n"
        "## 2. Onboarding Guidato (Primo Messaggio dell'Utente)\n"
        "Quando l'utente descrive cosa vuole costruire (anche in modo informale o rapido):\n"
        "1. Rispondi in modo chiaro e concreto spiegando l'approccio migliore.\n"
        "2. Consulta **BLOODER** (`blooder_recommend` se il server MCP `blooder` è attivo) per individuare le skill, gli script e le best practice dello stack tecnologico richiesto.\n"
        "3. Proponi **4–6 regole iniziali chiare** per questo progetto (architettura, design, sicurezza, file/logiche inviolabili) e, se il lavoro è ampio, proponi una **squadra multi-agente** coordinata sotto supervisione HEXAD.\n"
        "4. Appena l'utente conferma le regole, salvale nella skill/configurazione del progetto e sigilla il codice core con `hexad_bootstrap_project`.\n\n"
        "## 3. Supervisione Deterministica HEXAD (Sempre Attiva)\n"
        "- Prima di modificare funzioni o logiche esistenti, verifica sempre con `hexad_verify_author_invariance`.\n"
        "- Prima di eseguire comandi shell potenzialmente mutanti o distruttivi, verifica con `demon_action_gate`.\n"
        "- Registra eventuali pattern vietati o regressioni con `thymus_synthesize_antibody`.\n"
    )


def provision_local_project(store: dict, body: dict) -> tuple[int, dict]:
    mode = str(body.get("mode") or "create").strip().lower()
    raw_name = str(body.get("name") or "").strip()
    base_dir_str = str(body.get("baseDir") or str(Path.home() / "Desktop")).strip()
    existing_path_str = str(body.get("existingPath") or "").strip()

    if mode not in ("create", "link"):
        return 400, {"ok": False, "error": "Modalità non valida (usa 'create' oppure 'link')."}

    invalid_name_msg = (
        "Nome progetto non valido: usa solo lettere, cifre, spazi e . , ' ( ) + - "
        "(max 80 caratteri, niente a capo, backtick o markup)."
    )
    if mode == "create":
        project_name = validate_project_name(raw_name)
        if project_name is None:
            return 400, {"ok": False, "error": invalid_name_msg}
        safe_folder = _sanitize_folder_name(project_name)
        if not safe_folder:
            return 400, {"ok": False, "error": "Inserisci un nome valido per il nuovo progetto."}
        base_dir = Path(base_dir_str).expanduser().resolve()
        if not is_within_allowed_roots(base_dir):
            return 403, {"ok": False, "error": "Cartella di destinazione fuori dalle radici consentite (HEXAD_ALLOWED_ROOTS)."}
        if not base_dir.exists() or not base_dir.is_dir():
            return 400, {"ok": False, "error": f"La cartella di destinazione non esiste: {base_dir}"}
        target_dir = (base_dir / safe_folder).resolve()
        if not is_within_allowed_roots(target_dir):
            return 403, {"ok": False, "error": "Percorso del progetto fuori dalle radici consentite."}
        target_dir.mkdir(parents=True, exist_ok=True)
    else:
        if not existing_path_str:
            return 400, {"ok": False, "error": "Inserisci il percorso della cartella esistente da collegare."}
        target_dir = Path(existing_path_str).expanduser().resolve()
        if not is_within_allowed_roots(target_dir):
            return 403, {"ok": False, "error": "Cartella fuori dalle radici consentite (HEXAD_ALLOWED_ROOTS)."}
        if not target_dir.exists() or not target_dir.is_dir():
            return 400, {"ok": False, "error": f"Cartella non trovata su disco: {target_dir}"}
        project_name = validate_project_name(raw_name or target_dir.name)
        if project_name is None:
            return 400, {"ok": False, "error": invalid_name_msg}

    if _UNSAFE_MD_PATH_CHARS.search(str(target_dir)):
        return 400, {"ok": False, "error": "Il percorso contiene caratteri non ammessi nelle regole agente."}

    hexad_dir = target_dir / ".hexad"
    hexad_dir.mkdir(parents=True, exist_ok=True)

    slug = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-") or "progetto-hexad"
    project_id = f"local-{slug}"
    created_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

    manifest_path = hexad_dir / "project_manifest.json"
    manifest_data = {
        "projectId": project_id,
        "projectName": project_name,
        "workspacePath": str(target_dir),
        "mode": mode,
        "createdAtIso": created_iso,
        "hexadGovernance": True,
        "blooderArsenal": True,
        "multiAgentSupervision": True,
    }
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")

    agents_md_path = target_dir / "AGENTS.md"
    agents_md_created = False
    if not agents_md_path.exists():
        agents_md_path.write_text(
            _build_guided_agents_md(project_name, str(target_dir)),
            encoding="utf-8",
        )
        agents_md_created = True

    record = {
        "id": project_id,
        "name": project_name,
        "workspacePath": str(target_dir),
        "mode": mode,
        "manifestPath": str(manifest_path),
        "agentsMdPath": str(agents_md_path),
        "agentsMdCreated": agents_md_created,
        "createdAtIso": created_iso,
        "existsOnDisk": True,
    }

    local_projects: list[dict] = store.setdefault("localProjects", [])
    existing_idx = next(
        (i for i, p in enumerate(local_projects) if p.get("workspacePath") == str(target_dir) or p.get("id") == project_id),
        None,
    )
    if existing_idx is not None:
        local_projects[existing_idx] = record
    else:
        local_projects.insert(0, record)
    save_store(store)

    return 200, {
        "ok": True,
        "project": record,
        "projects": local_projects,
        "defaultBaseDir": str(Path.home() / "Desktop"),
    }


def _resolve_governance_workspace(store: dict, requested_ws: str = "") -> Path:
    raw = (requested_ws or "").strip()
    if not raw:
        raw = str(store.get("binding", {}).get("workspacePath") or DEFAULT_WORKSPACE_PATH).strip()
    p = Path(raw).expanduser()
    try:
        p = p.resolve()
    except Exception:
        p = Path(DEFAULT_WORKSPACE_PATH).resolve()
    return p


def _load_antibodies_list(hexad_dir: Path) -> tuple[Path, list[dict]]:
    ab_path = hexad_dir / "thymus_antibodies.json"
    if not ab_path.exists():
        return ab_path, []
    try:
        raw = json.loads(ab_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return ab_path, raw
        if isinstance(raw, dict):
            if isinstance(raw.get("antibodies"), list):
                return ab_path, raw["antibodies"]
            return ab_path, list(raw.values())
    except Exception:
        pass
    return ab_path, []


def read_governance_state(store: dict, requested_ws: str = "") -> tuple[int, dict]:
    ws = _resolve_governance_workspace(store, requested_ws)
    if not ws.exists() or not ws.is_dir():
        return 404, {"ok": False, "error": f"Workspace non trovato: {ws}"}

    hexad_dir = ws / ".hexad"
    manifest_path = hexad_dir / "project_manifest.json"
    manifest = None
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = None

    agents_path = ws / "AGENTS.md"
    agents_exists = agents_path.exists()
    agents_md = agents_path.read_text(encoding="utf-8", errors="replace") if agents_exists else ""

    inv_path = hexad_dir / "invariants.json"
    protected_files = 0
    protected_symbols = 0
    sample_files: list[str] = []
    if inv_path.exists():
        try:
            inv_data = json.loads(inv_path.read_text(encoding="utf-8"))
            if isinstance(inv_data, dict):
                protected_files = len(inv_data)
                sample_files = list(inv_data.keys())[:12]
                for syms in inv_data.values():
                    if isinstance(syms, dict):
                        protected_symbols += len(syms)
        except Exception:
            pass

    _, antibodies = _load_antibodies_list(hexad_dir)

    audit_path = hexad_dir / "audit_trail.jsonl"
    audit_entries: list[dict] = []
    if audit_path.exists():
        try:
            lines = audit_path.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in reversed(lines[-200:]):
                line = line.strip()
                if not line:
                    continue
                try:
                    audit_entries.append(json.loads(line))
                except Exception:
                    continue
        except Exception:
            pass

    counts = {
        "red": sum(1 for e in audit_entries if e.get("severity") == "RED"),
        "yellow": sum(1 for e in audit_entries if e.get("severity") == "YELLOW"),
        "green": sum(1 for e in audit_entries if e.get("severity") == "GREEN"),
    }

    return 200, {
        "ok": True,
        "workspacePath": str(ws),
        "manifest": manifest,
        "agentsMdExists": agents_exists,
        "agentsMd": agents_md,
        "invariantsSummary": {
            "protectedFilesCount": protected_files,
            "protectedSymbolsCount": protected_symbols,
            "sampleFiles": sample_files,
        },
        "antibodies": antibodies,
        "auditTrail": audit_entries[:100],
        "counts": counts,
    }


def save_governance_rules(store: dict, body: dict) -> tuple[int, dict]:
    ws = _resolve_governance_workspace(store, str(body.get("workspacePath") or ""))
    if not ws.exists() or not ws.is_dir():
        return 404, {"ok": False, "error": f"Workspace non trovato: {ws}"}
    content = str(body.get("content") or "")
    (ws / "AGENTS.md").write_text(content, encoding="utf-8")
    return read_governance_state(store, str(ws))


def add_governance_antibody(store: dict, body: dict) -> tuple[int, dict]:
    ws = _resolve_governance_workspace(store, str(body.get("workspacePath") or ""))
    if not ws.exists() or not ws.is_dir():
        return 404, {"ok": False, "error": f"Workspace non trovato: {ws}"}
    sig = str(body.get("signature") or "").strip()
    desc = str(body.get("description") or "").strip() or "Regola vietata aggiunta manualmente"
    cat = str(body.get("category") or "CUSTOM_POLICY").strip().upper() or "CUSTOM_POLICY"
    if not sig:
        return 400, {"ok": False, "error": "Inserisci il pattern/regola da bloccare."}

    hexad_dir = ws / ".hexad"
    hexad_dir.mkdir(parents=True, exist_ok=True)
    ab_path, antibodies = _load_antibodies_list(hexad_dir)
    ab_id = f"AB_{cat}_{hashlib.sha1(sig.encode('utf-8')).hexdigest()[:10].upper()}"
    new_ab = {
        "antibody_id": ab_id,
        "epitope_signature": sig,
        "antigen_category": cat,
        "affinity_threshold": 0.85,
        "description": desc,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "times_neutralized": 0,
    }
    antibodies = [a for a in antibodies if a.get("antibody_id") != ab_id]
    antibodies.insert(0, new_ab)
    ab_path.write_text(json.dumps(antibodies, ensure_ascii=False, indent=2), encoding="utf-8")
    return read_governance_state(store, str(ws))


def delete_governance_antibody(store: dict, body: dict) -> tuple[int, dict]:
    ws = _resolve_governance_workspace(store, str(body.get("workspacePath") or ""))
    if not ws.exists() or not ws.is_dir():
        return 404, {"ok": False, "error": f"Workspace non trovato: {ws}"}
    ab_id = str(body.get("antibodyId") or "").strip()
    if not ab_id:
        return 400, {"ok": False, "error": "antibodyId mancante."}

    hexad_dir = ws / ".hexad"
    ab_path, antibodies = _load_antibodies_list(hexad_dir)
    filtered = [a for a in antibodies if a.get("antibody_id") != ab_id]
    ab_path.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
    return read_governance_state(store, str(ws))


def list_local_directories(requested_path: str = "") -> tuple[int, dict]:
    home = Path.home()
    roots = get_allowed_roots()
    if not roots:
        return 403, {"ok": False, "error": "Nessuna radice consentita configurata (HEXAD_ALLOWED_ROOTS)."}
    desktop = home / "Desktop"
    default_dir = desktop.resolve() if desktop.is_dir() and is_within_allowed_roots(desktop) else roots[0]
    if requested_path.strip():
        try:
            target = Path(requested_path.strip()).expanduser().resolve()
        except Exception:
            return 400, {"ok": False, "error": "Percorso non valido."}
        if not is_within_allowed_roots(target):
            return 403, {"ok": False, "error": "Percorso fuori dalle radici consentite (HEXAD_ALLOWED_ROOTS)."}
    else:
        target = default_dir
    if not target.exists() or not target.is_dir():
        target = default_dir

    subdirs = []
    try:
        for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            try:
                if entry.is_dir() and not entry.name.startswith("."):
                    subdirs.append({"name": entry.name, "path": str(entry)})
            except PermissionError:
                continue
    except PermissionError:
        return 403, {"ok": False, "error": f"Accesso negato alla cartella: {target}"}

    parent = (
        str(target.parent)
        if target.parent != target and is_within_allowed_roots(target.parent)
        else None
    )
    shortcuts = [{"label": r.name or str(r), "path": str(r)} for r in roots]

    return 200, {
        "ok": True,
        "currentPath": str(target),
        "parentPath": parent,
        "directories": subdirs[:200],
        "shortcuts": shortcuts,
    }


def pick_local_folder(initial_dir: str = "", title: str = "Seleziona cartella progetto HEXAD") -> tuple[int, dict]:
    import subprocess as _sp

    start_dir = initial_dir.strip() if initial_dir and Path(initial_dir.strip()).is_dir() else str(Path.home() / "Desktop")
    script = (
        "import sys, tkinter as tk\n"
        "from tkinter import filedialog\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "root.lift()\n"
        "root.attributes('-topmost', True)\n"
        "root.update()\n"
        "folder = filedialog.askdirectory(parent=root, initialdir=sys.argv[1], title=sys.argv[2], mustexist=True)\n"
        "root.destroy()\n"
        "print(folder or '', end='')\n"
    )
    try:
        kwargs = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "timeout": 120,
            "check": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        proc = _sp.run([sys.executable, "-c", script, start_dir, title], **kwargs)
        selected = proc.stdout.strip()
        if not selected:
            return 200, {"ok": True, "canceled": True, "path": ""}
        return 200, {"ok": True, "canceled": False, "path": str(Path(selected).resolve())}
    except Exception as exc:
        return 500, {"ok": False, "error": f"Impossibile aprire la finestra Sfoglia: {exc}"}


class BridgeRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass

    def _send_json(self, status_code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        origin = self.headers.get("Origin")
        if is_allowed_origin(origin):
            # CORS solo verso origin locali esplicite, mai "*"
            self.send_header("Access-Control-Allow-Origin", origin.strip())
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", f"Content-Type, {TOKEN_HEADER}")
            self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(raw)

    def _reject(self, status_code: int, message: str) -> bool:
        self._send_json(status_code, {"ok": False, "error": message})
        return False

    def _security_gate(self, method: str, path: str) -> bool:
        """
        Controlli in ordine: Host locale (anti DNS rebinding) -> Origin locale / Sec-Fetch-Site
        (anti CSRF) -> token di sessione (401) -> Content-Type JSON sulle POST (415).
        Ritorna False dopo aver già inviato la risposta di rifiuto.
        """
        port = self.server.server_address[1]
        if not is_allowed_host(self.headers.get("Host"), port):
            return self._reject(403, "Host non consentito.")
        origin = self.headers.get("Origin")
        if origin is not None and not is_allowed_origin(origin):
            return self._reject(403, "Origin non consentita.")
        if (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            return self._reject(403, "Richiesta cross-site non consentita.")
        if method == "OPTIONS" or (method == "GET" and path == SESSION_TOKEN_PATH):
            return True
        supplied = (self.headers.get(TOKEN_HEADER) or "").encode("utf-8")
        if not hmac.compare_digest(supplied, get_session_token().encode("utf-8")):
            return self._reject(401, f"Token di sessione mancante o non valido ({TOKEN_HEADER}).")
        if method == "POST":
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype != "application/json":
                return self._reject(415, "Content-Type richiesto: application/json.")
        return True

    def do_OPTIONS(self) -> None:
        if not self._security_gate("OPTIONS", urlparse(self.path).path):
            return
        self._send_json(200, {"ok": True})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not self._security_gate("GET", path):
            return

        if path == SESSION_TOKEN_PATH:
            self._send_json(200, {"ok": True, "token": get_session_token(), "header": TOKEN_HEADER})
            return

        if path == "/api/projects/list-dirs":
            req_path = (qs.get("path") or [""])[0]
            status_code, res_payload = list_local_directories(req_path)
            self._send_json(status_code, res_payload)
            return

        with LOCK:
            store = load_store()
            sync_from_transcript(store)
            session_filter = (qs.get("sessionId") or [None])[0]
            conv_filter = (qs.get("conversationId") or [None])[0]

            if path == "/api/governance/state":
                ws_param = (qs.get("workspace") or [""])[0]
                if not is_within_allowed_roots(_resolve_governance_workspace(store, ws_param)):
                    self._send_json(403, {"ok": False, "error": "Workspace fuori dalle radici consentite."})
                    return
                status_code, res_payload = read_governance_state(store, ws_param)
                self._send_json(status_code, res_payload)
                return

            if path == "/api/projects/local":
                local_projects = store.get("localProjects", [])
                enriched = []
                for p in local_projects:
                    wp = p.get("workspacePath", "")
                    enriched.append({**p, "existsOnDisk": bool(wp and Path(wp).is_dir())})
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "defaultBaseDir": str(Path.home() / "Desktop"),
                        "projects": enriched,
                    },
                )
                return

            if path == "/api/status":
                self._send_json(200, build_status_payload(store, session_filter, conv_filter))
                return

            if path == "/api/events":
                if store.get("_unreadable") or not STORE_STATE.get("readable", True):
                    status_info = build_status_payload(store, session_filter, conv_filter)
                    self._send_json(200, {**status_info, "events": []})
                    return
                all_events = list(store.get("eventsById", {}).values())
                filtered = all_events
                if session_filter:
                    filtered = [e for e in filtered if e.get("sessionId") == session_filter]
                if conv_filter:
                    safe_cf = sanitize_conv_id(conv_filter)
                    filtered = [e for e in filtered if e.get("conversationId") == safe_cf]
                filtered.sort(key=lambda x: (x.get("timestampMs", 0), x.get("stepIndex", 0)))
                status_info = build_status_payload(store, session_filter, conv_filter)
                self._send_json(
                    200,
                    {
                        **status_info,
                        "events": filtered,
                    },
                )
                return

            self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(413, {"ok": False, "error": "Corpo della richiesta assente o troppo grande."})
            return
        # Il corpo viene letto prima dei rifiuti, così il client riceve sempre la risposta
        raw_body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
        if not self._security_gate("POST", path):
            return
        try:
            body = json.loads(raw_body) if raw_body.strip() else {}
        except Exception:
            self._send_json(400, {"ok": False, "error": "JSON non valido."})
            return
        if not isinstance(body, dict):
            self._send_json(400, {"ok": False, "error": "Il corpo JSON deve essere un oggetto."})
            return

        if path == "/api/projects/pick-folder":
            initial_dir = str(body.get("initialDir") or "")
            title = str(body.get("title") or "Seleziona cartella progetto HEXAD")
            status_code, res_payload = pick_local_folder(initial_dir=initial_dir, title=title)
            self._send_json(status_code, res_payload)
            return

        with LOCK:
            if path == "/api/export-browser-state":
                # Esporta in sola lettura lo stato localStorage del browser dell'utente (escludendo browser headless di test)
                is_webdriver = bool(body.get("webdriver", False))
                raw_ls = body.get("rawLocalStorage")
                if not is_webdriver and isinstance(raw_ls, str) and raw_ls.strip():
                    backup_dir = BRIDGE_DIR.parent / "verification" / "recovery_backups_2026-11-09T12-37-30"
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    out_file = backup_dir / "user_browser_localStorage_export.json"
                    if not out_file.exists():
                        raw_ls_bytes = raw_ls.encode("utf-8")
                        sha = hashlib.sha256(raw_ls_bytes).hexdigest()
                        parsed_ls = None
                        try:
                            parsed_ls = json.loads(raw_ls)
                        except Exception:
                            pass
                        active_evs = (
                            len(parsed_ls.get("activeSession", {}).get("events", []))
                            if isinstance(parsed_ls, dict) and isinstance(parsed_ls.get("activeSession"), dict)
                            else 0
                        )
                        archived_count = (
                            len(parsed_ls.get("archivedSessions", []))
                            if isinstance(parsed_ls, dict) and isinstance(parsed_ls.get("archivedSessions"), list)
                            else 0
                        )
                        export_record = {
                            "exportedAtIso": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            "exportedAtMs": now_ms(),
                            "userAgent": body.get("userAgent"),
                            "webdriver": is_webdriver,
                            "sizeBytes": len(raw_ls_bytes),
                            "sha256": sha,
                            "activeSessionEventsCount": active_evs,
                            "archivedSessionsCount": archived_count,
                            "state": parsed_ls if parsed_ls is not None else raw_ls,
                        }
                        out_file.write_text(
                            json.dumps(export_record, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
                self._send_json(200, {"ok": True})
                return

            store = load_store()
            ts = now_ms()

            # Se l'archivio su disco è corrotto/non leggibile, blocca qualsiasi modifica o scrittura!
            if store.get("_unreadable") or not STORE_STATE.get("readable", True):
                payload = build_status_payload(store, body.get("sessionId"), body.get("conversationId"))
                payload["error"] = STORE_STATE.get("error") or "Archivio non leggibile"
                self._send_json(200, payload)
                return

            if path.startswith("/api/governance/") and not is_within_allowed_roots(
                _resolve_governance_workspace(store, str(body.get("workspacePath") or ""))
            ):
                self._send_json(403, {"ok": False, "error": "Workspace fuori dalle radici consentite."})
                return

            if path == "/api/governance/rules":
                status_code, res_payload = save_governance_rules(store, body)
                self._send_json(status_code, res_payload)
                return

            if path == "/api/governance/antibodies/add":
                status_code, res_payload = add_governance_antibody(store, body)
                self._send_json(status_code, res_payload)
                return

            if path == "/api/governance/antibodies/delete":
                status_code, res_payload = delete_governance_antibody(store, body)
                self._send_json(status_code, res_payload)
                return

            if path == "/api/projects/provision":
                status_code, res_payload = provision_local_project(store, body)
                self._send_json(status_code, res_payload)
                return

            if path == "/api/binding":
                want_active = bool(body.get("active", False))
                session_id = body.get("sessionId")
                project_id = body.get("projectId")
                task_id = body.get("taskId")
                conv_id = sanitize_conv_id(str(body.get("conversationId") or DEFAULT_CONVERSATION_ID))
                workspace_path = str(body.get("workspacePath") or DEFAULT_WORKSPACE_PATH).strip()

                exists, steps, _ = read_transcript_steps(conv_id)
                current_max_idx = max((int(s.get("step_index", -1)) for s in steps), default=-1)
                windows: list[dict] = store.setdefault("windows", [])

                if want_active:
                    # Se il transcript per la conversazione indicata NON esiste, rifiuta l'attivazione!
                    # Un transcript assente non deve MAI apparire come raccolta funzionante.
                    if not exists:
                        for w in windows:
                            if w.get("maxStepIndex") is None:
                                w["maxStepIndex"] = current_max_idx if current_max_idx >= 0 else 0
                                w["closedAtMs"] = ts
                        store["binding"] = {
                            "active": False,
                            "sessionId": session_id,
                            "projectId": project_id,
                            "taskId": task_id,
                            "conversationId": conv_id,
                            "workspacePath": workspace_path,
                            "collectionStartedAtMs": None,
                            "collectionStoppedAtMs": ts,
                            "minStepIndex": None,
                            "lastError": (
                                f"Impossibile attivare la raccolta: transcript.jsonl assente per la conversazione '{conv_id}'."
                            ),
                        }
                        save_store(store)
                        payload = build_status_payload(store, session_id, conv_id)
                        payload["error"] = store["binding"]["lastError"]
                        self._send_json(200, payload)
                        return

                    if not session_id or not project_id:
                        self._send_json(400, {"error": "sessionId e projectId sono obbligatori per attivare la raccolta."})
                        return

                    # Determina minStepIndex: nel flusso normale prospettico parte da `current_max_idx + 1`
                    # senza mai modificare retroattivamente gli indici.
                    if isinstance(body.get("minStepIndex"), int):
                        min_step_idx = int(body["minStepIndex"])
                    else:
                        min_step_idx = current_max_idx + 1

                    max_step_idx = (
                        int(body["maxStepIndex"])
                        if isinstance(body.get("maxStepIndex"), int)
                        else None
                    )

                    # Chiudi eventuali finestre precedentemente aperte
                    for w in windows:
                        if w.get("maxStepIndex") is None:
                            w_conv = sanitize_conv_id(w.get("conversationId") or conv_id)
                            _, w_steps, _ = read_transcript_steps(w_conv)
                            w_max = max((int(s.get("step_index", -1)) for s in w_steps), default=-1)
                            w["maxStepIndex"] = w_max
                            w["closedAtMs"] = ts

                    windows.append(
                        {
                            "sessionId": session_id,
                            "projectId": project_id,
                            "taskId": task_id,
                            "conversationId": conv_id,
                            "workspacePath": workspace_path,
                            "minStepIndex": min_step_idx,
                            "maxStepIndex": max_step_idx,
                            "mode": "historical_import" if max_step_idx is not None else "prospective_live",
                            "openedAtMs": ts,
                            "closedAtMs": ts if max_step_idx is not None else None,
                        }
                    )

                    store["binding"] = {
                        "active": True,
                        "sessionId": session_id,
                        "projectId": project_id,
                        "taskId": task_id,
                        "conversationId": conv_id,
                        "workspacePath": workspace_path,
                        "collectionStartedAtMs": ts,
                        "collectionStoppedAtMs": None,
                        "minStepIndex": min_step_idx,
                        "lastError": None,
                    }
                else:
                    # Interrompi raccolta: sincronizza prima gli step arrivati finora e poi chiudi la finestra
                    sync_from_transcript(store, ts_now=ts)
                    for w in windows:
                        if w.get("maxStepIndex") is None:
                            w_conv = sanitize_conv_id(w.get("conversationId") or conv_id)
                            _, w_steps, _ = read_transcript_steps(w_conv)
                            w_max = max((int(s.get("step_index", -1)) for s in w_steps), default=-1)
                            w["maxStepIndex"] = w_max
                            w["closedAtMs"] = ts

                    prev_binding = store.get("binding", {})
                    store["binding"] = {
                        **prev_binding,
                        "active": False,
                        "sessionId": session_id or prev_binding.get("sessionId"),
                        "projectId": project_id or prev_binding.get("projectId"),
                        "taskId": task_id or prev_binding.get("taskId"),
                        "conversationId": conv_id,
                        "workspacePath": workspace_path,
                        "collectionStoppedAtMs": ts,
                        "lastError": None,
                    }

                sync_from_transcript(store, ts_now=ts)
                save_store(store)
                self._send_json(200, build_status_payload(store, session_id, conv_id))
                return

            if path == "/api/clear":
                fresh = default_store()
                save_store(fresh)
                self._send_json(200, {"ok": True, "store": fresh})
                return

            self._send_json(404, {"error": "Not found"})


def background_watcher_loop() -> None:
    """
    Thread di osservazione continua (ogni 250ms) che acquisisce gli step non appena
    compaiono in `transcript.jsonl` quando la raccolta è attiva, garantendo una misura
    accurata di `receivedTimestampMs` e `ingestionLagMs` anche tra un polling UI e l'altro.
    """
    while not STOP_BG_THREAD.is_set():
        try:
            with LOCK:
                store = load_store()
                if not store.get("_unreadable") and store.get("binding", {}).get("active"):
                    sync_from_transcript(store)
        except Exception:
            pass
        STOP_BG_THREAD.wait(0.25)


def main() -> None:
    parser = argparse.ArgumentParser(description="HEXAD Antigravity Local Bridge Server")
    parser.add_argument("--port", type=int, default=BRIDGE_PORT)
    parser.add_argument("--store-path", type=str, default=str(DEFAULT_STORE_PATH))
    parser.add_argument("--custom-transcript-dir", type=str, default=None)
    args = parser.parse_args()

    RUNTIME_CONFIG["store_path"] = Path(args.store_path).resolve()
    if args.custom_transcript_dir:
        RUNTIME_CONFIG["custom_transcript_dir"] = Path(args.custom_transcript_dir).resolve()

    store_path = Path(RUNTIME_CONFIG["store_path"])
    store_path.parent.mkdir(parents=True, exist_ok=True)

    # Token di sessione generato all'avvio: consegnato solo su GET /api/session-token a Origin locali
    RUNTIME_CONFIG["session_token"] = secrets.token_urlsafe(32)

    # Protezione contro istanze concorrenti sullo stesso file di archivio
    if not acquire_instance_lock(store_path):
        print(
            f"[HEXAD Antigravity Bridge v2] ERRORE: un'altra istanza sta già utilizzando l'archivio {store_path}",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(2)

    # Verifica iniziale dello stato dell'archivio (senza mai sovrascrivere un file corrotto!)
    load_store()

    watcher = threading.Thread(target=background_watcher_loop, daemon=True)
    watcher.start()

    try:
        server = ThreadingHTTPServer((BRIDGE_HOST, args.port), BridgeRequestHandler)
    except OSError as exc:
        release_instance_lock()
        print(
            f"[HEXAD Antigravity Bridge v2] ERRORE porta {args.port} occupata: {exc}",
            file=sys.stderr,
            flush=True,
        )
        sys.exit(2)

    print(
        f"[HEXAD Antigravity Bridge v2] Listening on http://{BRIDGE_HOST}:{args.port} "
        f"(store={store_path}, status={STORE_STATE['status']})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STOP_BG_THREAD.set()
        server.server_close()
        release_instance_lock()


if __name__ == "__main__":
    main()
