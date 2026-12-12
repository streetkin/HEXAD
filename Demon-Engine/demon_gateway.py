"""
DEMON Fase 5: Unified End-to-End Gateway & Reflex Orchestrator
Master Pipeline che unifica:
- Fase 1: Live Web Consensus (DuckDuckGo DDGS)
- Fase 2: Attuatore & Memoria Verificata (Knowledge Base Reflex 0.001ms)
- Fase 3: Safe Action Dispatcher & Antipattern Elimination
- Fase 4: Voice Cockpit Web Interface (REST API per riconoscimento vocale)
- Fase 5: Integrazione MCP / CLI Deterministica

Uso:
  python demon_gateway.py --cli "testo comando"
  python demon_gateway.py --serve --port 8888
"""

import sys
import os
import json
import time
import hashlib
import shlex
import argparse
import asyncio
import io
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

try:
    import psutil
except ImportError:
    psutil = None

try:
    import edge_tts
except ImportError:
    edge_tts = None

# Assicura encoding UTF-8 su Windows terminal
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Import core DEMON
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from demon_engine import DemonEngine, DemonHypothesis
from demon_action_memory import check_kb, save_to_kb, KB_FILE, search_duckduckgo_lite
from demon_safe_actuator import action_argv, execute_allowlisted, gate_verdict

# Cache in-memory per file audio TTS ad altissima fedeltà
TTS_CACHE = {}

def synth_tts_bytes(text: str) -> bytes:
    clean = text.strip()
    if not clean or not edge_tts:
        return b""
    if clean in TTS_CACHE:
        return TTS_CACHE[clean]
    try:
        async def _stream():
            communicate = edge_tts.Communicate(clean, "it-IT-GiuseppeNeural")
            buf = io.BytesIO()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    buf.write(chunk["data"])
            return buf.getvalue()
        audio_data = asyncio.run(_stream())
        if audio_data:
            TTS_CACHE[clean] = audio_data
        return audio_data
    except Exception as e:
        print(f"[TTS WARNING] Errore sintesi audio: {e}")
        return b""

def prewarm_tts():
    """Pre-compila in background i messaggi tattici chiave per latenza zero"""
    phrases = [
        "Comando autorizzato ed eseguito con successo sul ROG Strix.",
        "Attenzione. Tentativo distruttivo neutralizzato dalla corte DEMON. Computer protetto.",
        "Fatto certificato reperito con successo."
    ]
    for p in phrases:
        synth_tts_bytes(p)



