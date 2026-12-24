# Task Allocation Rules Between Models

This file lives in the project root.
lead reads it before every task, decides who gets it, and controls the result.

---

## ROUTING GATE — read before every task

> **STOP. Classify the task first. Do not start work before choosing a route.**

| Task | Route | How |
|---|---|---|
| Code from a finished design, larger than about 20 lines; bulky and easy to check work: doc drafts, repetitive edits | **DeepSeek flash** | `python3 dispatcher.py "<task>" [--context <topic>] [--file <path>]` |
| Edit up to about 20 lines, question, tests with non-trivial logic, architecture, breaking change, unclear error, anything that drives the cutter (toolpaths, post, feeds, safety checks), anything with private data | **lead** (do it yourself) | — |

- Delegate only when writing the task and reviewing the answer costs less than doing the work.
- Everything given to the dispatcher leaves for api.deepseek.com: no secrets, keys or private data in tasks and files.
- Local models are not used: tried until 2026-12-22, the results had to be redone.
- lead reviews every delegated result before applying it.
- Every reply starts with a route line: `Route: deepseek` or `Route: lead — <reason>`.
- Every commit message carries a `Model:` trailer naming the model that did the work (`lead` or `claude-*` for lead).
- `scripts/check_routing.py` (git `commit-msg` hook) blocks a commit without the trailer, and a docs-only commit not signed by lead alone when `out/usage.jsonl` has no dispatcher record since the previous commit.

---

## Executors

| Role | Model | Where | Cost |
|------|--------|-----|-----------|
| **DeepSeek cheap** | `deepseek-flash` | `https://api.deepseek.com` | Cheap — code and drafts |
| **DeepSeek strong (API)** | `deepseek-v4-pro` | `https://api.deepseek.com` | More expensive — backup |
| **Orchestrator** | lead | — | Control and architecture |

**Keys** are stored in `~/.zshrc` (not in code):
```
DEEPSEEK_API_KEY=sk-...  # DeepSeek API
```

**Dispatcher:** `python3 dispatcher.py` — see below.

---

## Task routing

> **Main rule: pick the cheapest route in total**, counting the lead's tokens for the task text and the review.

### → DeepSeek flash (cheap)
- Implementing a design prepared by lead
- Documentation drafts, repetitive edits from an exact example
- Not for G-code, toolpaths or tests with non-trivial logic

### → lead (orchestrator)
- Small edits and questions
- Architecture, data formats, breaking changes
- Unclear errors, tests with non-trivial logic
- Everything that drives the cutter
- Content that must not leave the local network

---

## Using dispatcher.py

```bash
python3 dispatcher.py "task" --file a.md --write a.md
python3 dispatcher.py --report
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

- DeepSeek failed once or the task is architectural → return to lead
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
  - `laser/` — programs for the diode laser, with a linter of their own (docs/laser.md)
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
