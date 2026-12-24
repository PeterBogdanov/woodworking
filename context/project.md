# boardcam — general information and rules

Wood CNC CAM. Machine: Onefinity Elite 2 Woodworker, Redline RTS-2 + HMI-600, router Bauer 23121E-B.
Stack: Python 3 (stdlib + babel), vanilla JS frontend (no bundler), geometry via OpenSCAD.

## Model routing (AGENT.md)
- DeepSeek flash — code from a finished design, doc drafts, repetitive edits. Local models are not used.
- lead — edits up to about 20 lines, questions, tests with non-trivial logic, architecture, everything that drives the cutter.
- Rule: delegate only when the task text and the review cost less than doing the work.

## Module map
- boardcam/cam/ — toolpaths (ops, pocket, gcode, tabs, settings)
- boardcam/design/ — product model (model, from_mesh, io)
- boardcam/geometry/ — polylines, offsets, distances
- boardcam/jobs/ — jobs and run (jobfile, run, jobsheet, package)
- boardcam/library/ — loading/validation of data (store)
- boardcam/post/ — Redline RTS-2 postprocessor (redline)
- boardcam/preview/ — top view SVG (topview), section of the design (section), thumbnails (thumbs)
- boardcam/scad/ — OpenSCAD (runner, echo, svg, stl)
- boardcam/selection/ — bit selection and refusals (rules, messages), states of the clamps (clamps)
- boardcam/verify/ — checks (lint, heightmap, analytic, report)
- boardcam/laser/ — diode laser: plan, toolpath, program, lint, preview; data/laser.json (docs/laser.md)
- boardcam/server.py — HTTP API; boardcam/i18n.py + locales/ — localization
- ui/ — frontend; scripts/check_i18n.py — locale check

## Commands
- python3 -m boardcam doctor
- python3 -m boardcam build <shape> [--preset NAME] [--set k=v]
- python3 -m boardcam plan jobs/<job>.json
- python3 -m boardcam generate jobs/<job>.json
- python3 scripts/check_i18n.py ; python3 -m pytest tests/
- python3 dispatcher.py "task" --context <topic>

## Conventions
- One task — one commit; commit message in English.
- After an edit — tests; if there are no tests for this area — add them.
- User messages — via i18n (key + params), not hardcoded.
- CLI language: LANG=ru_RU.UTF-8 / LANG=en_US.UTF-8.