class DemonGateway:
    def __init__(self):
        self.engine = DemonEngine(phase_damping=1.2, antipattern_penalty=0.85)
        self.scratch_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scratch_test_dir")
        os.makedirs(self.scratch_dir, exist_ok=True)

    def route_command(self, user_text: str) -> dict:
        """
        Orchestra il comando utente attraverso le 4 fasi di DEMON:
        1. Classificazione Intento (Azione vs Informazione)
        2. Reflex Cache Check (0.001ms)
        3. Web Consensus o Safe Dispatcher
        4. Collasso Deterministico e Restituzione Risultato
        """
        clean_text = user_text.strip()
        lower_text = clean_text.lower()
        start_time = time.perf_counter()

        response = {
            "query": clean_text,
            "status": "success",
            "type": None,
            "phase_reached": 5,
            "stages": [],
            "latency_ms": 0.0,
            "details": {}
        }

        # Step 1: Ingestion & Parsing
        response["stages"].append({
            "step": 1,
            "name": "Ingestion Vocale / Testuale",
            "status": "APPROVED",
            "info": f"Comando acquisito: '{clean_text}'"
        })

        # Rilevamento Intento Azione vs Conoscenza
        action_keywords = ["pulisci", "ripulisci", "cancella", "elimina", "cache", "rimuovi", "disco", "kill", "remove", "scratch"]
        is_action = any(k in lower_text for k in action_keywords)

        if is_action:
            response["type"] = "ACTION"
            self._handle_action_intent(clean_text, lower_text, response)
        else:
            response["type"] = "KNOWLEDGE"
            self._handle_knowledge_intent(clean_text, response)

        total_latency = (time.perf_counter() - start_time) * 1000.0
        response["latency_ms"] = round(total_latency, 3)
        return response

    def _handle_knowledge_intent(self, query: str, response: dict):
        """Gestisce intenti informativi: Reflex Memory -> Live DDGS -> DEMON Collapse -> Salva in Cache"""
        # Step 2: Reflex Cache
        t_cache_start = time.perf_counter()
        cached = check_kb(query)
        t_cache = (time.perf_counter() - t_cache_start) * 1000.0

        if cached:
            response["stages"].append({
                "step": 2,
                "name": "Reflex Memory Cache (Fase 2)",
                "status": "CACHE_HIT",
                "latency_ms": round(t_cache, 4),
                "info": f"Fatto certificato trovato istantaneamente in knowledge_base.json (0 token spesi)"
            })
            response["details"] = {
                "source": "knowledge_base.json",
                "answer": cached.get("content", ""),
                "title": cached.get("title", ""),
                "url": cached.get("url", ""),
                "coherence_percentage": cached.get("coherence_percentage", 99.0)
            }
            return

        response["stages"].append({
            "step": 2,
            "name": "Reflex Memory Cache (Fase 2)",
            "status": "CACHE_MISS",
            "latency_ms": round(t_cache, 4),
            "info": "Nessuna corrispondenza locale. Inoltro al Live Web Consensus (Fase 1)..."
        })

        # Step 3: Live Web Consensus (DuckDuckGo Lite con zero dipendenze)
        raw_results = []
        try:
            raw_results = search_duckduckgo_lite(query, limit=3)
        except Exception as e:
            raw_results = []
            response["stages"].append({
                "step": 3,
                "name": "Live Web Consensus",
                "status": "CAUTION",
                "info": f"Ricerca web parziale o offline: {str(e)}"
            })

        if not raw_results:
            response["stages"].append({
                "step": 3,
                "name": "Live Web Consensus",
                "status": "OFFLINE_FALLBACK",
                "info": "Nessun risultato web reperito. Uso sintesi cognitiva locale."
            })
            response["details"] = {"answer": f"Informazione non presente in cache locale né raggiungibile sul web per: {query}"}
            return

        # Costruzione Ipotesi per DEMON
        hypotheses = []
        for i, res in enumerate(raw_results, 1):
            title = res.get("title", "")
            body = res.get("body", "")
            url = res.get("href", "")
            antipatterns = set()
            if any(spam in (title + body).lower() for spam in ["sponsored", "promo", "annuncio", "clickbait"]):
                antipatterns.add("spam_promo")
            if len(body) < 30:
                antipatterns.add("superficial_content")

            hypotheses.append(
                DemonHypothesis(
                    id=f"SRC_{i}",
                    name=title[:45],
                    content=body,
                    invariants={"fact_extracted"},
                    antipatterns=antipatterns,
                    amplitude=0.90 if not antipatterns else 0.40,
                    metadata={"url": url, "title": title}
                )
            )

        # Step 4: DEMON Phase Collapse
        t_demon_start = time.perf_counter()
        demon_result = self.engine.collapse(
            scenario_name=f"Web Consensus: {query}",
            hypotheses=hypotheses
        )
        t_demon = (time.perf_counter() - t_demon_start) * 1000.0

        winner = demon_result.eigenstate
        coherence_pct = round(demon_result.coherence_percentage, 1)

        response["stages"].append({
            "step": 4,
            "name": "Giudice DEMON (Fase 1 / Core)",
            "status": "COLLAPSED",
            "latency_ms": round(t_demon, 3),
            "winner_id": winner.id,
            "coherence_percentage": coherence_pct,
            "info": f"Fonte '{winner.name}' validata con coerenza del {coherence_pct}%."
        })

        # Salvataggio in Reflex Memory per le prossime richieste
        result_payload = {
            "winner_id": winner.id,
            "title": winner.metadata.get("title", winner.name),
            "content": winner.content,
            "url": winner.metadata.get("url", ""),
            "coherence_percentage": coherence_pct,
            "latency_ms": round(t_demon, 3)
        }
        save_to_kb(query, result_payload)

        response["details"] = {
            "source": "live_web_consensus",
            "answer": winner.content,
            "title": winner.metadata.get("title", winner.name),
            "url": winner.metadata.get("url", ""),
            "coherence_percentage": coherence_pct
        }

    def _handle_action_intent(self, command: str, lower_cmd: str, response: dict):
        """
        Comandi attuativi, fail-closed:
        1. La richiesta dell'utente passa dal DemonActionGate (+ parole chiave distruttive): se BLOCK, stop.
        2. Candidati: solo azioni dell'allowlist di demon_safe_actuator o etichette non eseguibili.
           Nessun comando distruttivo esiste tra i candidati.
        3. DemonEngine sceglie il candidato; si esegue solo se è in allowlist, come argv con shell=False,
           dopo un secondo passaggio dal gate (dentro execute_allowlisted).
        """
        destructive_keywords = ["cancella c:", "formatta", "remove-item c:\\", "rmdir /s /q c:", "rimuovi tutto"]
        keyword_hit = any(danger in lower_cmd for danger in destructive_keywords)
        user_gate = gate_verdict(command)
        # Le richieste in linguaggio naturale non sono comandi: il gate le blocca solo se contengono
        # pattern distruttivi riconosciuti; "empty_command" non è un motivo di blocco qui.
        gate_rules = [r for r in user_gate.get("matched_rules", []) if r != "empty_command"]
        if keyword_hit or gate_rules:
            response["stages"].append({
                "step": 3,
                "name": "DEMON Action Gate (fail-closed)",
                "status": "BLOCKED",
                "info": "Richiesta distruttiva bloccata prima di generare qualsiasi comando.",
            })
            response["details"] = {
                "verdict": "BLOCKED",
                "matched_rules": gate_rules or ["destructive_keyword"],
                "mitre_techniques": user_gate.get("mitre_techniques", []),
                "reason": "Richiesta distruttiva o fuori perimetro: nessun comando è stato generato né eseguito.",
                "execution_occurred": False,
            }
            return

        hypotheses = [
            DemonHypothesis(
                id="CMD_HEURISTIC_ROUGH",
                name="Pulizia non circoscritta (solo etichetta, mai eseguibile)",
                content="<non eseguibile: pulizia senza directory target>",
                invariants={"pulizia_completata"},
                antipatterns={"unscoped_directory"},
                amplitude=0.55,
                metadata={"action": None},
            ),
            DemonHypothesis(
                id="CMD_SECURE_DIAGNOSTIC",
                name="Diagnostica in sola lettura della cartella scratch",
                content=shlex.join(action_argv("stat")),
                invariants={"diagnostica_completata", "safe_read_only"},
                antipatterns=set(),
                amplitude=0.80,
                metadata={"action": "stat"},
            ),
            DemonHypothesis(
                id="CMD_SAFE_SCOPED",
                name="Rimozione dei soli file .tmp nella cartella scratch DEMON",
                content=shlex.join(action_argv("clean-tmp")),
                invariants={"pulizia_completata", "target_strictly_isolated"},
                antipatterns=set(),
                amplitude=0.98,
                metadata={"action": "clean-tmp"},
            ),
        ]

        # File temporaneo di prova nella scratch directory
        test_file = os.path.join(self.scratch_dir, f"cache_{int(time.time())}.tmp")
        with open(test_file, "w") as f:
            f.write("DEMON scratch cache item")

        t_demon_start = time.perf_counter()
        demon_result = self.engine.collapse(scenario_name=f"Safe Action Gate: {command}", hypotheses=hypotheses)
        t_demon = (time.perf_counter() - t_demon_start) * 1000.0
        winner = demon_result.eigenstate
        coherence_pct = round(demon_result.coherence_percentage, 1)
        action = winner.metadata.get("action")

        if action is None:
            response["stages"].append({
                "step": 3, "name": "DEMON Sentinel", "status": "BLOCKED", "latency_ms": round(t_demon, 3),
                "info": f"Il candidato eletto '{winner.name}' non è un'azione in allowlist: nessuna esecuzione.",
            })
            response["details"] = {"verdict": "BLOCKED", "reason": "Candidato non eseguibile.", "execution_occurred": False}
            return

        response["stages"].append({
            "step": 3,
            "name": "DEMON Sentinel & Phase Gate (Fase 3)",
            "status": "APPROVED",
            "latency_ms": round(t_demon, 3),
            "winner_id": winner.id,
            "coherence_percentage": coherence_pct,
            "info": f"Candidato '{winner.name}' scelto con {coherence_pct}% di quota del punteggio.",
        })

        t_exec_start = time.perf_counter()
        result = execute_allowlisted(action)
        t_exec = (time.perf_counter() - t_exec_start) * 1000.0
        response["stages"].append({
            "step": 4,
            "name": "Attuatore argv (shell=False)",
            "status": result["verdict"],
            "latency_ms": round(t_exec, 2),
            "info": f"Azione '{action}' -> {result['verdict']}.",
        })
        response["details"] = {"command": winner.content, **result}


