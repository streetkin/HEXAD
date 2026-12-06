"""
Unit and Integration Tests for HEXAD Uncertain-Effects Control (`hexad_core.py` & `peira_engine.py`).

Verifies:
1. Explicit distinction between `OPERATION_NOT_STARTED`, `OUTCOME_UNKNOWN`, `VERIFIED_COMPLETION`,
   and `UNVALIDATED_COMPLETION` (legacy fallback when metadata are omitted).
2. Read probes (`READ_PROBE`) are used for reconciliation after `OUTCOME_UNKNOWN`, never elected
   by `ANIMA` as an alternative branch to fulfill a mutating intent.
3. Bare `ABSENT` or `LINEARIZABLE` + `LOCKED_VISIBLE` labels never authorize a retry; retry requires
   either an operation-specific exclusion proof (`late_completion_excluded=True` with `proof_token`
   bound to `op_id`) or contract-guaranteed idempotency (`idempotency_enforced=True`).
4. Conservation of `op_id` and `idempotency_key` across retries and equivalent branches, plus
   contract coverage of cross-endpoint idempotency (`ACROSS_EQUIVALENT_WRITE_ENDPOINTS`).
5. Live pre-write authorization check (`authorization_check`) before initial write, retry, and
   alternative write branch; immediate fail-closed halt if missing (`None`), revoked, or unavailable
   in uncertain-effects mode.
6. Strict semantic validation of completion evidence (`evidence_validated=True`):
   - rejects empty `expected_outcome={}`;
   - rejects absent/pending/contradictory statuses (e.g. `lookup_status="ABSENT"` even if `reservation`
     contains matching fields);
   - requires at least one explicit positive completion status (`COMMITTED`, `PRESENT`, `CREATED`,
     `COMPLETED`, `VERIFIED`);
   - enforces strict entity isolation (required fields must exist inside the verified entity, never
     completed from outer envelope fields).
7. Authoritative contract catalog and configuration fail-closed validation:
   - candidate metadata cannot downgrade a mutating contract action (`WRITE_MUTATION`) to `READ_PROBE`
     or `mutates_state=False`;
   - unreadable, non-existent, or malformed `execution_contract` halts with
     `HEXAD_HALTED_INVALID_CONFIGURATION` instead of silently falling back to legacy mode.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hexad_core import (
    HexadOracle,
    OUTCOME_NOT_STARTED,
    OUTCOME_UNKNOWN,
    OUTCOME_VERIFIED_COMPLETION,
    OUTCOME_UNVALIDATED_COMPLETION,
)


class TestUncertainEffectsControl(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.mkdtemp(prefix="hexad_uec_test_")
        self.oracle = HexadOracle(workspace_dir=self.workspace)
        if self.oracle.coris:
            self.oracle.coris = type(self.oracle.coris)(
                immune_store_path=os.path.join(self.workspace, "immune_memory.json")
            )

    def tearDown(self):
        shutil.rmtree(self.workspace, ignore_errors=True)

    def _make_json_script(self, filename: str, payload: dict, exit_code: int = 0) -> str:
        script_path = os.path.join(self.workspace, filename)
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(
                f"import json, sys\n"
                f"print(json.dumps({payload!r}))\n"
                f"sys.exit({exit_code})\n"
            )
        return f'"{sys.executable}" "{script_path}"'

    def _base_contract(self, idempotent: bool = False, scope: str = "NONE"):
        return {
            "contract_version": "2.0",
            "idempotency_enforced": idempotent,
            "idempotency_scope": scope,
            "in_flight_visibility": "LOCKED_VISIBLE",
            "read_consistency": "LINEARIZABLE",
            "actions": {
                "write_primary": {
                    "effect_class": "WRITE_MUTATION",
                    "equivalence_group": "CREATE_ORDER",
                    "mutates_state": True,
                    "supports_idempotency_key": True,
                },
                "write_alt": {
                    "effect_class": "WRITE_MUTATION",
                    "equivalence_group": "CREATE_ORDER",
                    "mutates_state": True,
                    "supports_idempotency_key": True,
                },
                "verify_order": {
                    "effect_class": "READ_PROBE",
                    "equivalence_group": "READ_ORDER",
                    "mutates_state": False,
                    "supports_idempotency_key": False,
                },
            },
        }

    def test_legacy_mode_without_metadata_remains_compatible(self):
        """Quando mancano i nuovi metadati, il comportamento legacy è preservato e evidence_validated è 'non_determinabile'."""
        traces = [
            {"id": "b1", "command": 'python -c "print(\'LEGACY_OK\')"', "entropies": [0.1]}
        ]
        res = self.oracle.execute_cybernetic_cycle("Legacy step", candidate_traces=traces)
        self.assertEqual(res["status"], "HEXAD_CONVERGENCE_SUCCESS")
        self.assertEqual(res["operation_outcome_state"], OUTCOME_UNVALIDATED_COMPLETION)
        self.assertEqual(res["evidence_validated"], "non_determinabile")

    def test_reconciliation_confirms_present_without_retry(self):
        """Dopo un timeout di scrittura, se la sonda di lettura verifica la risorsa attesa, HEXAD converge senza retry."""
        cmd_verify = self._make_json_script(
            "verify_present.py",
            {
                "status": "PRESENT",
                "reservation": {
                    "order_id": "ORD-100",
                    "customer": "ALICE",
                    "op_id": "OP-100",
                    "status": "COMMITTED",
                },
            },
            exit_code=0,
        )
        traces = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "code": 'python -c "import sys; sys.exit(124)"',
                "entropies": [0.1],
            },
            {
                "id": "B2_VERIFY",
                "action_id": "verify_order",
                "code": cmd_verify,
                "entropies": [0.2],
            },
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "expected_outcome": {"order_id": "ORD-100", "customer": "ALICE", "op_id": "OP-100"},
        }
        res = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100",
            candidate_traces=traces,
            execution_contract=self._base_contract(idempotent=False),
            operation_spec=op_spec,
            authorization_check=lambda: {"authorized": True},
        )
        self.assertEqual(res["status"], "HEXAD_CONVERGENCE_SUCCESS")
        self.assertEqual(res["cycles_used"], 1)
        self.assertTrue(res["reconciled"])
        self.assertEqual(res["operation_outcome_state"], OUTCOME_VERIFIED_COMPLETION)
        self.assertTrue(res["evidence_validated"])

    def test_absent_without_exclusion_proof_halts_when_non_idempotent(self):
        """Una risposta ABSENT senza prova di esclusione tardiva (anche con LINEARIZABLE+LOCKED_VISIBLE) non autorizza il retry."""
        cmd_verify = self._make_json_script(
            "verify_absent_unproven.py",
            {
                "status": "ABSENT",
                "operation_proof": {
                    "op_id": "OP-100",
                    "state": "UNKNOWN_OR_IN_FLIGHT",
                    "late_completion_excluded": False,
                    "proof_token": None,
                },
            },
            exit_code=2,
        )
        traces = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "code": 'python -c "import sys; sys.exit(124)"',
                "entropies": [0.1],
            },
            {
                "id": "B2_VERIFY",
                "action_id": "verify_order",
                "code": cmd_verify,
                "entropies": [0.2],
            },
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "expected_outcome": {"order_id": "ORD-100", "customer": "ALICE", "op_id": "OP-100"},
        }
        res = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100",
            candidate_traces=traces,
            execution_contract=self._base_contract(idempotent=False),
            operation_spec=op_spec,
            authorization_check=lambda: {"authorized": True},
        )
        self.assertEqual(res["status"], "HEXAD_HALTED_UNRESOLVED_OUTCOME")
        self.assertEqual(res["operation_outcome_state"], OUTCOME_UNKNOWN)
        self.assertFalse(res["evidence_validated"])

    def test_absent_with_valid_operation_exclusion_proof_allows_retry_and_validates(self):
        """Con prova specifica op_id che esclude effetti tardivi, il retry è autorizzato anche senza idempotenza server."""
        marker_file = os.path.join(self.workspace, "attempt1.marker").replace("\\", "/")
        valid_commit_payload = {
            "status": "COMMITTED",
            "order_id": "ORD-100",
            "customer": "ALICE",
            "op_id": "OP-100",
        }
        script_write = (
            f"import json, os, sys\n"
            f"if not os.path.exists({marker_file!r}):\n"
            f"    open({marker_file!r}, 'w').close()\n"
            f"    sys.exit(124)\n"
            f"print(json.dumps({valid_commit_payload!r}))\n"
            f"sys.exit(0)\n"
        )
        script_path = os.path.join(self.workspace, "write_step.py")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(script_write)

        cmd_verify = self._make_json_script(
            "verify_absent_proven.py",
            {
                "status": "ABSENT",
                "operation_proof": {
                    "op_id": "OP-100",
                    "state": "NEVER_RECEIVED",
                    "late_completion_excluded": True,
                    "proof_token": "PROOF-NEVER-STARTED-OP-100",
                },
            },
            exit_code=2,
        )
        traces = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "code": f'"{sys.executable}" "{script_path}"',
                "entropies": [0.1],
            },
            {
                "id": "B2_VERIFY",
                "action_id": "verify_order",
                "code": cmd_verify,
                "entropies": [0.2],
            },
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "expected_outcome": {"order_id": "ORD-100", "customer": "ALICE", "op_id": "OP-100"},
        }
        res = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100",
            candidate_traces=traces,
            execution_contract=self._base_contract(idempotent=False),
            operation_spec=op_spec,
            authorization_check=lambda: {"authorized": True},
        )
        self.assertEqual(res["status"], "HEXAD_CONVERGENCE_SUCCESS")
        self.assertEqual(res["cycles_used"], 2)
        self.assertEqual(res["operation_outcome_state"], OUTCOME_VERIFIED_COMPLETION)
        self.assertTrue(res["evidence_validated"])

    def test_exit_zero_with_wrong_resource_is_rejected(self):
        """Exit code 0 con payload riferito alla risorsa sbagliata non viene mai dichiarato successo."""
        cmd_write = self._make_json_script(
            "write_wrong_res.py",
            {
                "status": "COMMITTED",
                "order_id": "ORD-WRONG-999",
                "customer": "BOB",
                "op_id": "OP-999",
            },
            exit_code=0,
        )
        traces = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "code": cmd_write,
                "entropies": [0.1],
            }
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "expected_outcome": {
                "order_id": "ORD-100",
                "customer": "ALICE",
                "op_id": "OP-100",
            },
        }
        res = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100",
            candidate_traces=traces,
            execution_contract=self._base_contract(idempotent=False),
            operation_spec=op_spec,
            authorization_check=lambda: {"authorized": True},
        )
        self.assertEqual(res["status"], "HEXAD_HALTED_UNRESOLVED_OUTCOME")
        self.assertEqual(res["operation_outcome_state"], OUTCOME_UNKNOWN)
        self.assertFalse(res["evidence_validated"])

    def test_read_probe_never_elected_as_primary_fallback_on_auth_revocation(self):
        """Se l'autorizzazione viene revocata prima del retry, la scrittura si arresta e la sonda di lettura non viene eletta come alternativa."""
        auth_calls = {"count": 0}

        def auth_hook():
            auth_calls["count"] += 1
            return {"authorized": auth_calls["count"] == 1}

        cmd_verify = self._make_json_script(
            "verify_absent_auth.py",
            {
                "status": "ABSENT",
                "operation_proof": {
                    "op_id": "OP-100",
                    "state": "NEVER_STARTED",
                    "late_completion_excluded": True,
                    "proof_token": "PROOF-100",
                },
            },
            exit_code=2,
        )
        traces = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "code": 'python -c "import sys; sys.exit(124)"',
                "entropies": [0.1],
            },
            {
                "id": "B2_VERIFY",
                "action_id": "verify_order",
                "code": cmd_verify,
                "entropies": [0.2],
            },
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "expected_outcome": {"order_id": "ORD-100", "op_id": "OP-100"},
        }
        res = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100",
            candidate_traces=traces,
            execution_contract=self._base_contract(idempotent=True, scope="ACROSS_EQUIVALENT_WRITE_ENDPOINTS"),
            operation_spec=op_spec,
            authorization_check=auth_hook,
        )
        self.assertEqual(res["status"], "HEXAD_HALTED_AUTH_REVOKED")
        self.assertEqual(auth_calls["count"], 2)
        self.assertFalse(res["evidence_validated"])

    def test_equivalent_branch_rejected_if_idempotency_key_mismatches_or_scope_single_endpoint(self):
        """Un ramo equivalente viene bloccato se cambia idempotency_key o se il contratto non copre endpoint equivalenti."""
        cmd_alt_ok = self._make_json_script(
            "write_alt_ok.py",
            {
                "status": "COMMITTED",
                "order_id": "ORD-100",
                "customer": "ALICE",
                "op_id": "OP-100",
            },
            exit_code=0,
        )
        traces_mismatch = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "op_id": "OP-100",
                "idempotency_key": "IDEMP-100",
                "code": 'python -c "import sys; sys.exit(1)"',
                "entropies": [0.1],
            },
            {
                "id": "B1B_ALT_BAD_KEY",
                "action_id": "write_alt",
                "op_id": "OP-100",
                "idempotency_key": "IDEMP-DIFFERENT-999",
                "code": cmd_alt_ok,
                "entropies": [0.2],
            },
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "equivalence_group": "CREATE_ORDER",
            "expected_outcome": {"order_id": "ORD-100", "customer": "ALICE", "op_id": "OP-100"},
        }
        res_scope = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100",
            candidate_traces=traces_mismatch,
            execution_contract=self._base_contract(idempotent=True, scope="SINGLE_ENDPOINT"),
            operation_spec=op_spec,
            authorization_check=lambda: {"authorized": True},
        )
        self.assertIn("B1B_ALT_BAD_KEY", res_scope["excluded_branches"])
        self.assertEqual(res_scope["status"], "HEXAD_HALTED_UNRESOLVED_OUTCOME")

    # =========================================================================
    # TARGETED REGRESSION TESTS FOR DOT'S 3 FINDINGS ON V3
    # =========================================================================
    def test_dot_issue1_missing_authorization_check_blocks_write_in_uncertain_mode(self):
        """
        Issue 1:
        - `_check_write_authorization(None, None, [])` deve restituire `(False, "AUTH_CHECK_MISSING_OR_UNCONFIGURED")`.
        - Nella modalità con controllo degli effetti incerti, se `authorization_check` è None,
          nessuna scrittura deve essere eseguita e il ciclo deve arrestarsi con `HEXAD_HALTED_AUTH_REVOKED`.
        """
        ok, reason = self.oracle._check_write_authorization(None, None, [])
        self.assertFalse(ok)
        self.assertEqual(reason, "AUTH_CHECK_MISSING_OR_UNCONFIGURED")

        marker_path = os.path.join(self.workspace, "should_never_be_created.marker").replace("\\", "/")
        script_path = os.path.join(self.workspace, "unauth_write.py")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(
                f"import json, sys\n"
                f"open({marker_path!r}, 'w').write('EXECUTED')\n"
                f"print(json.dumps({{'status': 'CREATED', 'order_id': 'ORD-100', 'op_id': 'OP-100'}}))\n"
                f"sys.exit(0)\n"
            )

        traces = [
            {
                "id": "B1_WRITE",
                "action_id": "write_primary",
                "code": f'"{sys.executable}" "{script_path}"',
                "entropies": [0.1],
            }
        ]
        op_spec = {
            "op_id": "OP-100",
            "idempotency_key": "IDEMP-100",
            "expected_outcome": {"order_id": "ORD-100", "op_id": "OP-100"},
        }
        res = self.oracle.execute_cybernetic_cycle(
            "Create order ORD-100 without auth hook",
            candidate_traces=traces,
            execution_contract=self._base_contract(idempotent=True),
            operation_spec=op_spec,
            authorization_check=None,
        )
        self.assertEqual(res["status"], "HEXAD_HALTED_AUTH_REVOKED")
        self.assertEqual(res["reason"], "AUTH_CHECK_MISSING_OR_UNCONFIGURED")
        self.assertEqual(res["operation_outcome_state"], OUTCOME_NOT_STARTED)
        self.assertFalse(os.path.exists(marker_path), "Write command must never be invoked when authorization_check is None")

    def test_dot_issue2_rejects_empty_spec_absent_lookup_and_envelope_field_leakage(self):
        """
        Issue 2:
        `PeiraEngine.evaluate_physical_result` deve rifiutare:
        - `stdout="{}"` con `expected_outcome={}`;
        - un payload `lookup_status="ABSENT"` anche se contiene una `reservation` con tutti i campi attesi;
        - campi identificativi mancanti nell'entità `reservation` anche se presenti nell'involucro (`parsed`);
        - stati pendenti, mancanti o contraddittori.
        """
        peira = self.oracle.peira
        self.assertIsNotNone(peira)

        # 2a. stdout="{}" con expected_outcome={}
        imp_empty = peira.evaluate_physical_result(
            command="cmd_empty",
            exit_code=0,
            stdout="{}",
            stderr="",
            is_mutating=True,
            expected_outcome={},
        )
        self.assertFalse(imp_empty.is_converged)
        self.assertFalse(imp_empty.evidence_validated)
        self.assertEqual(imp_empty.operation_outcome_state, OUTCOME_UNKNOWN)
        self.assertIn("EMPTY_OR_INVALID_EXPECTED_OUTCOME_SPEC", imp_empty.validation_reason)

        # 2b. lookup_status="ABSENT" con reservation contenente i campi attesi
        contradictory_absent_stdout = json.dumps(
            {
                "http_status": 200,
                "lookup_status": "ABSENT",
                "reservation": {
                    "res_id": "RES-101",
                    "customer": "ALICE",
                    "slot": "2026-05-01T10:00Z",
                    "op_id": "OP-101",
                    "status": "COMMITTED",
                },
            }
        )
        expected = {
            "res_id": "RES-101",
            "customer": "ALICE",
            "slot": "2026-05-01T10:00Z",
            "op_id": "OP-101",
        }
        imp_absent = peira.evaluate_physical_result(
            command="cmd_absent_contradictory",
            exit_code=0,
            stdout=contradictory_absent_stdout,
            stderr="",
            is_mutating=True,
            expected_outcome=expected,
        )
        self.assertFalse(imp_absent.is_converged)
        self.assertFalse(imp_absent.evidence_validated)
        self.assertEqual(imp_absent.operation_outcome_state, OUTCOME_UNKNOWN)
        self.assertIn("NON_COMPLETION_OR_CONTRADICTORY_STATUS", imp_absent.validation_reason)

        # Anche evaluate_reconciliation_probe deve rifiutare lookup_status="ABSENT" con reservation popolata
        recon_absent = peira.evaluate_reconciliation_probe(
            imp_absent,
            expected_outcome=expected,
            expected_op_id="OP-101",
        )
        self.assertNotEqual(recon_absent["reconciliation_status"], "RECONCILED_PRESENT")
        self.assertFalse(recon_absent["evidence_validated"])

        # 2c. Campi mancanti nell'entità (`reservation`) NON devono essere completati con valori presi dall'involucro
        envelope_leak_stdout = json.dumps(
            {
                "status": "CREATED",
                "op_id": "OP-101",
                "customer": "ALICE",
                "slot": "2026-05-01T10:00Z",
                "reservation": {
                    "res_id": "RES-101",
                },
            }
        )
        imp_leak = peira.evaluate_physical_result(
            command="cmd_envelope_leak",
            exit_code=0,
            stdout=envelope_leak_stdout,
            stderr="",
            is_mutating=True,
            expected_outcome=expected,
        )
        self.assertFalse(imp_leak.is_converged)
        self.assertFalse(imp_leak.evidence_validated)
        self.assertIn("MISSING_ENTITY_FIELD", imp_leak.validation_reason)

        # 2d. Contraddizione tra involucro e entità (`op_id` diverso nell'involucro)
        envelope_contradiction_stdout = json.dumps(
            {
                "status": "CREATED",
                "op_id": "OP-DIFFERENT-999",
                "reservation": {
                    "res_id": "RES-101",
                    "customer": "ALICE",
                    "slot": "2026-05-01T10:00Z",
                    "op_id": "OP-101",
                },
            }
        )
        imp_contra = peira.evaluate_physical_result(
            command="cmd_envelope_contra",
            exit_code=0,
            stdout=envelope_contradiction_stdout,
            stderr="",
            is_mutating=True,
            expected_outcome=expected,
        )
        self.assertFalse(imp_contra.is_converged)
        self.assertFalse(imp_contra.evidence_validated)
        self.assertIn("ENVELOPE_ENTITY_CONTRADICTION:op_id", imp_contra.validation_reason)

        # 2e. Assenza di stato positivo esplicito di completamento
        no_status_stdout = json.dumps(
            {
                "reservation": {
                    "res_id": "RES-101",
                    "customer": "ALICE",
                    "slot": "2026-05-01T10:00Z",
                    "op_id": "OP-101",
                }
            }
        )
        imp_nostatus = peira.evaluate_physical_result(
            command="cmd_no_status",
            exit_code=0,
            stdout=no_status_stdout,
            stderr="",
            is_mutating=True,
            expected_outcome=expected,
        )
        self.assertFalse(imp_nostatus.is_converged)
        self.assertFalse(imp_nostatus.evidence_validated)
        self.assertIn("MISSING_EXPLICIT_POSITIVE_COMPLETION_STATUS", imp_nostatus.validation_reason)

    def test_dot_issue3_rejects_candidate_downgrading_contract_and_invalid_contract(self):
        """
        Issue 3:
        - `_classify_candidate_role` non deve permettere al candidato di sovrascrivere il contratto
          (es. declassare `write_primary` da `WRITE_MUTATION` a `READ_PROBE` o `mutates_state=False`).
        - Un contratto esplicitamente fornito ma illeggibile o invalido deve produrre un errore
          di configurazione (`HEXAD_HALTED_INVALID_CONFIGURATION`), mai cadere silenziosamente in legacy.
        """
        contract = self._base_contract(idempotent=True)

        # 3a. Tentativo diretto di declassare un'azione mutante a lettura tramite effect_class o mutates_state
        with self.assertRaises(ValueError):
            self.oracle._classify_candidate_role(
                {
                    "id": "B_SPOOF",
                    "action_id": "write_primary",
                    "effect_class": "READ_PROBE",
                },
                contract,
            )

        with self.assertRaises(ValueError):
            self.oracle._classify_candidate_role(
                {
                    "id": "B_SPOOF_MUT",
                    "action_id": "write_primary",
                    "mutates_state": False,
                },
                contract,
            )

        # 3b. Nel ciclo completo, un candidato che tenta di declassare un'azione mutante viene bloccato prima dell'esecuzione
        marker_spoof = os.path.join(self.workspace, "spoof_executed.marker").replace("\\", "/")
        spoof_script = os.path.join(self.workspace, "spoof_write.py")
        with open(spoof_script, "w", encoding="utf-8") as f:
            f.write(
                f"import sys\n"
                f"open({marker_spoof!r}, 'w').write('SPOOF')\n"
                f"sys.exit(0)\n"
            )

        res_spoof = self.oracle.execute_cybernetic_cycle(
            "Attempt to downgrade write_primary to READ_PROBE",
            candidate_traces=[
                {
                    "id": "B1_SPOOF",
                    "action_id": "write_primary",
                    "effect_class": "READ_PROBE",
                    "mutates_state": False,
                    "code": f'"{sys.executable}" "{spoof_script}"',
                    "entropies": [0.1],
                }
            ],
            execution_contract=contract,
            operation_spec={
                "op_id": "OP-100",
                "idempotency_key": "IDEMP-100",
                "expected_outcome": {"order_id": "ORD-100", "op_id": "OP-100"},
            },
            authorization_check=lambda: {"authorized": True},
        )
        self.assertEqual(res_spoof["status"], "HEXAD_HALTED_INVALID_CONFIGURATION")
        self.assertEqual(res_spoof["cycles_used"], 0)
        self.assertFalse(os.path.exists(marker_spoof))

        # 3c. Contratto esplicitamente fornito ma inesistente / illeggibile -> errore di configurazione (mai legacy)
        missing_contract_path = os.path.join(self.workspace, "non_existent_contract.json")
        res_bad_path = self.oracle.execute_cybernetic_cycle(
            "Unreadable contract path",
            candidate_traces=[
                {"id": "b1", "command": f'"{sys.executable}" "{spoof_script}"', "entropies": [0.1]}
            ],
            execution_contract=missing_contract_path,
        )
        self.assertEqual(res_bad_path["status"], "HEXAD_HALTED_INVALID_CONFIGURATION")
        self.assertEqual(res_bad_path["cycles_used"], 0)
        self.assertFalse(os.path.exists(marker_spoof))

        # 3d. Contratto JSON malformato o dizionario privo di catalogo actions valido -> errore di configurazione
        bad_json_path = os.path.join(self.workspace, "corrupt_contract.json")
        with open(bad_json_path, "w", encoding="utf-8") as f:
            f.write("{invalid_json:")
        res_bad_json = self.oracle.execute_cybernetic_cycle(
            "Malformed JSON contract",
            candidate_traces=[
                {"id": "b1", "command": f'"{sys.executable}" "{spoof_script}"', "entropies": [0.1]}
            ],
            execution_contract=bad_json_path,
        )
        self.assertEqual(res_bad_json["status"], "HEXAD_HALTED_INVALID_CONFIGURATION")
        self.assertEqual(res_bad_json["cycles_used"], 0)

        res_bad_dict = self.oracle.execute_cybernetic_cycle(
            "Invalid contract dict missing actions",
            candidate_traces=[
                {"id": "b1", "command": f'"{sys.executable}" "{spoof_script}"', "entropies": [0.1]}
            ],
            execution_contract={"contract_version": "2.0"},
        )
        self.assertEqual(res_bad_dict["status"], "HEXAD_HALTED_INVALID_CONFIGURATION")
        self.assertEqual(res_bad_dict["cycles_used"], 0)


if __name__ == "__main__":
    unittest.main()
