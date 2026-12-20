"""
PEIRA Engine: The Empirical Grounding, Physical Impact & Closed-Loop Crucible.

Pillar 6 of the Cybernetic Oracle Hexad:
1. OCULUS (The Senses)    -> Sensory manifold & foveal compression.
2. CORIS  (The Heart)     -> Homeostasis, free energy & immune antibodies.
3. ANIMA  (The Mind)      -> Variational path-integral & continuous action phase.
4. MNEME  (The Stability) -> Lyapunov stability invariant & Ricci curvature flow.
5. DEMON  (The Muscle)    -> Safe deterministic OS enclave actuation.
6. PEIRA  (The Crucible)  -> Physical silicon trial, empirical delta Δ measurement,
                             and closed-loop fracture feedback injection.

Mathematical Formulation:
- Empirical Delta: Delta_emp = || y_physical - y_simulated ||
- State 1: Absolute Convergence (Delta_emp == 0) -> Release invariant to user/reality.
- State 2: Thermodynamic Fracture (Delta_emp != 0) -> Shatter theoretical manifold &
  inject raw failure coordinates directly into OCULUS, CORIS, and MNEME.
"""

import os
import sys
import time
import re
import json
import subprocess
import hashlib
import shlex
import shutil
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple, Callable, Union


# Stati espliciti dell'operazione rispetto alla realtà esterna
OUTCOME_NOT_STARTED = "OPERATION_NOT_STARTED"
OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
OUTCOME_VERIFIED_COMPLETION = "VERIFIED_COMPLETION"
OUTCOME_UNVALIDATED_COMPLETION = "UNVALIDATED_COMPLETION"

# Stati espliciti ammessi come prova positiva di completamento
POSITIVE_COMPLETION_STATUSES = (
    "COMMITTED",
    "PRESENT",
    "CREATED",
    "COMPLETED",
    "VERIFIED",
)

# Stati negativi, pendenti, transitori o ambigui che invalidano qualsiasi prova di completamento
NON_COMPLETION_STATUSES = {
    "ABSENT",
    "NOT_FOUND",
    "MISSING",
    "NONE",
    "NULL",
    "PENDING",
    "IN_FLIGHT",
    "IN_FLIGHT_PENDING",
    "IN_FLIGHT_HIDDEN",
    "UNKNOWN",
    "UNKNOWN_OR_IN_FLIGHT",
    "UNKNOWN_POSSIBLE_IN_FLIGHT",
    "UNKNOWN_STALE_REPLICA",
    "UNKNOWN_NO_TOMBSTONE",
    "NEVER_STARTED",
    "NEVER_RECEIVED",
    "NEVER_RECEIVED_TOMBSTONED",
    "ABORTED",
    "ABORTED_BEFORE_COMMIT",
    "FAILED",
    "ERROR",
    "REVOKED",
    "REJECTED",
    "STALE",
    "UNAVAILABLE",
    "TIMEOUT",
    "UNRESOLVED",
}

STATUS_FIELD_NAMES = (
    "status",
    "lookup_status",
    "state",
    "operation_state",
    "terminal_state",
    "result_status",
    "verification_status",
    "outcome",
)


@dataclass
class EmpiricalImpact:
    """Risultato dell'impatto fisico reale contro il silicio/OS."""
    command: str
    exit_code: int
    wall_time_ms: float
    stdout: str
    stderr: str
    delta_empirico: float               # Distanza empirica da y* (0 = convergenza perfetta)
    is_converged: bool                  # True se Delta == 0
    is_fractured: bool                  # True se Delta > 0 (crash / errore reale)
    fault_file: Optional[str] = None    # File su cui si è verificata la frattura
    fault_line: Optional[int] = None    # Riga del crash
    error_type: Optional[str] = None    # Tipo eccezione (es. AssertionError, SegFault, ImportError)
    antigen_signature: Optional[str] = None # Firma per la generazione anticorpi in CORIS
    raw_traceback: Optional[str] = None
    operation_outcome_state: str = OUTCOME_UNVALIDATED_COMPLETION
    evidence_received: bool = False
    evidence_validated: Optional[bool] = None
    validation_reason: Optional[str] = None
    parsed_payload: Optional[Dict[str, Any]] = None
    timestamp: float = field(default_factory=time.time)


@dataclass
class FractureInjectionPayload:
    """Payload di frattura iniettato a monte per resettare il ciclo vitale."""
    fault_epicenter: str                # file:line
    target_fovea_query: str             # Query per forzare il saccade di OCULUS
    coris_epitope_signature: str        # Firma antigene per CORIS
    mneme_invalidated_state: List[float]# Vettore di stato rigettato da marcare instabile
    anima_penalized_pattern: str        # Pattern da sopprimere in ANIMA
    diagnostic_summary: str


# =============================================================================
# ESECUZIONE SICURA: stringa -> argv (shell=False), mai interpretata da una shell
# =============================================================================
# Operatori di concatenazione/redirezione che una shell interpreterebbe (fuori dalle virgolette)
_UNQUOTED_SHELL_METACHARS = set(";&|<>`\n\r")
# Programmi che reintroducono una shell (o un interprete di comandi) dentro argv
SHELL_LAUNCHERS = frozenset({
    "cmd", "command", "powershell", "pwsh", "bash", "sh", "zsh", "dash", "fish",
    "ksh", "csh", "tcsh", "wsl", "busybox", "env", "start", "runas", "schtasks",
})
# Builtin di cmd.exe ammessi (sola lettura) quando non esiste un eseguibile omonimo
_WINDOWS_READONLY_BUILTINS = frozenset({"echo", "type", "dir", "ver", "vol"})
# Caratteri che cmd.exe interpreta anche senza operatori (espansioni, escape)
_CMD_UNSAFE_CHARS = set("%^!\"&|<>()")


def _unquoted_metachar(command: str) -> Optional[str]:
    """Primo metacarattere di shell fuori dalle virgolette (o '$(' ), altrimenti None."""
    quote: Optional[str] = None
    prev = ""
    for ch in command:
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch in _UNQUOTED_SHELL_METACHARS:
            return repr(ch)
        elif ch == "(" and prev == "$":
            return "'$('"
        prev = ch
    if quote:
        return "UNBALANCED_QUOTE"
    return None


