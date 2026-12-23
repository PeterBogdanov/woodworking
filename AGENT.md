# Task Allocation Rules Between Models

This file lives in the project root.
lead reads it before every task, decides who gets it, and controls the result.

---

## ROUTING GATE — read before every task

> **STOP. Classify the task first. Do not start work before choosing a route.**

| Task | Route | How |
|---|---|---|
| Bulky and easy to check: `_ru.md` translations, locale keys, doc drafts, repetitive edits; anything that must stay on the local network | **local Ollama** | `python3 dispatcher.py "<task>" --ollama [--context <topic>] [--file <path>]` |
| Code from a finished design, larger than about 20 lines | **DeepSeek flash** | `python3 dispatcher.py "<task>" --deepseek --file <path>` |
| Edit up to about 20 lines, question, tests with non-trivial logic, architecture, breaking change, unclear error, anything that drives the cutter (toolpaths, post, feeds, safety checks) | **lead** (do it yourself) | — |

- Delegate only when writing the task and reviewing the answer costs less than doing the work.
- lead reviews every delegated result before applying it.
- Every reply starts with a route line: `Route: ollama`, `Route: deepseek` or `Route: lead — <reason>`.
- Every commit message carries a `Model:` trailer naming the model that did the work (`lead` or `claude-*` for lead).
- `scripts/check_routing.py` (git `commit-msg` hook) blocks a commit without the trailer, and a docs-only commit not signed by lead alone when `out/usage.jsonl` has no dispatcher record since the previous commit.

---

## Executors

| Role | Model | Where | Cost |
|------|--------|-----|-----------|
| **Local** | `qwen3-coder:30b` | `$OLLAMA_HOST` | Free |
| **DeepSeek cheap** | `deepseek-flash` | `https://api.deepseek.com` | Cheap — code and verification |
| **DeepSeek strong (API)** | `deepseek-v4-pro` | `https://api.deepseek.com` | More expensive — backup |
| **Orchestrator** | lead | — | Control and architecture |

**Keys** are stored in `~/.zshrc` (not in code):
```
DEEPSEEK_API_KEY=sk-...  # DeepSeek API
OLLAMA_HOST=http://<ollama-host>:11434
```

**Dispatcher:** `python3 dispatcher.py` — see below.

---

## Task routing

> **Main rule: pick the cheapest route in total**, counting the lead's tokens for the task text and the review.

### → Local (Ollama, free)
- Translations, locale keys, documentation drafts
- Repetitive edits from an exact example
- Content that must not leave the local network
- Not for G-code, toolpaths or tests with non-trivial logic

### → DeepSeek flash (cheap)
- Implementing a design prepared by lead
- Verifying a local result (`--verify`)
- A task Ollama failed

### → lead (orchestrator)
- Small edits and questions
- Architecture, data formats, breaking changes
- Unclear errors, tests with non-trivial logic
- Everything that drives the cutter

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

- Ollama failed once → pass to DeepSeek flash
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
  - `post/` — postprocessor (Redline RTS-2)
  - `preview/` — top view
- `packaging/` — release packages for Linux and Windows, called by `.github/workflows/release.yml` (docs/release.md)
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
