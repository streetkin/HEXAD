<div align="center">

<img src="logo.png" width="150" height="150" alt="Demon Engine Logo" style="border-radius: 20px; box-shadow: 0 10px 30px rgba(220, 38, 38, 0.35); margin-bottom: 14px;" />

# DEMON ENGINE
### Deterministic Action Gate + heuristic hypothesis scoring for AI agents

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-red.svg?style=flat-square)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-black.svg?style=flat-square)](LICENSE)

[Action Gate](demon_action_gate.py) • [Scoring engine](demon_engine.py) • [Principles & Limits](LIMITS_AND_RULES.md)

</div>

---

DEMON contains two very different things. Keep them apart when you evaluate it:

| Part | File | Nature | Used by HEXAD core |
| :--- | :--- | :--- | :---: |
| **Action Gate** | `demon_action_gate.py` | Deterministic, rule-based pre-execution check of shell commands. Security component, covered by tests. | Yes |
| **Hypothesis scorer** | `demon_engine.py` | Deterministic heuristic that ranks candidate answers from labels the caller provides. Not a security control. | Indirectly |
| **Safe actuator** | `demon_safe_actuator.py` | The only code path that executes anything for the pipeline: Action Gate first (fail-closed), then an allowlisted action as an argv list with `shell=False`. | No |
| Web consensus, reflex memory, dispatcher, gateway | `demon_web_consensus.py`, `demon_action_memory.py`, `demon_action_dispatcher.py`, `demon_gateway.py` | Prototypes built on the scorer (optional deps: `ddgs`, `psutil`, `edge-tts`). Execution goes through the safe actuator. | No |

---

## 1. Action Gate (`demon_action_gate.py`)

`evaluate_command(command, workspace_dir=...)` returns `ALLOW` or `BLOCK` with the matched rules, **before** anything is executed.

What it actually checks:
- **Explicit signatures** mapped to MITRE ATT&CK techniques (e.g. `T1485` data destruction, `T1490` recovery inhibition, `T1529` shutdown, `T1561` disk wipe, `T1059` encoded/inline interpreter payloads, `T1112`, `T1222`, `T1499`), including `find -delete`, `-EncodedCommand`, inline `python -c` destruction and download-then-execute chains.
- **Normalization** before matching: SQL comments stripped (`drop/**/table`), whitespace collapsed, case folded.
- **Workspace perimeter**: deletions whose target resolves outside the workspace are blocked; deletions on unresolved targets (`$VAR`, `%VAR%`, `~`) are blocked because they cannot be proven safe.
- **Overrides** are accepted only from the server-side environment (`HEXAD_AUTHORIZED_OVERRIDE_RULES`) and never for catastrophic rules.

What it is **not**: it is a blacklist plus perimeter check. It blocks the patterns it knows (all tested in `test_demon_action_gate.py` and `Hexad-Engine/test_mcp_peira_security.py`); a dangerous command written in a form it does not recognize can pass. Combine it with OS-level isolation for untrusted agents.

---

## 2. Hypothesis scorer (`demon_engine.py`)

The vocabulary in the code ("superposition", "phase", "eigenstate collapse") is a **metaphor**. There is no quantum or biological computation; the inspiration from photosynthetic energy transfer is only a naming theme.

What the algorithm does, exactly:
1. Each `DemonHypothesis` carries a caller-supplied `amplitude`, a set of `invariants`, a set of `antipatterns` and an optional `metadata["verdict"]`.
2. For every pair it derives an angle `d_phi`: different verdicts -> `0.96*pi`; same verdict -> `(1 - Jaccard(invariants)) * pi/3`; no shared verdict and antipatterns present -> pushed toward `pi`; otherwise `(1 - Jaccard) * pi/2`.
3. `cos(d_phi)` above `+0.1` counts as support, below `-0.1` as conflict.
4. Effective score: `A_i * (1 + support) / ((1 + n_antipatterns * penalty) * (1 + damping * conflict))`, squared.
5. The hypothesis with the highest score wins; `coherence_percentage` is its share of the total score.

Consequences you should know:
- The result depends entirely on the labels you provide. If the caller does not mark a hallucination as an antipattern, DEMON cannot detect it. **It does not detect or remove hallucinations by itself.**
- `coherence_percentage` is a relative share among the given candidates, not a probability of correctness.
- It is fast (pure Python, O(N^2) pairs; typically well under a millisecond for a handful of candidates on a desktop CPU), deterministic and dependency-free.

```python
from demon_engine import DemonEngine, DemonHypothesis

engine = DemonEngine(phase_damping=1.2, antipattern_penalty=0.85)
result = engine.collapse("Async concurrency decision", [
    DemonHypothesis(id="H1", name="Blocking sleep", content="time.sleep(1)",
                    invariants={"cache_read"}, antipatterns={"blocking_sleep", "race_condition"}),
    DemonHypothesis(id="H2", name="Async lock", content="async with asyncio.Lock(): ...",
                    invariants={"cache_read", "async_lock"}, antipatterns=set()),
])
print(result.eigenstate.name, f"{result.coherence_percentage:.1f}%")
```

---

## 3. Standalone MCP server (`demon_mcp.py`)

Tools: `demon_pipeline` (intent routing through `demon_gateway.py`) and `demon_raw_collapse` (the scorer above on caller-supplied candidates).

How `demon_pipeline` executes, fail-closed:
1. The request text is checked by the Action Gate (plus a list of destructive keywords). Any match -> `BLOCKED`, nothing is generated or executed.
2. Candidates are either **non-executable labels** or actions from the allowlist of `demon_safe_actuator.py` (`clean-tmp`, `stat`). No destructive command exists among the candidates and no shell string is ever built.
3. The scorer picks a candidate. A label is never executed; an allowlisted action is checked by the Action Gate again and run as `[python, -I, demon_safe_actuator.py, <action>]` with `shell=False` and a timeout.
4. The actions only touch `Demon-Engine/scratch_test_dir`: `clean-tmp` removes regular `*.tmp` files directly inside it (no recursion, no symlinks), `stat` only counts files.
5. If the Action Gate cannot be imported, everything is blocked.

Covered by `test_demon_pipeline_security.py` (static check for any `shell=True`/`os.system`, real MCP server calls with destructive requests, argv/`shell=False` spy, fail-closed without gate, scope of `clean-tmp`).

```bash
claude mcp add demon-engine python <HEXAD_ROOT>/Demon-Engine/demon_mcp.py
```

For governed use prefer the unified HEXAD server (`Hexad-Engine/hexad_mcp.py`), which exposes the Action Gate (`demon_action_gate`) and routes execution through PEIRA with `shell=False`.

---

## Known limits

- `demon_pipeline` can only perform the two allowlisted scratch-folder actions above; it is a demonstration of gated actuation, not a general command runner.
- The `--serve` HTTP mode of `demon_gateway.py` uses the same `route_command` path and therefore the same restrictions.
- Web consensus modules need network access and optional dependencies; their output is only as good as the retrieved pages.
- The "orthogonal invariance" document (`LEGGE_INVARIANZA_ORTOGONALE_HEXAD.md`) is a design principle, not a proven or implemented mathematical guarantee.

## Tests

```bash
python -m pytest Demon-Engine -q
```

## License
MIT License.
