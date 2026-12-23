#!/usr/bin/env python3
"""
AI Task Dispatcher — woodworking project
Роли по AGENT.md:
  - DeepSeek API (deepseek-flash / deepseek-v4-pro): код по готовому проекту, черновики
  - lead (оркестратор): контроль, архитектура, всё, что управляет фрезой

Текст задачи, контекст и приложенные файлы уходят на api.deepseek.com:
не прикладывать секреты, ключи и личные данные.

Использование:
  python dispatcher.py "задача"
  python dispatcher.py "задача" --file docs/jobs.md --write docs/jobs.md   # файл в задачу, ответ в файл
  python dispatcher.py "задача" --file a.md --file b.md                    # несколько файлов
  python dispatcher.py "задача" --context tray        # подставить контекст context/tray.md
  python dispatcher.py "задача" --context all         # подставить ВСЕ context/*.md
  python dispatcher.py --contexts            # список доступных контекстов
  python dispatcher.py --report              # сводка по токенам/моделям

Учёт использования (кто что делал и сколько токенов):
  Каждый вызов модели дописывается строкой в out/usage.jsonl,
  а агрегированные итоги по моделям — в out/usage_summary.json.
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
import textwrap
import urllib.request
import urllib.error

# ── Конфиг ──────────────────────────────────────────────────────────────────
def _load_env_fallback():
    for fpath in [os.path.expanduser("~/.zshrc"), os.path.expanduser("~/.bashrc")]:
        if os.path.exists(fpath):
            try:
                with open(fpath, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("export DEEPSEEK_API_KEY=") and not os.getenv("DEEPSEEK_API_KEY"):
                            v = line.split("=", 1)[1].strip("'\" ")
                            os.environ["DEEPSEEK_API_KEY"] = v
            except Exception:
                pass

_load_env_fallback()

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_HOST    = "https://api.deepseek.com"
DEEPSEEK_CHEAP   = "deepseek-flash"
DEEPSEEK_STRONG  = "deepseek-v4-pro"  # для сложных задач

# Слова-маркеры сложной задачи → сильная модель DeepSeek
COMPLEX_KEYWORDS = [
    "архитектур", "рефактор", "новый модуль", "совместимост",
    "интерфейс", "дизайн", "ошибка непонятна", "не работает",
    "architecture", "refactor", "new module", "compatibility",
    "interface", "design", "unknown error",
]

# ── Учёт использования (кто + токены) ────────────────────────────────────────
REPO_ROOT     = os.path.dirname(os.path.abspath(__file__))
USAGE_LOG     = os.path.join(REPO_ROOT, "out", "usage.jsonl")
USAGE_SUMMARY = os.path.join(REPO_ROOT, "out", "usage_summary.json")


def _usage_record(task, model, provider, route, kind, usage):
    """Строка журнала: кто (model) что (task) сделал и сколько токенов потратил."""
    return {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "task": task,
        "task_id": hashlib.sha256(task.encode("utf-8")).hexdigest()[:8],
        "model": model,
        "provider": provider,   # "deepseek" | "harness"
        "route": route,         # "default" | "manual"
        "kind": kind,           # "answer"
        "prompt_tokens": int(usage.get("prompt_tokens", 0) or 0),
        "completion_tokens": int(usage.get("completion_tokens", 0) or 0),
        "total_tokens": int(usage.get("total_tokens", 0) or 0),
    }


def log_usage(record: dict) -> None:
    """Дописывает запись в JSONL и обновляет агрегированную сводку."""
    os.makedirs(os.path.dirname(USAGE_LOG), exist_ok=True)
    with open(USAGE_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    summary = {}
    if os.path.exists(USAGE_SUMMARY):
        try:
            with open(USAGE_SUMMARY, encoding="utf-8") as f:
                summary = json.load(f)
        except Exception:
            summary = {}

    model = record["model"]
    m = summary.setdefault("models", {}).setdefault(model, {
        "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
    })
    m["calls"] += 1
    m["prompt_tokens"]     += record["prompt_tokens"]
    m["completion_tokens"] += record["completion_tokens"]
    m["total_tokens"]      += record["total_tokens"]

    t = summary.setdefault("total", {
        "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
    })
    t["calls"] += 1
    t["prompt_tokens"]     += record["prompt_tokens"]
    t["completion_tokens"] += record["completion_tokens"]
    t["total_tokens"]      += record["total_tokens"]

    with open(USAGE_SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)


def print_usage_report() -> None:
    """Печатает накопленную сводку по моделям."""
    if not os.path.exists(USAGE_SUMMARY):
        print("Записей об использовании пока нет.")
        return
    with open(USAGE_SUMMARY, encoding="utf-8") as f:
        summary = json.load(f)

    print(f"\n{'='*62}")
    print("СВОДКА ПО МОДЕЛЯМ (накоплено)")
    print(f"{'='*62}")
    print(f"{'МОДЕЛЬ':<24} {'ВЫЗОВЫ':>7} {'PROMPT':>10} {'COMPL':>10} {'ВСЕГО':>10}")
    for model, m in sorted(summary.get("models", {}).items()):
        print(f"{model:<24} {m['calls']:>7} {m['prompt_tokens']:>10} "
              f"{m['completion_tokens']:>10} {m['total_tokens']:>10}")
    t = summary.get("total", {})
    print("-" * 62)
    print(f"{'ИТОГО':<24} {t.get('calls', 0):>7} {t.get('prompt_tokens', 0):>10} "
          f"{t.get('completion_tokens', 0):>10} {t.get('total_tokens', 0):>10}")

# ── Контекст проекта (справочные .md, подставляются в промпт) ──────────────────
CONTEXT_DIR = os.path.join(REPO_ROOT, "context")


def list_contexts():
    """Доступные контексты: [(имя, путь)] из context/*.md."""
    out = []
    if os.path.isdir(CONTEXT_DIR):
        for fn in sorted(os.listdir(CONTEXT_DIR)):
            if fn.endswith(".md"):
                out.append((fn[:-3], os.path.join(CONTEXT_DIR, fn)))
    return out


def load_context(name):
    """Текст context/<name>.md или None."""
    for n, p in list_contexts():
        if n == name:
            with open(p, encoding="utf-8") as f:
                return f.read().strip()
    return None


def build_prompt(task, contexts):
    """Задача + подставленный контекст проекта. 'all' = все context/*.md."""
    names = list(contexts or [])
    if "all" in names:
        names = [n for n, _ in list_contexts()] + [n for n in names if n != "all"]
    parts, seen = [], set()
    for n in names:
        p = load_context(n)
        if p and p not in seen:
            seen.add(p)
            parts.append(p)
    if not parts:
        return task
    return ("Справочный контекст проекта (используй его для точного ответа):\n\n"
            + "\n\n".join(parts) + "\n\nЗАДАЧА: " + task)


def attach_files(task, files):
    """Прикладывает содержимое --file к задаче (для перевода/правки файлов)."""
    if not files:
        return task
    parts = []
    for path in files:
        try:
            with open(path, encoding="utf-8") as f:
                content = f.read()
        except OSError as e:
            print(f"[файл не прочитан: {path}: {e}]", file=sys.stderr)
            sys.exit(1)
        parts.append("=== FILE: %s ===\n%s\n=== END FILE: %s ===" % (path, content, path))
    return task + "\n\n" + "\n\n".join(parts)

class CutOffError(RuntimeError):
    """The answer is not complete: never write it to a file."""


def strip_fence(text: str) -> str:
    """Remove one markdown code fence wrapping the whole answer (```lang ... ```)."""
    lines = text.strip().splitlines()
    if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return text

# ── HTTP helpers ─────────────────────────────────────────────────────────────
def _post(url: str, payload: dict, headers=None) -> dict:
    data = json.dumps(payload).encode()
    req  = urllib.request.Request(url, data=data,
                                   headers={"Content-Type": "application/json",
                                            **(headers or {})},
                                   method="POST")
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())

# ── DeepSeek ─────────────────────────────────────────────────────────────────
def ask_deepseek(prompt: str, system: str = "", model: str = DEEPSEEK_CHEAP):
    """Возвращает кортеж (текст, usage-словарь с токенами)."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    print(f"[DeepSeek → {model}] отправляю...", flush=True)
    result = _post(f"{DEEPSEEK_HOST}/v1/chat/completions",
                   {"model": model, "messages": messages},
                   headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"})
    u = result.get("usage") or {}
    usage = {
        "prompt_tokens": u.get("prompt_tokens") or 0,
        "completion_tokens": u.get("completion_tokens") or 0,
        "total_tokens": u.get("total_tokens") or 0,
    }
    print(f"[DeepSeek {model}] токены: prompt={usage['prompt_tokens']}, "
          f"completion={usage['completion_tokens']}, всего={usage['total_tokens']}", flush=True)
    choice = result["choices"][0]
    if choice.get("finish_reason") == "length":
        raise CutOffError("answer cut off (finish_reason=length, prompt=%d, completion=%d); "
                          "send fewer/smaller files or a fragment instead of the whole file"
                          % (usage["prompt_tokens"], usage["completion_tokens"]))
    return choice["message"]["content"], usage

# ── Маршрутизатор ────────────────────────────────────────────────────────────
def is_complex(task: str) -> bool:
    low = task.lower()
    return any(kw in low for kw in COMPLEX_KEYWORDS)

def dispatch(task: str, contexts=None) -> str:
    print(f"\n{'='*60}")
    print(f"ЗАДАЧА: {textwrap.shorten(task, 120)}")
    print(f"{'='*60}\n")

    system = (
        "Ты — помощник в проекте деревообработки (boardcam). "
        "Отвечай конкретно, пиши только код или объяснение — без лишних слов."
    )
    model = DEEPSEEK_STRONG if is_complex(task) else DEEPSEEK_CHEAP
    answer, usage = ask_deepseek(build_prompt(task, contexts or []), system, model=model)
    log_usage(_usage_record(task, model, "deepseek", "default", "answer", usage))
    print(f"\n── Ответ DeepSeek ({model}) ──────────────────────────────")
    print(answer)

    print(f"\n{'='*60}\n")
    print_usage_report()
    return answer

# ── CLI ───────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="AI Task Dispatcher")
    parser.add_argument("task", nargs="?", help="Задача (или читается из stdin)")
    parser.add_argument("--deepseek", action="store_true",
                        help="Ничего не меняет: DeepSeek — единственный маршрут")
    parser.add_argument("--report",   action="store_true",
                        help="Показать сводку по токенам/моделям и выйти")
    parser.add_argument("--log",      action="store_true",
                        help="Дописать запись в журнал (внешний агент/харнес) и выйти")
    parser.add_argument("--model",    help="Модель для записи --log (по умолчанию deepseek-v4-pro)")
    parser.add_argument("--prompt",   type=int, default=0, help="prompt-токены для --log")
    parser.add_argument("--completion", type=int, default=0, help="completion-токены для --log")
    parser.add_argument("--context", action="append", default=[],
                        help="Добавить контекст context/<name>.md (можно несколько раз)")
    parser.add_argument("--file", action="append", default=[],
                        help="Приложить файл к задаче (можно несколько раз)")
    parser.add_argument("--write", default=None,
                        help="Записать ответ модели в файл (например --write docs/jobs.md)")
    parser.add_argument("--contexts", action="store_true",
                        help="Показать доступные контексты и выйти")
    args = parser.parse_args()

    if args.contexts:
        ctxs = list_contexts()
        if not ctxs:
            print("Нет контекстов: папка context/ пуста или отсутствует.")
        else:
            print("Доступные контексты (context/*.md):")
            for n, p in ctxs:
                print("  %-16s %s" % (n, p))
        sys.exit(0)

    if args.report:
        print_usage_report()
        sys.exit(0)

    if args.log:
        task = args.task or sys.stdin.read().strip()
        if not task:
            parser.print_help()
            sys.exit(1)
        model = args.model or "deepseek-v4-pro"
        usage = {"prompt_tokens": args.prompt, "completion_tokens": args.completion,
                 "total_tokens": args.prompt + args.completion}
        log_usage(_usage_record(task, model, "harness", "manual", "answer", usage))
        print(f"[harness] запись добавлена: {model} ({args.prompt}+{args.completion} токенов)")
        print_usage_report()
        sys.exit(0)

    task = args.task or sys.stdin.read().strip()
    if not task:
        parser.print_help()
        sys.exit(1)

    task = attach_files(task, args.file)
    try:
        answer = dispatch(task, contexts=args.context)
    except CutOffError as e:
        print(f"[cut off] {e}" + (f"; {args.write} not written" if args.write else ""),
              file=sys.stderr)
        sys.exit(2)
    if args.write and answer is not None:
        with open(args.write, "w", encoding="utf-8") as f:
            f.write(strip_fence(answer).rstrip() + "\n")
        print(f"[written] {args.write}")

if __name__ == "__main__":
    main()
