# dispatcher.py + project context

`dispatcher.py` routes tasks between models (local Ollama / DeepSeek) and logs
token usage to `out/usage.jsonl` + `out/usage_summary.json`.

## Goal

Use the local model (qwen3-coder:30b) for bulky, easy to check work (translations, drafts, repetitive edits),
DeepSeek flash for code from a finished design; small edits, architecture and G-code stay with lead (see AGENT.md).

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

## Files and the routing gate

Attach files to the task and write the answer back:

```bash
python3 dispatcher.py "translate to English, return only the translation" --ollama \
  --file docs/jobs.md --write docs/jobs.md
python3 dispatcher.py "review these files" --ollama --file a.md --file b.md
```

`--file` can be repeated; `--write` writes the model's answer to the given path.

`scripts/check_routing.py` is a git `commit-msg` hook (enable once: `git config core.hooksPath .githooks`):
every commit message needs a `Model:` trailer, and a docs-only commit needs a `dispatcher.py`
record in `out/usage.jsonl` after the previous commit, unless lead alone signed it (`Model: lead`). Bypass deliberately with `git commit --no-verify`.