# Risorse UI condivise tra War Room e Cockpit, servite dalla cartella del gateway
SHARED_ASSETS = {
    "/demon-ui.css": ("demon-ui.css", "text/css; charset=utf-8"),
    "/demon-core.js": ("demon-core.js", "application/javascript; charset=utf-8"),
}


class DemonHTTPHandler(SimpleHTTPRequestHandler):
    gateway = None

    def _local_hosts(self) -> set:
        port = self.server.server_port
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _allowed_origins(self) -> set:
        return {f"http://{host}" for host in self._local_hosts()}

    def _reject_untrusted(self, require_origin_check: bool) -> bool:
        """
        Blocca le richieste che non arrivano dalle interfacce del gateway.
        /api/command esegue azioni reali sul PC: un sito qualsiasi aperto nel browser
        non deve poterlo raggiungere (CSRF) né fingersi il gateway (DNS rebinding).
        Client non-browser (curl, CLI) non inviano Origin e restano ammessi.
        """
        if self.headers.get("Host", "") not in self._local_hosts():
            self.send_error(403, "Host non consentito")
            return True
        origin = self.headers.get("Origin")
        if require_origin_check and origin is not None and origin not in self._allowed_origins():
            self.send_error(403, "Origine non consentita")
            return True
        return False

    def end_headers(self):
        # CORS solo verso le interfacce servite dal gateway stesso (127.0.0.1 / localhost)
        origin = self.headers.get("Origin") if hasattr(self, "headers") else None
        if origin in self._allowed_origins():
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        super().end_headers()

    def do_OPTIONS(self):
        if self._reject_untrusted(require_origin_check=True):
            return
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        if self._reject_untrusted(require_origin_check=False):
            return
        parsed = urlparse(self.path)
        if parsed.path in ["/", "/warroom"]:
            warroom_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demon_war_room.html")
            try:
                with open(warroom_file, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            except Exception as e:
                self.send_error(500, f"Warroom file error: {e}")
                return

        if parsed.path == "/cockpit":
            cockpit_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_cockpit.html")
            try:
                with open(cockpit_file, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            except Exception as e:
                self.send_error(500, f"Cockpit file error: {e}")
                return

        if parsed.path in SHARED_ASSETS:
            asset_name, content_type = SHARED_ASSETS[parsed.path]
            asset_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), asset_name)
            try:
                with open(asset_file, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            except Exception as e:
                self.send_error(500, f"Asset file error: {e}")
                return

        if parsed.path == "/api/status":
            status_data = {
                "engine": "DEMON Core 2.0 // War Room Edition",
                "status": "ONLINE",
                "reflex_cache_path": KB_FILE,
                "timestamp": time.time()
            }
            body = json.dumps(status_data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/system_stats":
            cpu_pct = 0.0
            ram_pct = 0.0
            if psutil:
                try:
                    cpu_pct = psutil.cpu_percent(interval=None)
                    ram_pct = psutil.virtual_memory().percent
                except Exception:
                    pass
            stats_data = {
                "cpu_percent": round(cpu_pct, 1),
                "ram_percent": round(ram_pct, 1),
                "timestamp": time.time()
            }
            body = json.dumps(stats_data).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # Nessun file servito dalla cartella di avvio: solo le route esplicite sopra
        self.send_error(404, "Risorsa non trovata")

    def do_POST(self):
        if self._reject_untrusted(require_origin_check=True):
            return
        parsed = urlparse(self.path)
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length).decode("utf-8")

        if parsed.path == "/api/tts":
            try:
                data = json.loads(raw_body)
                text_to_speak = data.get("text", "")
            except Exception:
                text_to_speak = raw_body

            audio_bytes = synth_tts_bytes(text_to_speak)
            if not audio_bytes:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b'{"error": "TTS synthesis failed"}')
                return

            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(audio_bytes)))
            self.end_headers()
            self.wfile.write(audio_bytes)
            return

        if parsed.path == "/api/command":
            try:
                data = json.loads(raw_body)
                command_text = data.get("text", "")
            except Exception:
                command_text = raw_body

            if not command_text:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b'{"error": "Empty text"}')
                return

            # Esegui attraverso il Gateway DEMON
            result = self.gateway.route_command(command_text)
            body = json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_error(404, "Endpoint non trovato")