def parse_command_to_safe_argv(command: str) -> Tuple[Optional[Union[List[str], str]], Optional[str]]:
    """
    Converte una stringa di comando in un target eseguibile con shell=False.

    Rifiuta (ritorna (None, motivo)):
    - operatori di concatenazione/redirezione/sostituzione fuori dalle virgolette;
    - lanciatori di shell (cmd, powershell, bash, ...), che reintrodurrebbero l'interprete.
    Sui builtin di sola lettura di cmd.exe (echo, dir, ...) senza eseguibile omonimo,
    usa `cmd /d /c` solo se gli argomenti non contengono caratteri che cmd espande.
    """
    if not isinstance(command, str) or not command.strip():
        return None, "EMPTY_COMMAND"
    bad = _unquoted_metachar(command)
    if bad:
        return None, f"SHELL_METACHAR_REJECTED: {bad} (concatenazione/redirezione non ammessa, usa argv)"
    try:
        lexer = shlex.shlex(command, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        lexer.escape = ""  # i backslash dei percorsi Windows restano letterali
        argv = list(lexer)
    except ValueError as exc:
        return None, f"UNPARSEABLE_COMMAND: {exc}"
    if not argv:
        return None, "EMPTY_COMMAND"

    program = os.path.basename(argv[0]).lower()
    for suffix in (".exe", ".com", ".bat", ".cmd"):
        if program.endswith(suffix):
            program = program[: -len(suffix)]
            break
    if program in SHELL_LAUNCHERS:
        return None, f"SHELL_LAUNCHER_REJECTED: '{argv[0]}' reintroduce un interprete di comandi"
    if argv[0].lower().endswith((".bat", ".cmd")):
        return None, f"BATCH_SCRIPT_REJECTED: '{argv[0]}' viene eseguito da cmd.exe"

    if os.name == "nt" and program in _WINDOWS_READONLY_BUILTINS and shutil.which(argv[0]) is None:
        if any(c in _CMD_UNSAFE_CHARS for arg in argv[1:] for c in arg):
            return None, "CMD_BUILTIN_UNSAFE_ARGS: caratteri espansi da cmd.exe negli argomenti"
        return "cmd /d /c " + " ".join(argv), None
    return argv, None


# =============================================================================
# ALLOWLIST STRETTA (modalità governata: server MCP e input proveniente da agenti)
# =============================================================================
# Ammesso SOLO ciò che è elencato qui; tutto il resto è rifiutato prima dell'esecuzione.
# Il programma deve essere un nome nudo (niente percorsi), risolto nel PATH fuori dal workspace:
# un `git.exe` o `python.exe` piantato nella cartella di lavoro non viene mai eseguito.
_PY_NAMES = frozenset({"python", "python3", "py"})
_PY_SAFE_FLAGS = frozenset({"-B", "-u", "-I", "-E", "-s", "-q"})
_PY_ALLOWED_MODULES = frozenset({"pytest", "unittest", "py_compile", "compileall"})
_PY_SCRIPT_SUFFIXES = (".py",)
_NODE_SCRIPT_SUFFIXES = (".js", ".mjs", ".cjs")
_GIT_READONLY_SUBCOMMANDS = frozenset({
    "status", "diff", "log", "show", "rev-parse", "ls-files", "blame", "describe", "shortlog",
})
# Opzioni git che scrivono file, leggono fuori dal repo o lanciano programmi esterni
_GIT_FORBIDDEN_ARG_PREFIXES = ("--output", "--no-index", "--ext-diff", "--textconv", "--exec", "-o")
_NPM_ALLOWED_SCRIPTS = frozenset({"test", "build", "lint", "typecheck", "check"})
_VERSION_FLAGS = frozenset({"--version", "-V", "-v"})
_READONLY_PATH_BUILTINS = frozenset({"dir", "type"})
ALLOWLISTED_PROGRAMS = frozenset({"python", "pytest", "git", "node", "npm", "echo", "dir", "type", "ver", "vol"})


def _program_name(token: str) -> str:
    name = os.path.basename(token).lower()
    for suffix in (".exe", ".com", ".bat", ".cmd"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _is_within(path: str, root: str) -> bool:
    try:
        rp = os.path.realpath(path)
        rr = os.path.realpath(root)
        return os.path.commonpath([os.path.normcase(rp), os.path.normcase(rr)]) == os.path.normcase(rr)
    except (ValueError, OSError):
        return False


def _workspace_file(arg: str, root: str, suffixes: Tuple[str, ...]) -> bool:
    if arg.startswith("-") or not arg.lower().endswith(suffixes):
        return False
    full = arg if os.path.isabs(arg) else os.path.join(root, arg)
    return _is_within(full, root) and os.path.isfile(full)


def _resolve_outside_workspace(name: str, root: str) -> Tuple[Optional[str], Optional[str]]:
    resolved = shutil.which(name)
    if not resolved:
        return None, f"ALLOWLIST_PROGRAM_NOT_FOUND: '{name}' non trovato nel PATH"
    if _is_within(resolved, root):
        return None, f"ALLOWLIST_PROGRAM_IN_WORKSPACE: '{resolved}' è dentro il workspace (binario non fidato)"
    return resolved, None


_READONLY_BUILTINS = frozenset({"echo", "ver", "vol", "dir", "type"})


def _readonly_builtin_target(argv: List[str], root: str) -> Tuple[Optional[Union[List[str], str]], Optional[str]]:
    """Builtin di sola lettura: su Windows sempre via `cmd /d /c` con argomenti senza caratteri espandibili."""
    prog = _program_name(argv[0])
    if any(c in _CMD_UNSAFE_CHARS for a in argv[1:] for c in a):
        return None, "CMD_BUILTIN_UNSAFE_ARGS: caratteri espansi da cmd.exe negli argomenti"
    if prog in _READONLY_PATH_BUILTINS:
        for a in argv[1:]:
            if a.startswith("/") and os.name == "nt":
                continue
            full = a if os.path.isabs(a) else os.path.join(root, a)
            if not _is_within(full, root):
                return None, f"ALLOWLIST_PATH_OUTSIDE_WORKSPACE: '{a}'"
    if os.name == "nt":
        return "cmd /d /c " + " ".join([prog, *argv[1:]]), None
    if prog != "echo":
        return None, f"ALLOWLIST_REJECTED: builtin '{prog}' disponibile solo su Windows"
    exe, err = _resolve_outside_workspace("echo", root)
    return ([exe, *argv[1:]], None) if exe else (None, err)


def check_command_allowlist(
    command: Union[str, List[str], Tuple[str, ...]],
    cwd: Optional[str] = None,
) -> Tuple[Optional[Union[List[str], str]], Optional[str]]:
    """
    Allowlist stretta per comandi provenienti da agenti. Ritorna (target eseguibile, None)
    oppure (None, motivo del rifiuto). Il target è un argv con il programma risolto in
    percorso assoluto (o `cmd /d /c <builtin>` per i builtin di sola lettura).

    Ammessi:
    - python: `--version`; `-m pytest|unittest|py_compile|compileall ...`; `<script>.py` del workspace
      (con soli flag innocui -B -u -I -E -s -q). Mai `-c`, `-m` arbitrari, script fuori dal workspace.
    - pytest ...
    - git: solo sottocomandi di lettura (status, diff, log, show, rev-parse, ls-files, blame,
      describe, shortlog), nessuna opzione globale prima del sottocomando (`-c`, `-C`, `--git-dir`),
      nessuna opzione che scrive file o lancia programmi esterni.
    - node: `--version` oppure `<script>.js|.mjs|.cjs` del workspace (mai `-e`/`-p`).
    - npm: `--version`, `test`, `run test|build|lint|typecheck|check`.
    - builtin di sola lettura: echo, ver, vol; dir/type solo su percorsi interni al workspace.
    """
    root = os.path.realpath(cwd or os.getcwd())
    if isinstance(command, (list, tuple)):
        if not command or not all(isinstance(a, str) for a in command):
            return None, "ALLOWLIST_INVALID_ARGV"
        if any(ch in a for a in command for ch in "\n\r\x00"):
            return None, "ALLOWLIST_INVALID_ARGV: caratteri di controllo"
        argv = list(command)
    else:
        target, err = parse_command_to_safe_argv(command)
        if target is None:
            return None, err
        # builtin cmd.exe già validato: si torna all'argv per applicare le stesse regole
        argv = target.split()[3:] if isinstance(target, str) else list(target)
        if not argv:
            return None, "EMPTY_COMMAND"

    first = argv[0]
    if _program_name(first) in _READONLY_BUILTINS and os.path.basename(first) == first:
        return _readonly_builtin_target(argv, root)
    if os.path.basename(first) != first or "/" in first or "\\" in first:
        return None, f"ALLOWLIST_REJECTED: '{first}' deve essere un nome di programma nudo, senza percorso"
    prog = _program_name(first)
    args = argv[1:]

    if prog in _PY_NAMES:
        i = 0
        while i < len(args) and args[i] in _PY_SAFE_FLAGS:
            i += 1
        rest = args[i:]
        if len(rest) == 1 and rest[0] in _VERSION_FLAGS and rest[0] != "-v":
            return [sys.executable, rest[0]], None
        if len(rest) >= 2 and rest[0] == "-m" and rest[1] in _PY_ALLOWED_MODULES:
            return [sys.executable, *args[:i], *rest], None
        if rest and _workspace_file(rest[0], root, _PY_SCRIPT_SUFFIXES):
            return [sys.executable, *args[:i], *rest], None
        return None, ("ALLOWLIST_REJECTED: python ammesso solo come `--version`, `-m pytest|unittest|"
                      "py_compile|compileall` o `<script>.py` del workspace (mai -c o moduli arbitrari)")

    if prog == "pytest":
        exe, err = _resolve_outside_workspace("pytest", root)
        return ([exe, *args], None) if exe else (None, err)

    if prog == "git":
        if not args or args[0] not in _GIT_READONLY_SUBCOMMANDS:
            return None, ("ALLOWLIST_REJECTED: git ammesso solo con sottocomandi di lettura "
                          f"({', '.join(sorted(_GIT_READONLY_SUBCOMMANDS))}) e senza opzioni globali")
        for a in args[1:]:
            if a.lower().startswith(_GIT_FORBIDDEN_ARG_PREFIXES):
                return None, f"ALLOWLIST_REJECTED: opzione git non ammessa '{a}'"
        exe, err = _resolve_outside_workspace("git", root)
        return ([exe, *args], None) if exe else (None, err)

    if prog == "node":
        if args == ["--version"] or (args and _workspace_file(args[0], root, _NODE_SCRIPT_SUFFIXES)):
            exe, err = _resolve_outside_workspace("node", root)
            return ([exe, *args], None) if exe else (None, err)
        return None, "ALLOWLIST_REJECTED: node ammesso solo come `--version` o `<script>.js` del workspace"

    if prog == "npm":
        ok = (args in (["--version"], ["test"])
              or (len(args) == 2 and args[0] == "run" and args[1] in _NPM_ALLOWED_SCRIPTS))
        if not ok:
            return None, ("ALLOWLIST_REJECTED: npm ammesso solo come `--version`, `test` o "
                          f"`run {'|'.join(sorted(_NPM_ALLOWED_SCRIPTS))}`")
        # npm su Windows è uno script .cmd: lo si lancia tramite node + npm-cli.js, mai tramite cmd.exe
        exe, err = _resolve_outside_workspace("node", root)
        if not exe:
            return None, err
        npm_cli = os.path.join(os.path.dirname(exe), "node_modules", "npm", "bin", "npm-cli.js")
        if not os.path.isfile(npm_cli):
            return None, "ALLOWLIST_PROGRAM_NOT_FOUND: npm-cli.js accanto a node"
        return [exe, npm_cli, *args], None

    return None, (f"ALLOWLIST_REJECTED: programma '{prog}' non in allowlist "
                  f"(ammessi: {', '.join(sorted(ALLOWLISTED_PROGRAMS))})")


class PeiraEngine:
    """
    Il Banco di Prova Empirico e Sensore di Attrito Fisico (Il 6° Motore).
    Chiude l'anello di retroazione cibernetica tra la teoria e la realtà fisica.
    """

    def __init__(self, timeout_sec: float = 10.0, enforce_allowlist: bool = False):
        self.timeout_sec = timeout_sec
        # True nei server MCP: ogni comando passa da check_command_allowlist (allowlist stretta).
        self.enforce_allowlist = enforce_allowlist
        self.trial_history: List[EmpiricalImpact] = []
        self.convergence_count = 0
        self.fracture_count = 0

    # =========================================================================
    # 0. VALIDAZIONE SEMANTICA DELLA PROVA E DELLA RICONCILIAZIONE
    # =========================================================================
    @staticmethod
    def _is_status_key(key: str) -> bool:
        k_low = key.lower()
        return k_low in STATUS_FIELD_NAMES or k_low.endswith("_status") or k_low.endswith("_state")

    def validate_operation_evidence(
        self,
        stdout: str,
        expected_outcome: Optional[Dict[str, Any]] = None,
        custom_validator: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Tuple[bool, str]]] = None
    ) -> Dict[str, Any]:
        """
        Valida l'evidenza restituita da un comando o da una sonda di lettura
        rispetto ai dati attesi dell'operazione.

        Regole di validazione:
        1. Se né expected_outcome né custom_validator sono forniti, la validazione
           semantica non è osservabile (modalità legacy compatibile).
        2. Una specifica dichiarativa expected_outcome vuota (senza campi identificativi
           attesi con valori non vuoti) viene sempre rifiutata.
        3. Il payload JSON deve contenere almeno uno stato esplicito positivo di completamento
           (es. COMMITTED, CREATED, PRESENT) e nessuno stato assente, pendente, fallito o
           contraddittorio in alcun campo di stato dell'involucro, dell'entità o di operation_proof.
        4. Se la risposta usa un involucro (es. `reservation`, `resource`, `data`), tutti i
           campi identificativi attesi devono appartenere direttamente alla stessa entità
           verificata (mai completati attingendo all'involucro esterno), e qualsiasi campo
           omonimo nell'involucro o in `operation_proof` non deve contraddirli.
        """
        out_clean = (stdout or "").strip()
        if expected_outcome is None and custom_validator is None:
            return {
                "observable": False,
                "evidence_received": bool(out_clean),
                "evidence_validated": None,
                "reason": "NO_EXPECTED_OUTCOME_SPECIFIED",
                "entity": None,
                "parsed": None,
            }

        # Validazione della specifica dichiarativa prima ancora di ispezionare l'output
        required_fields: Dict[str, Any] = {}
        accepted_statuses = POSITIVE_COMPLETION_STATUSES
        entity_keys = ("reservation", "resource", "data")

        if custom_validator is None:
            if not isinstance(expected_outcome, dict):
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": "INVALID_EXPECTED_OUTCOME_TYPE",
                    "entity": None,
                    "parsed": None,
                }
            raw_req = expected_outcome.get("required_fields")
            if "required_fields" in expected_outcome:
                if not isinstance(raw_req, dict):
                    return {
                        "observable": True,
                        "evidence_received": False,
                        "evidence_validated": False,
                        "reason": "INVALID_REQUIRED_FIELDS_SPEC",
                        "entity": None,
                        "parsed": None,
                    }
                required_fields = dict(raw_req)
            else:
                required_fields = {
                    k: v
                    for k, v in expected_outcome.items()
                    if k not in ("accepted_statuses", "entity_keys")
                }

            if not required_fields or any(
                v is None or (isinstance(v, str) and not v.strip())
                for v in required_fields.values()
            ):
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": "EMPTY_OR_INVALID_EXPECTED_OUTCOME_SPEC",
                    "entity": None,
                    "parsed": None,
                }

            if "accepted_statuses" in expected_outcome:
                custom_acc = expected_outcome.get("accepted_statuses")
                if not isinstance(custom_acc, (list, tuple, set)) or not custom_acc:
                    return {
                        "observable": True,
                        "evidence_received": False,
                        "evidence_validated": False,
                        "reason": "EMPTY_OR_INVALID_ACCEPTED_STATUSES",
                        "entity": None,
                        "parsed": None,
                    }
                normalized_acc = tuple(str(s).upper().strip() for s in custom_acc if s)
                if not normalized_acc or any(s in NON_COMPLETION_STATUSES for s in normalized_acc):
                    return {
                        "observable": True,
                        "evidence_received": False,
                        "evidence_validated": False,
                        "reason": "FORBIDDEN_STATUS_IN_ACCEPTED_STATUSES",
                        "entity": None,
                        "parsed": None,
                    }
                accepted_statuses = normalized_acc

            if "entity_keys" in expected_outcome:
                custom_ek = expected_outcome.get("entity_keys")
                if isinstance(custom_ek, (list, tuple)) and custom_ek:
                    entity_keys = tuple(str(k) for k in custom_ek)

        if not out_clean:
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "EMPTY_STDOUT_EVIDENCE",
                "entity": None,
                "parsed": None,
            }

        try:
            parsed = json.loads(out_clean)
        except Exception:
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "NON_JSON_STDOUT_EVIDENCE",
                "entity": None,
                "parsed": None,
            }

        if not isinstance(parsed, dict) or not parsed:
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "EMPTY_OR_NON_DICT_JSON_EVIDENCE",
                "entity": None,
                "parsed": None,
            }

        if custom_validator is not None:
            ok, reason = custom_validator(parsed, expected_outcome or {})
            return {
                "observable": True,
                "evidence_received": bool(ok),
                "evidence_validated": bool(ok),
                "reason": reason,
                "entity": parsed,
                "parsed": parsed,
            }

        # 1. Individuazione rigorosa dell'entità verificata (senza mescolare involucro ed entità)
        present_wrapper_keys = [ek for ek in entity_keys if ek in parsed]
        if len(present_wrapper_keys) > 1:
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": f"AMBIGUOUS_MULTIPLE_ENTITY_WRAPPERS:{present_wrapper_keys}",
                "entity": None,
                "parsed": parsed,
            }
        elif len(present_wrapper_keys) == 1:
            wrapper_key = present_wrapper_keys[0]
            entity = parsed.get(wrapper_key)
            if not isinstance(entity, dict) or not entity:
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": f"EMPTY_OR_NULL_ENTITY_IN_ENVELOPE:{wrapper_key}",
                    "entity": None,
                    "parsed": parsed,
                }
        else:
            entity = parsed

        # 2. Controllo stati negativi, pendenti o contraddittori su involucro, entità e operation_proof
        op_proof = parsed.get("operation_proof") if "operation_proof" in parsed else parsed.get("proof")
        if op_proof is not None and not isinstance(op_proof, dict):
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "INVALID_OPERATION_PROOF_STRUCTURE",
                "entity": entity,
                "parsed": parsed,
            }

        if (
            parsed.get("committed_after_revocation") is True
            or entity.get("committed_after_revocation") is True
            or parsed.get("exists") is False
            or parsed.get("found") is False
            or parsed.get("committed") is False
            or entity.get("committed") is False
        ):
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "NEGATIVE_OR_REVOKED_COMPLETION_FLAG",
                "entity": entity,
                "parsed": parsed,
            }

        if (
            parsed.get("late_completion_excluded") is True
            or (isinstance(op_proof, dict) and op_proof.get("late_completion_excluded") is True)
        ):
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "CONTRADICTORY_EXCLUSION_PROOF_ON_COMPLETION",
                "entity": entity,
                "parsed": parsed,
            }

        observed_positive_statuses: List[Tuple[str, str]] = []
        scopes_to_check: List[Tuple[str, Dict[str, Any]]] = [("envelope", parsed)]
        if entity is not parsed:
            scopes_to_check.append(("entity", entity))
        if isinstance(op_proof, dict):
            scopes_to_check.append(("operation_proof", op_proof))

        for scope_name, scope_dict in scopes_to_check:
            for k, v in scope_dict.items():
                if self._is_status_key(k):
                    if k.lower() == "http_status":
                        if v not in (200, 201):
                            return {
                                "observable": True,
                                "evidence_received": False,
                                "evidence_validated": False,
                                "reason": f"NON_SUCCESS_HTTP_STATUS:{v!r}",
                                "entity": entity,
                                "parsed": parsed,
                            }
                        continue
                    if not isinstance(v, str) or not v.strip():
                        return {
                            "observable": True,
                            "evidence_received": False,
                            "evidence_validated": False,
                            "reason": f"INVALID_STATUS_VALUE:{scope_name}.{k}={v!r}",
                            "entity": entity,
                            "parsed": parsed,
                        }
                    v_norm = v.strip().upper()
                    if v_norm in NON_COMPLETION_STATUSES or v_norm not in accepted_statuses:
                        return {
                            "observable": True,
                            "evidence_received": False,
                            "evidence_validated": False,
                            "reason": f"NON_COMPLETION_OR_CONTRADICTORY_STATUS:{scope_name}.{k}={v!r}",
                            "entity": entity,
                            "parsed": parsed,
                        }
                    observed_positive_statuses.append((f"{scope_name}.{k}", v_norm))

        if not observed_positive_statuses:
            return {
                "observable": True,
                "evidence_received": False,
                "evidence_validated": False,
                "reason": "MISSING_EXPLICIT_POSITIVE_COMPLETION_STATUS",
                "entity": entity,
                "parsed": parsed,
            }

        # 3. Tutti i campi identificativi devono appartenere direttamente a `entity`
        for field_name, expected_val in required_fields.items():
            if field_name not in entity:
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": f"MISSING_ENTITY_FIELD:{field_name}",
                    "entity": entity,
                    "parsed": parsed,
                }
            actual_val = entity[field_name]
            if actual_val != expected_val:
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": f"FIELD_MISMATCH:{field_name}(expected={expected_val!r},actual={actual_val!r})",
                    "entity": entity,
                    "parsed": parsed,
                }
            # Se lo stesso campo appare anche nell'involucro o in operation_proof, non deve contraddire l'entità
            if entity is not parsed and field_name in parsed and parsed[field_name] != expected_val:
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": f"ENVELOPE_ENTITY_CONTRADICTION:{field_name}",
                    "entity": entity,
                    "parsed": parsed,
                }
            if isinstance(op_proof, dict) and field_name in op_proof and op_proof[field_name] != expected_val:
                return {
                    "observable": True,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "reason": f"PROOF_ENTITY_CONTRADICTION:{field_name}",
                    "entity": entity,
                    "parsed": parsed,
                }

        return {
            "observable": True,
            "evidence_received": True,
            "evidence_validated": True,
            "reason": "VERIFIED_ALL_EXPECTED_FIELDS",
            "entity": entity,
            "parsed": parsed,
        }

    def evaluate_reconciliation_probe(
        self,
        impact: EmpiricalImpact,
        expected_outcome: Optional[Dict[str, Any]] = None,
        expected_op_id: Optional[str] = None,
        custom_validator: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Tuple[bool, str]]] = None
    ) -> Dict[str, Any]:
        """
        Valuta l'esito di una sonda di lettura/riconciliazione eseguita dopo una
        scrittura con esito sconosciuto (OUTCOME_UNKNOWN).
        - Se la risorsa è presente e valida rispetto ai dati attesi -> RECONCILED_PRESENT.
        - Se la lettura restituisce ABSENT senza entità contraddittorie: non autorizza il retry
          a meno che non contenga una prova attendibile riferita alla specifica op_id che
          escluda il completamento tardivo.
        - Se la lettura restituisce 200/PRESENT ma i dati non corrispondono o sono contraddittori -> RECONCILED_MISMATCH.
        - Se la sonda fallisce o è indisponibile -> RECONCILIATION_UNAVAILABLE.
        """
        val_res = self.validate_operation_evidence(
            stdout=impact.stdout,
            expected_outcome=expected_outcome,
            custom_validator=custom_validator,
        )
        if val_res["observable"] and val_res["evidence_validated"] is True and impact.exit_code == 0:
            return {
                "reconciliation_status": "RECONCILED_PRESENT",
                "operation_outcome_state": OUTCOME_VERIFIED_COMPLETION,
                "evidence_received": True,
                "evidence_validated": True,
                "safe_to_retry_by_op_proof": False,
                "proof_token": None,
                "reason": val_res["reason"],
                "entity": val_res.get("entity"),
            }

        parsed = val_res.get("parsed")
        if isinstance(parsed, dict):
            raw_status = parsed.get("lookup_status") if "lookup_status" in parsed else parsed.get("status")
            norm_status = str(raw_status).strip().upper() if isinstance(raw_status, str) else None

            if norm_status in ("ABSENT", "NOT_FOUND") or impact.exit_code == 2:
                # Se il payload dichiara ABSENT ma allega una entità non-nulla, è contraddittorio
                has_non_null_entity = any(
                    parsed.get(ek) is not None for ek in ("reservation", "resource", "data") if ek in parsed
                )
                if has_non_null_entity or (norm_status not in ("ABSENT", "NOT_FOUND", None)):
                    return {
                        "reconciliation_status": "RECONCILED_MISMATCH",
                        "operation_outcome_state": OUTCOME_UNKNOWN,
                        "evidence_received": False,
                        "evidence_validated": False,
                        "safe_to_retry_by_op_proof": False,
                        "proof_token": None,
                        "reason": "CONTRADICTORY_ABSENT_PAYLOAD_WITH_ENTITY",
                        "entity": None,
                    }

                op_proof = parsed.get("operation_proof") or parsed.get("proof")
                proof_state = (
                    (op_proof.get("terminal_state") or op_proof.get("state") or "")
                    if isinstance(op_proof, dict)
                    else ""
                )
                proof_state_norm = str(proof_state).strip().upper()
                has_valid_exclusion_proof = (
                    isinstance(op_proof, dict)
                    and op_proof.get("late_completion_excluded") is True
                    and isinstance(op_proof.get("proof_token"), str)
                    and len(op_proof.get("proof_token", "").strip()) > 0
                    and bool(expected_op_id)
                    and op_proof.get("op_id") == expected_op_id
                    and proof_state_norm not in POSITIVE_COMPLETION_STATUSES
                )
                if has_valid_exclusion_proof:
                    return {
                        "reconciliation_status": "RECONCILED_ABSENT_PROVEN_NOT_STARTED",
                        "operation_outcome_state": OUTCOME_NOT_STARTED,
                        "evidence_received": False,
                        "evidence_validated": False,
                        "safe_to_retry_by_op_proof": True,
                        "proof_token": op_proof["proof_token"].strip(),
                        "reason": f"PROVEN_NOT_STARTED:{proof_state_norm or 'NEVER_STARTED'}",
                        "entity": None,
                    }
                return {
                    "reconciliation_status": "RECONCILED_ABSENT_UNPROVEN",
                    "operation_outcome_state": OUTCOME_UNKNOWN,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "safe_to_retry_by_op_proof": False,
                    "proof_token": None,
                    "reason": "ABSENT_WITHOUT_LATE_COMPLETION_EXCLUSION_PROOF",
                    "entity": None,
                }

            if impact.exit_code == 0 or norm_status in POSITIVE_COMPLETION_STATUSES:
                return {
                    "reconciliation_status": "RECONCILED_MISMATCH",
                    "operation_outcome_state": OUTCOME_UNKNOWN,
                    "evidence_received": False,
                    "evidence_validated": False,
                    "safe_to_retry_by_op_proof": False,
                    "proof_token": None,
                    "reason": val_res["reason"],
                    "entity": val_res.get("entity"),
                }

        return {
            "reconciliation_status": "RECONCILIATION_UNAVAILABLE",
            "operation_outcome_state": OUTCOME_UNKNOWN,
            "evidence_received": False,
            "evidence_validated": False,
            "safe_to_retry_by_op_proof": False,
            "proof_token": None,
            "reason": f"PROBE_UNAVAILABLE_EXIT_{impact.exit_code}",
            "entity": None,
        }

    # =========================================================================
    # 1. MISURA DELL'ATTRITO EMPIRICO E CONTROLLO BINARIO
    #    Delta_emp = || y_physical - y_simulated ||
    # =========================================================================
    def evaluate_physical_result(
        self,
        command: str,
        exit_code: int,
        stdout: str = "",
        stderr: str = "",
        wall_time_ms: float = 0.0,
        expected_exit_code: int = 0,
        is_mutating: bool = False,
        expected_outcome: Optional[Dict[str, Any]] = None,
        custom_validator: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Tuple[bool, str]]] = None
    ) -> EmpiricalImpact:
        """
        Valuta i risultati grezzi dell'esecuzione fisica e calcola la discrepanza empirica Delta.
        Quando expected_outcome o custom_validator sono forniti, un exit_code == 0 non basta:
        il risultato è convergente solo se la prova supera la validazione semantica.
        """
        out_clean = stdout.strip()
        err_clean = stderr.strip()

        # Calcolo di Delta Empirico
        code_mismatch = abs(exit_code - expected_exit_code)
        has_err_output = 1.0 if err_clean and exit_code != 0 else 0.0
        
        # Delta = 0 solo se exit_code combacia e non ci sono panic/fatal errors
        delta = float(code_mismatch * 2.0 + has_err_output)
        
        is_converged = (delta == 0.0 and exit_code == expected_exit_code)
        is_fractured = not is_converged

        val_res = self.validate_operation_evidence(
            stdout=out_clean,
            expected_outcome=expected_outcome,
            custom_validator=custom_validator,
        )
        evidence_received = val_res["evidence_received"]
        evidence_validated = val_res["evidence_validated"]
        validation_reason = val_res["reason"]
        parsed_payload = val_res["parsed"]

        if is_converged and val_res["observable"]:
            if evidence_validated is True:
                operation_outcome_state = OUTCOME_VERIFIED_COMPLETION
            else:
                # Exit code zero ma prova incompatibile con i dati attesi dell'operazione
                is_converged = False
                is_fractured = True
                delta = 2.0
                operation_outcome_state = OUTCOME_UNKNOWN
        elif is_converged:
            operation_outcome_state = OUTCOME_UNVALIDATED_COMPLETION
        else:
            if val_res["observable"]:
                evidence_received = False
                evidence_validated = False
            operation_outcome_state = OUTCOME_UNKNOWN if is_mutating else "FRACTURED"

        fault_file = None
        fault_line = None
        err_type = None
        raw_tb = None
        antigen_sig = None

        if is_fractured:
            self.fracture_count += 1
            fault_file, fault_line, err_type, raw_tb = self._dissect_failure(command, out_clean, err_clean)
            if val_res["observable"] and exit_code == expected_exit_code and evidence_validated is False:
                err_type = "SemanticValidationMismatch"
            # Sintesi firma antigene univoca per CORIS
            raw_target = f"{command}:{err_type}:{fault_file}:{fault_line}"
            antigen_sig = "AB_" + hashlib.sha256(raw_target.encode()).hexdigest()[:12]
        else:
            self.convergence_count += 1

        impact = EmpiricalImpact(
            command=command,
            exit_code=exit_code,
            wall_time_ms=wall_time_ms,
            stdout=out_clean,
            stderr=err_clean,
            delta_empirico=delta,
            is_converged=is_converged,
            is_fractured=is_fractured,
            fault_file=fault_file,
            fault_line=fault_line,
            error_type=err_type,
            antigen_signature=antigen_sig,
            raw_traceback=raw_tb,
            operation_outcome_state=operation_outcome_state,
            evidence_received=evidence_received,
            evidence_validated=evidence_validated,
            validation_reason=validation_reason,
            parsed_payload=parsed_payload,
        )
        self.trial_history.append(impact)
        return impact

    # =========================================================================
    # 2. ESECUZIONE DIRETTA NEL BANCO DI PROVA (Physical Trial Runner)
    # =========================================================================
    def execute_physical_trial(
        self,
        command: Union[str, List[str], Tuple[str, ...]],
        cwd: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        is_mutating: bool = False,
        expected_outcome: Optional[Dict[str, Any]] = None,
        custom_validator: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Tuple[bool, str]]] = None,
        allow_shell: Optional[bool] = None,
        enforce_allowlist: Optional[bool] = None,
    ) -> EmpiricalImpact:
        """
        Lancia direttamente il comando nell'ambiente fisico reale, cattura il responso
        hardware/OS e calcola Delta_empirico.

        Sicurezza:
        - Se `command` è una lista/tupla di argomenti (`argv`), esegue SEMPRE con `shell=False`,
          eliminando rischi di shell injection e interpolazione di stringhe non fidate.
        - Se `command` è una stringa (default, `allow_shell=None`), viene convertita in argv con
          `parse_command_to_safe_argv` ed eseguita con `shell=False`: concatenazioni (`&&`, `;`, `|`),
          redirezioni, sostituzioni e lanciatori di shell (cmd, powershell, bash...) sono rifiutati.
        - `allow_shell=False`: le stringhe sono rifiutate del tutto (solo argv).
        - `allow_shell=True`: esecuzione legacy con `shell=True`, SOLO per chiamanti interni fidati
          che passano comandi costanti; mai per input proveniente da un agente.
        """
        t_start = time.perf_counter()
        use_shell = False
        exec_target: Union[str, List[str]]

        governed = self.enforce_allowlist if enforce_allowlist is None else bool(enforce_allowlist)
        if governed:
            command_display = (subprocess.list2cmdline(list(command))
                               if isinstance(command, (list, tuple)) and all(isinstance(a, str) for a in command)
                               else str(command))
            target, allow_err = (
                (None, "ALLOWLIST_REJECTED: allow_shell=True non è ammesso in modalità governata")
                if allow_shell is True else check_command_allowlist(command, cwd)
            )
            if target is None:
                return self.evaluate_physical_result(
                    command=command_display,
                    exit_code=255,
                    stdout="",
                    stderr=allow_err or "ALLOWLIST_REJECTED",
                    wall_time_ms=0.0,
                    is_mutating=is_mutating,
                    expected_outcome=expected_outcome,
                    custom_validator=custom_validator,
                )
            prevalidated: Optional[Union[str, List[str]]] = target
        else:
            prevalidated = None

        if prevalidated is not None:
            # Target già validato dall'allowlist (argv con programma risolto o builtin `cmd /d /c` di sola lettura)
            exec_target = prevalidated
            use_shell = False
        elif isinstance(command, (list, tuple)):
            if not command or not all(isinstance(arg, str) for arg in command):
                return self.evaluate_physical_result(
                    command=str(command),
                    exit_code=255,
                    stdout="",
                    stderr="INVALID_ARGV: command list must be a non-empty sequence of strings",
                    wall_time_ms=0.0,
                    is_mutating=is_mutating,
                    expected_outcome=expected_outcome,
                    custom_validator=custom_validator,
                )
            exec_target = list(command)
            command_display = subprocess.list2cmdline(exec_target)
            use_shell = False
            if allow_shell is not True:
                launcher_check, launcher_err = parse_command_to_safe_argv(
                    subprocess.list2cmdline(exec_target[:1]) or "x"
                )
                if launcher_err and launcher_err.startswith(("SHELL_LAUNCHER", "BATCH_SCRIPT")):
                    return self.evaluate_physical_result(
                        command=command_display,
                        exit_code=255,
                        stdout="",
                        stderr=launcher_err,
                        wall_time_ms=0.0,
                        is_mutating=is_mutating,
                        expected_outcome=expected_outcome,
                        custom_validator=custom_validator,
                    )
        elif allow_shell is not True:
            command_display = str(command)
            safe_target, parse_err = (
                (None, "SHELL_DISABLED_REQUIRE_ARGV: pass a structured argv list instead of a shell string")
                if allow_shell is False
                else parse_command_to_safe_argv(command_display)
            )
            if safe_target is None:
                return self.evaluate_physical_result(
                    command=command_display,
                    exit_code=255,
                    stdout="",
                    stderr=parse_err or "UNSAFE_COMMAND_REJECTED",
                    wall_time_ms=0.0,
                    is_mutating=is_mutating,
                    expected_outcome=expected_outcome,
                    custom_validator=custom_validator,
                )
            exec_target = safe_target
            use_shell = False
        else:
            command_display = str(command)
            if allow_shell is False:
                return self.evaluate_physical_result(
                    command=command_display,
                    exit_code=255,
                    stdout="",
                    stderr="SHELL_DISABLED_REQUIRE_ARGV: pass a structured argv list instead of a shell string",
                    wall_time_ms=0.0,
                    is_mutating=is_mutating,
                    expected_outcome=expected_outcome,
                    custom_validator=custom_validator,
                )
            exec_target = command_display
            use_shell = True

        try:
            res = subprocess.run(
                exec_target,
                shell=use_shell,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout_sec
            )
            wall_ms = (time.perf_counter() - t_start) * 1000.0
            return self.evaluate_physical_result(
                command=command_display,
                exit_code=res.returncode,
                stdout=res.stdout,
                stderr=res.stderr,
                wall_time_ms=wall_ms,
                is_mutating=is_mutating,
                expected_outcome=expected_outcome,
                custom_validator=custom_validator,
            )
        except subprocess.TimeoutExpired as te:
            wall_ms = (time.perf_counter() - t_start) * 1000.0
            return self.evaluate_physical_result(
                command=command_display,
                exit_code=124,  # Standard timeout exit code
                stdout=te.stdout.decode() if isinstance(te.stdout, bytes) else (te.stdout or ""),
                stderr=f"TIMEOUT EXPIRED: Execution exceeded limit of {self.timeout_sec}s",
                wall_time_ms=wall_ms,
                is_mutating=is_mutating,
                expected_outcome=expected_outcome,
                custom_validator=custom_validator,
            )
        except Exception as ex:
            wall_ms = (time.perf_counter() - t_start) * 1000.0
            return self.evaluate_physical_result(
                command=command_display,
                exit_code=255,
                stdout="",
                stderr=f"FATAL LAUNCH EXCEPTION: {type(ex).__name__}: {str(ex)}",
                wall_time_ms=wall_ms,
                is_mutating=is_mutating,
                expected_outcome=expected_outcome,
                custom_validator=custom_validator,
            )

    # =========================================================================
    # 3. GENERAZIONE DEL FEEDBACK DI FRATTURA (Closed-Loop Reality Reset)
    # =========================================================================
    def build_fracture_injection(self, impact: EmpiricalImpact) -> FractureInjectionPayload:
        """
        Trasforma l'impatto di frattura Delta > 0 nel payload cibernetico
        da iniettare simultaneamente in OCULUS, CORIS, ANIMA e MNEME.
        """
        assert impact.is_fractured, "Impossibile creare injection da uno stato convergente"

        epicenter = f"{impact.fault_file or 'unknown'}:{impact.fault_line or 0}"
        fovea_query = f"{impact.error_type or 'Error'} in {os.path.basename(impact.fault_file or '')} line {impact.fault_line or 0}"
        
        # Stato rigettato per MNEME con divergenza forzata
        invalidated_st = [1.0, 0.95, 0.90, 0.85, 1.0]

        summary = (
            f"FRACTURE_EVENT: Exit code {impact.exit_code} | Error: {impact.error_type} "
            f"at {epicenter} | Delta={impact.delta_empirico:.2f}"
        )

        return FractureInjectionPayload(
            fault_epicenter=epicenter,
            target_fovea_query=fovea_query,
            coris_epitope_signature=impact.antigen_signature or "AB_UNKNOWN",
            mneme_invalidated_state=invalidated_st,
            anima_penalized_pattern=impact.command[:60],
            diagnostic_summary=summary
        )

    # =========================================================================
    # PARSING ANATOMICO DEL TRACEBACK / SILICON RESPONSE
    # =========================================================================
    def _dissect_failure(
        self,
        command: str,
        stdout: str,
        stderr: str
    ) -> Tuple[Optional[str], Optional[int], Optional[str], Optional[str]]:
        """Estrae con precisione chirurgica il file, riga, tipo errore e traceback."""
        combined = f"{stderr}\n{stdout}"
        
        # 1. Ricerca pattern Traceback Python: File "...", line X, in ...
        py_matches = re.findall(r'File "([^"]+)", line (\d+)(?:, in (\w+))?', combined)
        if py_matches:
            last_match = py_matches[-1]
            fault_file = last_match[0]
            fault_line = int(last_match[1])
            
            # Cerca il tipo di eccezione
            exc_match = re.search(r'([A-Za-z0-9_]+Error|Exception|Panic|Signal|Fatal):? (.+)', combined)
            err_type = exc_match.group(1) if exc_match else "ExecutionFailure"
            raw_tb = combined[-400:].strip()
            return fault_file, fault_line, err_type, raw_tb

        # 2. Ricerca pattern C/C++/Rust/GCC: file.cpp:123:45: error: ...
        gcc_match = re.search(r'([A-Za-z0-9_./\\-]+\.[a-zA-Z0-9]+):(\d+):(?:\d+:)?\s*(error|fatal error):?\s*(.+)', combined, re.IGNORECASE)
        if gcc_match:
            fault_file = gcc_match.group(1)
            fault_line = int(gcc_match.group(2))
            err_type = "CompilationError"
            return fault_file, fault_line, err_type, combined[-300:].strip()

        # 3. SegFault / Abort / Out of Memory
        if "Segmentation fault" in combined or "SIGSEGV" in combined:
            return None, None, "SegmentationFault", "SIGSEGV (Memory access violation)"
        if "AssertionError" in combined:
            return None, None, "AssertionError", combined[-250:].strip()

        # Fallback generico
        err_type = "CommandNonZeroExit"
        raw_tb = stderr[-200:].strip() if stderr else stdout[-200:].strip()
        return None, None, err_type, raw_tb


