#!/usr/bin/env python3
"""
HEXAD 2.0 — 1-Click Windows Desktop App Launcher (Consoleless)
==============================================================
Starts the local Antigravity Bridge (127.0.0.1:5174) silently and serves the
compiled React frontend (`hexad-platform/dist/`) via an embedded Python
ThreadingHTTPServer on 127.0.0.1:5173, then opens Chrome or Edge in dedicated
app mode. Shuts down both servers cleanly when the app window closes.
"""

from __future__ import annotations

import argparse
import ctypes
import functools
import json
import mimetypes
import os
import posixpath
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

HOST = "127.0.0.1"
FRONTEND_PORT = 5173
BRIDGE_PORT = 5174

ROOT_DIR = Path(__file__).resolve().parent
PLATFORM_DIR = ROOT_DIR / "hexad-platform"
DIST_DIR = PLATFORM_DIR / "dist"
BRIDGE_SCRIPT = PLATFORM_DIR / "bridge" / "antigravity_bridge_server.py"

_EXTRA_MIME_TYPES = {
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".ttf": "font/ttf",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
for _ext, _mime in _EXTRA_MIME_TYPES.items():
    mimetypes.add_type(_mime, _ext)


def _show_error_dialog(title: str, message: str) -> None:
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x00000010)
            return
        except Exception:
            pass
    if sys.stderr is not None:
        print(f"[{title}] {message}", file=sys.stderr)


