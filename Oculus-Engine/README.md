# OCULUS ENGINE // AST indexing and focused code excerpts for AI agents

<p align="center">
  <img src="logos/oculus_core.png" width="240" height="240" alt="OCULUS Engine Logo" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Protocol-MCP%20JSON--RPC-3B82F6?style=flat-square" alt="Protocol"/>
  <img src="https://img.shields.io/badge/License-MIT-00FF88?style=flat-square" alt="License"/>
</p>

---

## What it does

OCULUS reduces how much source code an agent has to read for a given request. The "eye", "fovea" and "saccade" names are metaphors for the following concrete steps:

1. **Index** (`scan_directory_topology`): walks the repository and parses every `.py` file with Python's `ast` module (`.js`/`.ts` files are visited, but `ast.parse` only understands Python, so they are recorded as parse errors and produce no symbols). For each class/function it stores name, lines, arguments, docstring, up to 8 direct calls and a branch-count complexity score. Imports are recorded per file.
2. **Select** (`focus_saccadic_gaze(query, workspace_dir)`): splits the query into keywords (3+ characters) and scores each file by substring matches in the file name (+4), symbol names (+3) and docstrings (+1.5). The best file wins; inside it, the symbol with the highest complexity score is extracted with 2 lines of context.
3. **Summarize the rest**: for up to 5 other files, up to 6 signatures each (`kind name(args)`).
4. **Report**: `compression_ratio_pct = 1 - (excerpt + summaries) / (all indexed source characters)`, plus the Shannon entropy of the excerpt and two derived tuning numbers for ANIMA.

## What it does not do

- **No semantic guarantee.** Selection is keyword matching. If the query uses different words from the code, the wrong file or symbol can be selected, and anything outside the excerpt and the 5 summaries is simply not shown. There is no measurement of "zero semantic loss".
- **The compression figure is a character ratio** against the whole indexed workspace, so it is high by construction on any non-trivial repository. It is not a token count and not a measure of answer quality.
- **No hallucination pruning.** `phase_jitter_limit` and `action_beta` are arithmetic transformations of entropy and complexity (`beta = 0.40 + 0.05 * avg_complexity`, `jitter = max(1.4, 2.5 - 0.15 * entropy)`) passed to ANIMA as parameters; they do not inspect model output.
- Python only for symbol extraction.

---

## MCP server (`oculus_mcp.py`)

| Tool | What it does |
| :--- | :--- |
| `oculus_foveal_scan` | Steps 1-4 above for a query and a repository root. |
| `oculus_project_ast_graph` | Returns the symbol index (classes, functions, complexity, calls) for a directory. |
| `oculus_calibrate_sensory_proxy` | Entropy/complexity of a code fragment and the derived ANIMA parameters. |
| `oculus_inspect_symbol` | Returns the indexed metadata of one symbol. |

```bash
claude mcp add oculus-engine python <HEXAD_ROOT>/Oculus-Engine/oculus_mcp.py
```

The unified HEXAD server (`Hexad-Engine/hexad_mcp.py`) exposes `oculus_foveal_scan` and `oculus_project_ast_graph` as well.

---

## Tests

```bash
python -m pytest Oculus-Engine -q
```

The tests cover AST parsing, file selection, the character-ratio computation and the calibration parameters.

## License
MIT License.
