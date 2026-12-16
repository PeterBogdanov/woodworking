# dispatcher.py + project context

`dispatcher.py` routes tasks between models (local Ollama / DeepSeek) and logs
token usage to `out/usage.jsonl` + `out/usage_summary.json`.

## Goal

Use the local model (qwen3-coder:30b) **as much as possible** (routine, questions, drafts);
DeepSeek — control, architecture, complex work and exact calculations (see AGENT.md).

## Available contexts (context/*.md)

| Context | What it covers |
|---|---|
| project | general: modules, commands, routing rules, conventions |
| cam | toolpaths (ops, pocket, raster, tabs) |
| selection | bit selection, refusals, reasons |
| verify | checks (lint, heightmap, report) |
| jobs | jobs, run, job sheet |
| data | machine/bits/materials |
| i18n | localization (keys, Message, API) |
| server | HTTP API and error contract |
| ui | frontend (app.js, i18n.js) |
| tray | tray shape (parameters/formulas) |

## How to use (terminal)

```bash
python3 dispatcher.py --contexts                                    # list contexts
python3 dispatcher.py "question" --context tray                     # one context
python3 dispatcher.py "question" --context selection --context data # several
python3 dispatcher.py "question" --context all                      # all context/*.md at once
python3 dispatcher.py "question" --context cam --verify             # + DeepSeek verification
```

## How to use (agent / DeepSeek)

- Simple/domain task or question -> Ollama with the right context (`--context ...`).
- Exact calculations / report parsing / errors / architecture -> do it yourself (DeepSeek) or `--verify`.
- New topic -> file `context/<topic>.md` (markdown); it appears in `--contexts`.
- Watch token accounting: `python3 dispatcher.py --report`.

## Note

The context helps the model give correct formulas/structure, but it may make arithmetic errors —
verify critical numbers yourself or via `--verify`.