def _is_port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _wait_for_port_free(host: str, port: int, timeout_s: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not _is_port_open(host, port, timeout=0.15):
            return True
        time.sleep(0.1)
    return not _is_port_open(host, port, timeout=0.15)


def _http_get(url: str, headers: Optional[dict[str, str]] = None, timeout: float = 1.0) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


_ALLOWED_FRONTEND_HOSTS = frozenset({f"127.0.0.1:{FRONTEND_PORT}", f"localhost:{FRONTEND_PORT}"})
_BRIDGE_ORIGINS = f"http://127.0.0.1:{BRIDGE_PORT} http://localhost:{BRIDGE_PORT}"
_FRONTEND_SECURITY_HEADERS = (
    (
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self' data:; "
        f"connect-src 'self' {_BRIDGE_ORIGINS}; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'",
    ),
    ("X-Frame-Options", "DENY"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
)


class _StaticDistHandler(SimpleHTTPRequestHandler):
    """Serves static files from hexad-platform/dist with SPA fallback and no stderr logging."""

    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, **_EXTRA_MIME_TYPES}

    def end_headers(self) -> None:
        for name, value in _FRONTEND_SECURITY_HEADERS:
            self.send_header(name, value)
        super().end_headers()

    def _host_allowed(self) -> bool:
        """Anti DNS rebinding: l'Host deve essere esattamente 127.0.0.1/localhost con la porta del frontend."""
        host = (self.headers.get("Host") or "").strip().lower()
        if host in _ALLOWED_FRONTEND_HOSTS:
            return True
        self.send_error(403, "Host non consentito")
        return False

    def do_HEAD(self) -> None:  # noqa: N802
        if not self._host_allowed():
            return
        if self._resolve_safe_path(self.path) is None:
            self.send_error(403, "Forbidden")
            return
        super().do_HEAD()

    def __init__(self, *args, directory: str, **kwargs) -> None:
        self._dist_root = Path(directory).resolve()
        super().__init__(*args, directory=directory, **kwargs)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        # pythonw.exe has sys.stderr = None; never write HTTP access logs to stderr.
        return

    def _resolve_safe_path(self, raw_path: str) -> Optional[Path]:
        parsed = urlparse(raw_path)
        clean_rel = posixpath.normpath(unquote(parsed.path)).lstrip("/")
        if clean_rel in ("", "."):
            candidate = self._dist_root / "index.html"
        else:
            candidate = (self._dist_root / clean_rel).resolve()
        try:
            candidate.relative_to(self._dist_root)
        except ValueError:
            return None
        return candidate

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_allowed():
            return
        target = self._resolve_safe_path(self.path)
        if target is None:
            self.send_error(403, "Forbidden")
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            # SPA fallback for routes without a static file extension
            if "." not in Path(urlparse(self.path).path).name:
                self.path = "/index.html"
            else:
                self.send_error(404, "Not found")
                return
        super().do_GET()


def _start_frontend_server(dist_dir: Path) -> tuple[_ReusableThreadingHTTPServer, threading.Thread]:
    handler = functools.partial(_StaticDistHandler, directory=str(dist_dir))
    server = _ReusableThreadingHTTPServer((HOST, FRONTEND_PORT), handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
    thread.start()
    return server, thread


def _start_bridge_process(store_path: Optional[Path] = None) -> subprocess.Popen[bytes]:
    cmd = [sys.executable, str(BRIDGE_SCRIPT), "--port", str(BRIDGE_PORT)]
    if store_path is not None:
        cmd.extend(["--store-path", str(store_path)])

    kwargs: dict = {
        "cwd": str(ROOT_DIR),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(cmd, **kwargs)


def _wait_for_services(timeout_s: float = 15.0) -> tuple[bool, Optional[dict]]:
    deadline = time.monotonic() + timeout_s
    frontend_ok = False
    bridge_payload: Optional[dict] = None

    while time.monotonic() < deadline:
        if not frontend_ok:
            try:
                status, _ = _http_get(f"http://{HOST}:{FRONTEND_PORT}/", timeout=0.6)
                frontend_ok = status == 200
            except (urllib.error.URLError, OSError):
                frontend_ok = False

        if bridge_payload is None:
            try:
                status, body = _http_get(
                    f"http://{HOST}:{BRIDGE_PORT}/api/session-token",
                    headers={"Origin": f"http://{HOST}:{FRONTEND_PORT}"},
                    timeout=0.6,
                )
                if status == 200:
                    data = json.loads(body.decode("utf-8"))
                    if data.get("ok") and data.get("token"):
                        bridge_payload = data
            except (urllib.error.URLError, OSError, ValueError):
                bridge_payload = None

        if frontend_ok and bridge_payload is not None:
            return True, bridge_payload
        time.sleep(0.1)

    return False, bridge_payload


def _find_app_browser() -> Optional[Path]:
    candidates = []
    for env_key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(env_key)
        if not base:
            continue
        base_path = Path(base)
        candidates.extend(
            [
                base_path / "Google" / "Chrome" / "Application" / "chrome.exe",
                base_path / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            ]
        )
    for exe_name in ("chrome.exe", "msedge.exe", "chrome", "msedge"):
        found = shutil.which(exe_name)
        if found:
            candidates.append(Path(found))

    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _launch_browser_app(browser_exe: Path) -> subprocess.Popen[bytes]:
    local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    profile_dir = local_app_data / "HEXAD" / "web-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(browser_exe),
        f"--app=http://{HOST}:{FRONTEND_PORT}",
        "--new-window",
        "--window-size=1380,880",
        f"--user-data-dir={profile_dir}",
        "--disable-background-mode",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    return subprocess.Popen(cmd, cwd=str(ROOT_DIR))


def _stop_bridge_process(proc: Optional[subprocess.Popen[bytes]]) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3.0)


def _stop_frontend_server(
    server: Optional[_ReusableThreadingHTTPServer],
    thread: Optional[threading.Thread],
) -> None:
    if server is not None:
        try:
            server.shutdown()
        finally:
            server.server_close()
    if thread is not None and thread.is_alive():
        thread.join(timeout=3.0)


def run_app(smoke_test: bool = False) -> int:
    index_html = DIST_DIR / "index.html"
    if not index_html.is_file():
        msg = (
            f"Build frontend mancante: {index_html} non trovato.\n\n"
            "Esegui prima nella cartella hexad-platform:\n"
            "  npm install\n"
            "  npm run build"
        )
        if smoke_test:
            print(json.dumps({"ok": False, "error": msg}))
        else:
            _show_error_dialog("HEXAD 2.0 — Build mancante", msg)
        return 1

    if not BRIDGE_SCRIPT.is_file():
        msg = f"Bridge non trovato: {BRIDGE_SCRIPT}"
        if smoke_test:
            print(json.dumps({"ok": False, "error": msg}))
        else:
            _show_error_dialog("HEXAD 2.0 — Bridge mancante", msg)
        return 1

    if smoke_test:
        if _is_port_open(HOST, FRONTEND_PORT) or _is_port_open(HOST, BRIDGE_PORT):
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": f"Ports {FRONTEND_PORT} or {BRIDGE_PORT} already in use before smoke test.",
                    }
                )
            )
            return 1

    frontend_server: Optional[_ReusableThreadingHTTPServer] = None
    frontend_thread: Optional[threading.Thread] = None
    bridge_proc: Optional[subprocess.Popen[bytes]] = None
    temp_store_dir: Optional[tempfile.TemporaryDirectory[str]] = None

    try:
        if smoke_test:
            temp_store_dir = tempfile.TemporaryDirectory(prefix="hexad_desktop_smoke_")
            bridge_proc = _start_bridge_process(store_path=Path(temp_store_dir.name) / "bridge_store.json")
        elif not _is_port_open(HOST, BRIDGE_PORT):
            bridge_proc = _start_bridge_process()

        frontend_server, frontend_thread = _start_frontend_server(DIST_DIR)

        ready, token_payload = _wait_for_services(timeout_s=15.0)
        if not ready or token_payload is None:
            msg = f"Impossibile avviare i servizi HEXAD su {HOST}:{FRONTEND_PORT} e {HOST}:{BRIDGE_PORT}."
            if smoke_test:
                print(json.dumps({"ok": False, "error": msg}))
            else:
                _show_error_dialog("HEXAD 2.0 — Errore avvio", msg)
            return 1

        if smoke_test:
            frontend_status, frontend_body = _http_get(f"http://{HOST}:{FRONTEND_PORT}/", timeout=2.0)
            bridge_status, bridge_raw = _http_get(
                f"http://{HOST}:{BRIDGE_PORT}/api/session-token",
                headers={"Origin": f"http://{HOST}:{FRONTEND_PORT}"},
                timeout=2.0,
            )
            bridge_json = json.loads(bridge_raw.decode("utf-8"))
        else:
            browser_exe = _find_app_browser()
            if browser_exe is None:
                _show_error_dialog(
                    "HEXAD 2.0 — Browser non trovato",
                    "Google Chrome o Microsoft Edge non rilevati. Installa Chrome o Edge per avviare HEXAD in modalità App Desktop.",
                )
                return 1
            browser_proc = _launch_browser_app(browser_exe)
            browser_proc.wait()
            return 0
    finally:
        _stop_frontend_server(frontend_server, frontend_thread)
        _stop_bridge_process(bridge_proc)
        frontend_free = _wait_for_port_free(HOST, FRONTEND_PORT, timeout_s=6.0)
        bridge_free = _wait_for_port_free(HOST, BRIDGE_PORT, timeout_s=6.0)
        if temp_store_dir is not None:
            temp_store_dir.cleanup()

    if smoke_test:
        result = {
            "ok": (
                frontend_status == 200
                and b"<title>" in frontend_body
                and bridge_status == 200
                and bool(bridge_json.get("ok"))
                and bool(bridge_json.get("token"))
                and frontend_free
                and bridge_free
            ),
            "frontend_url": f"http://{HOST}:{FRONTEND_PORT}/",
            "frontend_http": frontend_status,
            "bridge_url": f"http://{HOST}:{BRIDGE_PORT}/api/session-token",
            "bridge_http": bridge_status,
            "bridge_token_present": bool(bridge_json.get("token")),
            "frontend_port_free_after_shutdown": frontend_free,
            "bridge_port_free_after_shutdown": bridge_free,
        }
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="HEXAD 2.0 Desktop App Launcher")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Verify startup on 127.0.0.1:5173 and 127.0.0.1:5174 and clean shutdown without opening a browser.",
    )
    args = parser.parse_args()
    return run_app(smoke_test=args.smoke_test)


if __name__ == "__main__":
    sys.exit(main())
