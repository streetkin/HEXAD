"""
P1 audit — server statico del launcher desktop (launch_hexad.pyw): controllo dell'header Host
(anti DNS rebinding), header di sicurezza (CSP, X-Frame-Options, Referrer-Policy) e path traversal.
"""

import functools
import http.client
import importlib.machinery
import importlib.util
import os
import threading
from http.server import ThreadingHTTPServer

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LAUNCHER = os.path.join(REPO_ROOT, "launch_hexad.pyw")


@pytest.fixture()
def static_server(tmp_path):
    loader = importlib.machinery.SourceFileLoader("launch_hexad_under_test", LAUNCHER)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>HEXAD</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("SEGRETO", encoding="utf-8")
    handler = functools.partial(mod._StaticDistHandler, directory=str(dist))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield {"port": server.server_address[1], "frontend_port": mod.FRONTEND_PORT}
    finally:
        server.shutdown()
        server.server_close()


def _get(port, path, host, method="GET"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    conn.putheader("Host", host)
    conn.endheaders()
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    return resp.status, dict(resp.getheaders()), body


@pytest.mark.parametrize("host", ["attacker.example:5173", "127.0.0.1:9999", "evil.localhost:5173", ""])
def test_foreign_host_is_403(static_server, host):
    for method in ("GET", "HEAD"):
        status, _, body = _get(static_server["port"], "/", host, method)
        assert status == 403
        assert b"HEXAD" not in body


@pytest.mark.parametrize("host_name", ["127.0.0.1", "localhost"])
def test_frontend_host_served_with_security_headers(static_server, host_name):
    status, headers, body = _get(static_server["port"], "/", f"{host_name}:{static_server['frontend_port']}")
    assert status == 200 and b"HEXAD" in body
    csp = headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    assert "connect-src 'self' http://127.0.0.1:5174 http://localhost:5174" in csp
    assert headers.get("X-Frame-Options") == "DENY"
    assert headers.get("Referrer-Policy") == "no-referrer"
    assert headers.get("X-Content-Type-Options") == "nosniff"


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt",
                                  "/..%5csecret.txt"])
def test_path_traversal_never_leaves_dist(static_server, path):
    status, _, body = _get(static_server["port"], path, f"127.0.0.1:{static_server['frontend_port']}")
    assert b"SEGRETO" not in body
    assert status in (200, 403, 404)