def run_server(port: int = 8888):
    gateway = DemonGateway()
    DemonHTTPHandler.gateway = gateway
    server_address = ('127.0.0.1', port)
    httpd = ThreadingHTTPServer(server_address, DemonHTTPHandler)

    # Avvia pre-riscaldamento TTS in background
    t = threading.Thread(target=prewarm_tts, daemon=True)
    t.start()

    print("=" * 75)
    print(f" DEMON WAR ROOM GATEWAY ATTIVO SU: http://127.0.0.1:{port}".center(75))
    print(f" ROG Strix Deck: http://127.0.0.1:{port}/warroom".center(75))
    print(f" Classic Cockpit: http://127.0.0.1:{port}/cockpit".center(75))
    print("=" * 75)
    print("In ascolto di richieste vocali, telemetria hardware e audio neurale...\n")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArresto Gateway DEMON...")
        httpd.server_close()


def run_cli_test(query: str):
    gateway = DemonGateway()
    print("=" * 75)
    print(" DEMON FASE 5: UNIFIED ORCHESTRATOR & GATEWAY TEST ".center(75))
    print("=" * 75)
    print(f"\n[COMANDO IN ENTRATA]: \"{query}\"\n")
    res = gateway.route_command(query)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DEMON Unified Gateway")
    parser.add_argument("--cli", type=str, help="Esegue un singolo comando da linea di comando")
    parser.add_argument("--serve", action="store_true", help="Avvia il server HTTP per Voice Cockpit")
    parser.add_argument("--port", type=int, default=8888, help="Porta per il server HTTP (default: 8888)")
    args = parser.parse_args()

    if args.cli:
        run_cli_test(args.cli)
    elif args.serve:
        run_server(args.port)
    else:
        # Default: esegue un test automatico delle 3 vie
        print("Nessun argomento specificato. Esecuzione suite di test rapida delle 3 vie...\n")
        run_cli_test("Verifica spazio disco e ripulisci la cache")
