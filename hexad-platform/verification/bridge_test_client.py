"""
Client di test per il ponte locale HEXAD: porta libera, token di sessione (`X-Hexad-Token`)
ottenuto con l'Origin esatta del frontend, avvio/arresto del ponte su file temporanei.
Usato dai test di verifica della piattaforma: nessun dato reale, nessuna scrittura nel repository.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

BRIDGE_SCRIPT = Path(__file__).resolve().parent.parent / "bridge" / "antigravity_bridge_server.py"
FRONTEND_ORIGIN = "http://127.0.0.1:5173"
_TOKENS: dict[str, str] = {}


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _base(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _fetch_token(base: str) -> str:
    req = urllib.request.Request(f"{base}/api/session-token", headers={"Origin": FRONTEND_ORIGIN})
    with urllib.request.urlopen(req, timeout=5) as resp:
        token = json.loads(resp.read().decode("utf-8"))["token"]
    _TOKENS[base] = token
    return token


def request_json(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    """Richiesta autenticata; rinnova il token una volta se il ponte è stato riavviato (401)."""
    base = _base(url)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    for attempt in range(2):
        token = _TOKENS.get(base) or _fetch_token(base)
        headers = {"X-Hexad-Token": token, "Origin": FRONTEND_ORIGIN}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 0:
                _TOKENS.pop(base, None)
                continue
            body = exc.read().decode("utf-8")
            return exc.code, (json.loads(body) if body.strip().startswith("{") else {})
    raise RuntimeError("unreachable")


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    status, body = request_json(url, method, payload)
    if status >= 400:
        raise RuntimeError(f"HTTP {status} su {url}: {body}")
    return body


def start_bridge(port: int, store_path: Path, custom_transcript_dir: Path | None = None) -> subprocess.Popen:
    cmd = [sys.executable, str(BRIDGE_SCRIPT), "--port", str(port), "--store-path", str(store_path)]
    if custom_transcript_dir is not None:
        cmd += ["--custom-transcript-dir", str(custom_transcript_dir)]
    proc = subprocess.Popen(cmd, cwd=str(BRIDGE_SCRIPT.parent),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _TOKENS.pop(f"http://127.0.0.1:{port}", None)
    deadline = time.time() + 10
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Il ponte è terminato subito (exit {proc.returncode}) sulla porta {port}")
        try:
            if http_json(f"http://127.0.0.1:{port}/api/status").get("bridgeReachable"):
                return proc
        except Exception:
            time.sleep(0.15)
    stop_bridge(proc)
    raise RuntimeError(f"Impossibile avviare il ponte sulla porta {port}")


def stop_bridge(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
