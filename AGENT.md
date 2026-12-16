# Task Allocation Rules Between Models

This file lives in the project root.
lead reads it before every task, decides who gets it, and controls the result.

---

## ROUTING GATE — read before every task

> **STOP. Classify the task first. Do not start work before choosing a route.**

| Task | Route | How |
|---|---|---|
| Routine edit, docs (`*.md`, `docs/`, `context/`), tests, rename, small script, question | **local Ollama (MUST)** | `python3 dispatcher.py "<task>" --ollama [--context <topic>] [--file <path>]` |
| Verify a local result | **DeepSeek flash** | add `--verify` |
| Architecture, breaking change, multi-module, unclear error | **lead** (do it yourself) | state why it could not be routed |

- A task from the first row **MUST** be delegated to `dispatcher.py --ollama`. Doing it inline is a process violation.
- Every reply starts with a route line: `Route: ollama (dispatch)` or `Route: lead — <reason>`.
- Every commit message carries a `Model:` trailer naming the model that did the work.
- `scripts/check_routing.py` (git `commit-msg` hook) blocks a commit without the trailer and a docs-only commit without a dispatcher record in `out/usage.jsonl`.

---

## Executors

| Role | Model | Where | Cost |
|------|--------|-----|-----------|
| **Local** | `qwen3-coder:30b` | `http://localhost:11434` | Free |
| **DeepSeek cheap** | `deepseek-flash` | `https://api.deepseek.com` | Cheap — for verification |
| **DeepSeek strong (API)** | `deepseek-v4-pro` | `https://api.deepseek.com` | More expensive — backup |
| **Orchestrator** | lead | — | Control and architecture |

**Keys** are stored in `~/.zshrc` (not in code):
```
DEEPSEEK_API_KEY=sk-...  # DeepSeek API
OLLAMA_HOST=http://localhost:11434
```

**Dispatcher:** `python3 dispatcher.py` — see below.

---

## Task routing

> **Main rule: local Ollama — AS MUCH AS POSSIBLE.** DeepSeek/dispatcher — control only:
> review and apply Ollama's result, run tests, architecture decisions and breaking changes.
> Always try the local model first; go to DeepSeek only after a failure or for control.

### → Local (Ollama, free) — default (AS MUCH AS POSSIBLE)
- Routine edits following an existing example
- Adding tests to existing functions
- Documentation, comments, renaming
- Small scripts and utilities
- Any task without signs of complexity

### → DeepSeek flash (verification, cheap)
- Verify Ollama's result (`--verify`)
- A task Ollama failed on the first try

### → lead (orchestrator, only it)
- Architecture decisions: module structure, interfaces, data formats
- Any breaking change
- Investigation of unclear errors
- If DeepSeek failed too

---

## Using dispatcher.py

```bash
# Auto route (routine → Ollama, complex → DeepSeek)
python3 dispatcher.py "task"

# Ollama implements, DeepSeek verifies
python3 dispatcher.py "task" --verify

# Force to Ollama
python3 dispatcher.py "task" --ollama

# Force to DeepSeek
python3 dispatcher.py "task" --deepseek

```

---

## Rules for everyone

1. Before a task, read this file and the project module map.
2. Do not change the architecture or public interfaces without an explicit command.
3. One task — one commit. Always commit before a major agent edit so you can roll back.
4. Run tests after the edit. If there are no tests for this area, add them first.
5. In the commit message or file header, state which model did what.
6. Never include secrets or keys in code or in requests.
7. All commits are in English only.
8. Keep the primary language English; translate all *.md files to Russian by adding a `_ru.md` file.

---

## Escalation

- Ollama failed twice → pass to DeepSeek flash
- DeepSeek strong failed or the task is architectural → return to lead
- Don't know who → up, not down

---

## Project module map

> To fill in: a short description of each module.

- `boardcam/` — main CAM library
  - `cam/` — G-code generation (pockets, profile, tabs)
  - `design/` — product model, loading from mesh
  - `geometry/` — polylines, offsets, distances
  - `jobs/` — job files, sheets, packages
  - `scad/` — OpenSCAD work (echo, runner, svg, stl)
  - `selection/` — selection rules
  - `verify/` — analytics, heightmap, lint, reports
  - `post/` — postprocessor (Masso)
  - `preview/` — top view
- `dispatcher.py` — task router between models
- `tune_pipeline.py` — pipeline tuning
- `tests/` — tests
- `data/` — machine.json, materials.json, tools.json
- `out/` — work results (NC, SVG, reports, cache)
- `shapes/` — SCAD shapes (leaf, pinwheel, tray)
- `cam_studio/` — separate CamStudio prototype (its own `server.py`, `cam/`, WebGL UI). Not connected to `boardcam` and does **not read `data/tools.json`**: modes are hardcoded in `cam/generator.py`. Run: `python3 cam_studio/run.py 8090`
- `tests/fixtures/` — test images (moved from the removed `board_v3/samples/`)

## Changes forbidden without explicit command

> To fill in: what must not be touched.

## Test command

```bash
python3 -m pytest tests/
```
