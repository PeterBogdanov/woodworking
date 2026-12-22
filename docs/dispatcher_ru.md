# dispatcher.py + контекст проекта

`dispatcher.py` маршрутизирует задачи между моделями (Ollama локально / DeepSeek) и пишет
учёт токенов в `out/usage.jsonl` + `out/usage_summary.json`.

## Цель

Локальную модель (qwen3-coder:30b) использовать для объёмного и легко проверяемого (переводы, черновики, однотипные правки),
DeepSeek flash — для кода по готовому проекту; мелкие правки, архитектура и G-code остаются за lead (см. AGENT.md).

## Доступные контексты (context/*.md)

| Контекст | Что покрывает |
|---|---|
| project | общее: модули, команды, правила маршрутизации, конвенции |
| cam | траектории (ops, pocket, растр, табы) |
| selection | выбор фрез, отказы, причины |
| verify | проверки (lint, heightmap, отчёт) |
| jobs | задания, прогон, карта работы |
| data | станок/фрезы/материалы |
| i18n | локализация (ключи, Message, API) |
| server | HTTP API и контракт ошибок |
| ui | фронтенд (app.js, i18n.js) |
| tray | фигура tray (параметры/формулы) |

## Как пользоваться (терминал)

```bash
python3 dispatcher.py --contexts                                    # список контекстов
python3 dispatcher.py "вопрос" --context tray                       # один контекст
python3 dispatcher.py "вопрос" --context selection --context data   # несколько
python3 dispatcher.py "вопрос" --context all                        # сразу все context/*.md
python3 dispatcher.py "вопрос" --context cam --verify               # + проверка DeepSeek
```

## Как пользоваться (агент / DeepSeek)

- Простая/доменная задача или вопрос → Ollama, подставь нужный контекст (`--context ...`).
- Точные расчёты / разбор отчёта / ошибки / архитектура → делай сам (DeepSeek) или `--verify`.
- Новая тема → файл `context/<тема>.md` (markdown); появится в `--contexts`.
- Следи за учётом токенов: `python3 dispatcher.py --report`.

## Замечание

Контекст помогает модели давать верные формулы/структуру, но в арифметике она может ошибаться —
критичные числа сверяй сам или через `--verify`.

## Файлы и routing gate

Приложить файлы к задаче и записать ответ обратно:

```bash
python3 dispatcher.py "переведи на английский, верни только перевод" --ollama \
  --file docs/jobs.md --write docs/jobs.md
python3 dispatcher.py "проверь эти файлы" --ollama --file a.md --file b.md
```

`--file` можно повторять; `--write` пишет ответ модели в указанный путь.

`scripts/check_routing.py` — git-хук `commit-msg` (включить один раз: `git config core.hooksPath .githooks`):
в каждом сообщении коммита нужен трейлер `Model:`, а доко-коммиту нужна запись `dispatcher.py`
в `out/usage.jsonl` после предыдущего коммита, если его не подписал один lead (`Model: lead`). Осознанный обход — `git commit --no-verify`.