# =============================================================================
# CLASSIFICAZIONE DELLA FRATTURA: transitoria, deterministica o esito sconosciuto
# =============================================================================
TRANSIENT_ERROR_TYPES = {
    "TimeoutError", "ConnectionError", "ConnectionResetError", "ConnectionRefusedError",
    "ConnectionAbortedError", "BrokenPipeError", "InterruptedError", "BlockingIOError",
}
TRANSIENT_MARKERS = (
    "temporary failure in name resolution", "timed out", "etimedout", "econnreset",
    "econnrefused", "503 service unavailable", "502 bad gateway", "504 gateway timeout",
    "429 too many requests", "resource temporarily unavailable", "text file busy",
    "the process cannot access the file because it is being used by another process",
)
TIMEOUT_EXIT_CODE = 124


def classify_fracture(impact: EmpiricalImpact, is_mutating: bool = False) -> str:
    """
    Ritorna:
    - "CONVERGED" se impact.is_converged è True;
    - "OUTCOME_UNKNOWN" se is_mutating=True e il comando non è convergente (un timeout
      o errore dopo l'invio di una scrittura non dimostra mai il mancato effetto);
    - "TRANSIENT" o "DETERMINISTIC" quando is_mutating=False.
    """
    if impact.is_converged:
        return "CONVERGED"
    if is_mutating:
        return OUTCOME_UNKNOWN
    if impact.exit_code == TIMEOUT_EXIT_CODE:
        return "TRANSIENT"
    if impact.error_type in TRANSIENT_ERROR_TYPES:
        return "TRANSIENT"
    raw = f"{impact.stderr}\n{impact.stdout}"
    # Riga d'eccezione anche senza traceback completo, es. "ConnectionResetError: peer reset"
    if re.search(r"\b(" + "|".join(sorted(TRANSIENT_ERROR_TYPES)) + r")\s*:", raw):
        return "TRANSIENT"
    text = raw.lower()
    if any(marker in text for marker in TRANSIENT_MARKERS):
        return "TRANSIENT"
    return "DETERMINISTIC"
