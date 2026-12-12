<p align="center">
  <img src="logo.png" width="320" alt="MNEME Engine Logo" />
</p>

<h1 align="center">MNEME ENGINE</h1>

<p align="center">
  <b>Heuristic stability checks, attractor registry and persistent anomaly memory (NemesisThymus)</b>
</p>

---

MNEME groups two components of very different maturity:

| Component | File | Nature |
| :--- | :--- | :--- |
| **NemesisThymus** (persistent anomaly memory) | `nemesis_thymus.py` | Deterministic regex scanner with atomic, fail-closed persistence in `.hexad/thymus_antibodies.json`. Used by the HEXAD core and covered by tests. |
| **MnemeEngine** (stability heuristics) | `mneme_engine.py` | Numerical heuristics with NumPy on vectors and matrices **supplied by the caller**. Experimental; not a formal verification tool. |

---

## NemesisThymus (`nemesis_thymus.py`)

- Stores "antibodies": regex patterns of forbidden code or regressions, with hit counters.
- `negative_selection_scan(text)` reports which antibodies match.
- Writes are atomic (temp file + fsync + `os.replace`). A corrupted store is copied to `.corrupt-<timestamp>`, the engine enters `INTEGRITY_FAILURE` and every scan returns *not safe* (`THYMUS_INTEGRITY_FAILURE`) until the store is repaired. No silent reset.
- Limit: a module-level singleton is created on import and reads/creates `.hexad/` in the **current working directory**.

---

## MnemeEngine (`mneme_engine.py`)

The names come from control theory and differential geometry; the implementation is much simpler. What each method really computes:

### `certify_trajectory_stability(current_state, target_equilibrium, velocity_vector, jacobian_matrix)`
- `V = 1/2 (x - x*)^T P (x - x*)` with a fixed positive-definite `P`.
- `dV/dt = (x - x*)^T P f`, where `f` is the `velocity_vector` you pass (default `f = -0.4 (x - x*)`).
- Requires `dV/dt < 0` and `dV/dt <= -alpha * ||x - x*||^2`.
- Eigenvalues of the Jacobian: either the matrix you pass, or a **diagonal** estimate `J_ii = f_i / x_i` (not a real finite-difference Jacobian).
- A random perturbation of norm `epsilon` is applied to the **linear** model `f + J * noise`; the result is not reproducible across runs unless NumPy's random seed is fixed.

This is a **pointwise check on numbers you provide**. It does not prove asymptotic stability of an agent, a program or a plan: there is no system model, and the default dynamics are contractive by construction.

### `apply_ricci_curvature_flow(base_metric, iterations, dt_step)`
- Takes a symmetric 2x2/3x3 matrix and repeatedly subtracts `2 * dt * R`, where `R = D g^+ D + 0.1 D` and `D = g - (trace(g)/n) I`, then clips eigenvalues to `[0.05, 50]`.
- This is a **heuristic isotropic smoothing** of a small matrix. It is **not** Hamilton's Ricci flow: no Christoffel symbols, no Riemann tensor and no manifold are computed. The name is kept only for API compatibility.

### Attractor registry
`register_stable_attractor` / `check_basin_membership`: an in-memory dictionary of points with a radius and a Euclidean distance check.

---

## MCP server (`mneme_mcp.py`)

| Tool | What it does |
| :--- | :--- |
| `mneme_certify_stability` | Runs the pointwise check above on the vectors you pass. |
| `mneme_apply_ricci_flow` | Runs the heuristic matrix smoothing above. |
| `mneme_register_attractor` | Adds a point and radius to the in-memory registry. |
| `mneme_check_attractor_basin` | Euclidean distance check against registered points. |
| `mneme_audit_pentad_alignment` | Demonstration pipeline across the engines on a text description; illustrative only. |

```json
{ "mcpServers": { "mneme-engine": { "command": "python", "args": ["<HEXAD_ROOT>/Mneme-Engine/mneme_mcp.py"] } } }
```

---

## Design documents

`POTENZIAMENTO_MNEME_NEMESIS.md` and `POTENZIAMENTO_MNEME_LAMARCK.md` describe simulation experiments and design ideas. Their figures come from those simulations and are not properties of the code in this folder.

## Tests

```bash
python -m pytest Mneme-Engine -q
```

## License
MIT License.
