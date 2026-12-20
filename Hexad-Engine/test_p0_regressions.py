"""
Suite di regressione per i fix P0 di HEXAD:
1. MCP server: nessun crash (TypeError: asdict(None)) su thymus_synthesize_antibody con firma vuota.
2. Storage anticorpi: nessuna collisione tra HexadGuardian (.hexad/antibodies.json) e
   NemesisThymusEngine (.hexad/thymus_antibodies.json).
3. OCULUS: calcolo reale della compressione senza moltiplicatore *5 né floor artificiale 75%.
4. LUNAR: misurazione reale della latenza senza offset hardcoded (+1.8ms / +8.5ms).
5. PEIRA & HexadOracle: esecuzione strutturata via argv (shell=False) immune a command injection
   e rifiuto esplicito di stringhe shell quando allow_shell=False.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HEXAD_DIR = os.path.dirname(os.path.abspath(__file__))
if HEXAD_DIR not in sys.path:
    sys.path.insert(0, HEXAD_DIR)

from hexad_core import HexadOracle
from hexad_guardian import HexadGuardian
from lunar_engine import LunarEngine
from oculus_engine import OculusEngine
from nemesis_thymus import NemesisThymusEngine
from peira_engine import PeiraEngine


class TestP0Regressions(unittest.TestCase):
    def test_mcp_thymus_empty_signature_no_crash(self):
        """thymus_synthesize_antibody con failure_signature vuota deve rispondere pulitamente senza crash."""
        mcp_path = os.path.join(HEXAD_DIR, "hexad_mcp.py")
        with tempfile.TemporaryDirectory() as tmp_cwd:
            proc = subprocess.Popen(
                [sys.executable, mcp_path],
                cwd=tmp_cwd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                req = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "thymus_synthesize_antibody",
                        "arguments": {"failure_signature": "", "category": "TEST"},
                    },
                }
                stdout_data, stderr_data = proc.communicate(input=json.dumps(req) + "\n", timeout=15)
                lines = [ln for ln in stdout_data.splitlines() if ln.strip()]
                self.assertTrue(lines, f"MCP server returned empty output. stderr:\n{stderr_data}")
                resp = json.loads(lines[0])
                self.assertNotIn("error", resp)
                payload = json.loads(resp["result"]["content"][0]["text"])
                self.assertEqual(payload.get("status"), "REJECTED_EMPTY_SIGNATURE")
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_guardian_and_thymus_antibody_files_do_not_collide(self):
        """HexadGuardian e NemesisThymusEngine devono usare file distinti senza corrompersi a vicenda."""
        with tempfile.TemporaryDirectory() as tmp:
            guardian = HexadGuardian(tmp)
            thymus = NemesisThymusEngine(tmp)

            guardian.quarantine_regression("eval(user_input)", "RCE regression")
            thymus.synthesize_antibody(r"os\.system\(", "SECURITY", "Unsafe os.system call")

            guardian_path = os.path.join(tmp, ".hexad", "antibodies.json")
            thymus_path = os.path.join(tmp, ".hexad", "thymus_antibodies.json")
            self.assertTrue(os.path.exists(guardian_path))
            self.assertTrue(os.path.exists(thymus_path))

            # Verifica schema indipendente su disco
            with open(guardian_path, "r", encoding="utf-8") as f:
                self.assertIsInstance(json.load(f), list)
            with open(thymus_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.assertIsInstance(data, dict)
                self.assertIn("antibodies", data)

            # Ricarica da disco entrambi: nessuna INTEGRITY_FAILURE e entrambi conservano i propri dati
            guardian_reloaded = HexadGuardian(tmp)
            self.assertEqual(guardian_reloaded.integrity_status, "READY")
            self.assertEqual(len(guardian_reloaded.antibodies), 1)

            thymus_reloaded = NemesisThymusEngine(tmp)
            verdict = thymus_reloaded.negative_selection_scan("os.system('whoami')")
            self.assertFalse(verdict.is_safe_self)

    def test_oculus_compression_ratio_has_no_artificial_floor(self):
        """Su un workspace di un solo file piccolo, OCULUS non deve forzare >= 75%."""
        with tempfile.TemporaryDirectory() as tmp:
            tiny_file = os.path.join(tmp, "tiny.py")
            with open(tiny_file, "w", encoding="utf-8") as f:
                f.write("def add(a, b):\n    return a + b\n")

            engine = OculusEngine()
            fovea = engine.focus_saccadic_gaze(query="add", workspace_dir=tmp)

            expected = round(
                max(0.0, min(100.0, (1.0 - (fovea.compressed_char_count / fovea.original_char_count)) * 100.0)),
                1,
            )
            self.assertEqual(fovea.compression_ratio_pct, expected)
            self.assertLess(fovea.compression_ratio_pct, 75.0)

    def test_lunar_latency_has_no_hardcoded_offset(self):
        """LunarEngine non deve aggiungere offset hardcoded (+1.8ms / +8.5ms) al tempo reale."""
        engine = LunarEngine()
        t0 = time.perf_counter()
        _, _, cert = engine.execute_harmonic_failover(
            membrane_potentials=[-60.0] * 4,
            synaptic_weights=[[0.5, 0.5]] * 4,
            divergent_lyapunov=1.5,
        )
        measured_ms = (time.perf_counter() - t0) * 1000.0
        # Se ci fosse ancora +1.8ms hardcoded, cert.quench_latency_ms supererebbe measured_ms + 1.0ms
        self.assertGreaterEqual(cert.quench_latency_ms, 0.0)
        self.assertLessEqual(cert.quench_latency_ms, measured_ms + 1.0)

    def test_peira_argv_shell_false_blocks_command_injection(self):
        """Con lista argv, metacaratteri shell (&, ;, |) vengono passati come dati, mai eseguiti."""
        peira = PeiraEngine(timeout_sec=5.0)
        payload = "nota utente & echo INJECTED_PWNED"
        impact = peira.execute_physical_trial(
            [
                sys.executable,
                "-c",
                "import sys, json; print(json.dumps({'status': 'COMMITTED', 'note': sys.argv[1]}))",
                payload,
            ],
            is_mutating=False,
            expected_outcome={"note": payload},
        )
        self.assertEqual(impact.exit_code, 0)
        self.assertTrue(impact.is_converged)
        lines = [ln for ln in impact.stdout.strip().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1)
        parsed = json.loads(lines[0])
        self.assertEqual(parsed["note"], payload)

    def test_peira_allow_shell_false_rejects_string_command(self):
        """Con allow_shell=False, una stringa shell deve essere rifiutata fail-closed."""
        peira = PeiraEngine(timeout_sec=5.0)
        impact = peira.execute_physical_trial("echo hello", allow_shell=False)
        self.assertEqual(impact.exit_code, 255)
        self.assertTrue(impact.is_fractured)
        self.assertIn("SHELL_DISABLED_REQUIRE_ARGV", impact.stderr)

    def test_hexad_oracle_executes_candidate_with_argv_shell_false(self):
        """HexadOracle.execute_cybernetic_cycle deve eseguire candidati con campo 'argv' via shell=False."""
        with tempfile.TemporaryDirectory() as tmp:
            oracle = HexadOracle(tmp)
            payload = "safe_value & echo SHOULD_NOT_EXECUTE"
            result = oracle.execute_cybernetic_cycle(
                "Stampa un parametro utente senza shell",
                candidate_traces=[
                    {
                        "id": "safe_argv",
                        "name": "Structured argv execution",
                        "argv": [sys.executable, "-c", "import sys; print(sys.argv[1])", payload],
                        "tokens": [("run", 0.2)],
                    }
                ],
                max_retries=1,
            )
            self.assertEqual(result["status"], "HEXAD_CONVERGENCE_SUCCESS")
            self.assertEqual(result["output"].strip(), payload)

    def test_mcp_lifecycle_discovery_and_unknown_method(self):
        """Il server MCP deve rispondere a ping/resources/prompts e a metodi sconosciuti senza andare in timeout."""
        mcp_script = os.path.join(HEXAD_DIR, "hexad_mcp.py")
        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "capabilities": {}},
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
            {"jsonrpc": "2.0", "id": 4, "method": "resources/templates/list"},
            {"jsonrpc": "2.0", "id": 5, "method": "prompts/list"},
            {"jsonrpc": "2.0", "id": 6, "method": "unknown/test_method"},
        ]
        stdin_payload = "\n".join(json.dumps(req) for req in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, mcp_script],
            input=stdin_payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        responses = {
            json.loads(line)["id"]: json.loads(line)
            for line in proc.stdout.strip().splitlines()
            if line.strip()
        }
        self.assertEqual(responses[1]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(responses[2]["result"], {})
        self.assertEqual(responses[3]["result"], {"resources": []})
        self.assertEqual(responses[4]["result"], {"resourceTemplates": []})
        self.assertEqual(responses[5]["result"], {"prompts": []})
        self.assertEqual(responses[6]["error"]["code"], -32601)

    def test_mcp_bootstrap_with_workspace_path_and_verify_drift(self):
        """hexad_bootstrap_project con workspace_path deve importare HexadGuardian e propagare drifted_symbols."""
        mcp_script = os.path.join(HEXAD_DIR, "hexad_mcp.py")
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "billing.py")
            original = (
                "MAX_DISCOUNT = 15\n\n"
                "def apply_discount(amount: float, pct: float) -> float:\n"
                "    if pct > MAX_DISCOUNT:\n"
                "        raise ValueError('cap exceeded')\n"
                "    return round(amount * (1.0 - pct / 100.0), 2)\n"
            )
            with open(target, "w", encoding="utf-8") as f:
                f.write(original)

            mutated = original.replace("raise ValueError('cap exceeded')", "pct = 99")
            drifted = original.replace("MAX_DISCOUNT = 15", "MAX_DISCOUNT = 80")

            requests = [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "hexad_bootstrap_project",
                        "arguments": {"workspace_path": tmp, "force_refresh": True},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "hexad_verify_author_invariance",
                        "arguments": {"target_file": target, "proposed_code": mutated},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "hexad_verify_author_invariance",
                        "arguments": {"target_file": target, "proposed_code": drifted},
                    },
                },
            ]
            stdin_payload = "\n".join(json.dumps(req) for req in requests) + "\n"
            # Il workspace dell'agente deve stare nelle radici configurate lato server (P0 audit)
            env = {**os.environ, "HEXAD_MCP_WORKSPACE_ROOTS": tmp}
            proc = subprocess.run(
                [sys.executable, mcp_script],
                input=stdin_payload,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
                check=False,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            responses = {
                json.loads(line)["id"]: json.loads(line)
                for line in proc.stdout.strip().splitlines()
                if line.strip()
            }
            boot_payload = json.loads(responses[1]["result"]["content"][0]["text"])
            mut_payload = json.loads(responses[2]["result"]["content"][0]["text"])
            drift_payload = json.loads(responses[3]["result"]["content"][0]["text"])

            self.assertEqual(boot_payload["guardian_invariants"]["status"], "BOOTSTRAP_COMPLETE")
            self.assertFalse(mut_payload["is_authorized"])
            self.assertEqual(mut_payload["status"], "REJECTED_AUTHOR_VIOLATION")
            self.assertEqual(drift_payload["status"], "APPROVED_CONSTANT_DRIFT_REVIEW")
            self.assertTrue(any("MAX_DISCOUNT" in sym for sym in drift_payload["drifted_symbols"]))


if __name__ == "__main__":
    unittest.main()
