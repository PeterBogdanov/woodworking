#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка i18n-словарей и кода (требование 9).

Проверяет:
  1) одинаковый набор ключей во всех locales/*.json;
  2) одинаковый набор параметров ({name}) у каждого ключа во всех языках;
  3) согласованность plural (ключ либо plural во всех языках, либо нигде);
  4) нет неиспользуемых ключей;
  5) нет ссылок t()/data-i18n на отсутствующие ключи;
  6) нет захардкоженных кириллических строк в .js/.html вне t()/data-i18n.

    python3 scripts/check_i18n.py
"""

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALES_DIR = os.path.join(ROOT, "locales")
SKIP_DIRS = {"snapshot_20260922-191600", "out", "locales", ".git", "node_modules",
             "__pycache__", "cam_studio"}

CYR = re.compile(r"[А-Яа-яЁё]")
PARAM = re.compile(r"\{([A-Za-z_]\w*)(?::[^}]*)?\}")
LITERAL = re.compile(r"['\"]([A-Za-z][A-Za-z0-9_.]*)['\"]")
KEYREF = re.compile(
    r"(?:i18n\.t|BoardcamI18n\.t|\bt)\(\s*['\"]([A-Za-z0-9_.]+)['\"]"
    r"|data-i18n(?:-[a-z]+)?=[\"']([A-Za-z0-9_.]+)[\"']"
)


def strip_comments(text):
    """Убирает // , /* */ и <!-- --> , сохраняя число строк."""
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    text = re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    text = "\n".join(re.sub(r"//.*$", "", ln) for ln in text.splitlines())
    return text


def load_locales():
    out = {}
    if not os.path.isdir(LOCALES_DIR):
        return out
    for fn in sorted(os.listdir(LOCALES_DIR)):
        if fn.endswith(".json"):
            with open(os.path.join(LOCALES_DIR, fn), encoding="utf-8") as f:
                out[fn[:-5]] = json.load(f)
    return out


def params_of(template):
    if isinstance(template, dict):
        out = set()
        for v in template.values():
            out |= params_of(v)
        return out
    return set(PARAM.findall(template or ""))


def check_key_parity(locales):
    codes = list(locales)
    problems = []
    base = set(locales[codes[0]]["strings"])
    for c in codes[1:]:
        s = set(locales[c]["strings"])
        if base - s:
            problems.append("ключи есть в %s, нет в %s: %s" % (codes[0], c, sorted(base - s)))
        if s - base:
            problems.append("ключи есть в %s, нет в %s: %s" % (c, codes[0], sorted(s - base)))
    return problems


def check_params(locales):
    codes = list(locales)
    problems = []
    base = locales[codes[0]]["strings"]
    for key in base:
        p0 = params_of(base[key])
        for c in codes[1:]:
            pc = params_of(locales[c]["strings"].get(key, ""))
            if p0 != pc:
                problems.append("%s: параметры различаются (%s=%s vs %s=%s)"
                                % (key, codes[0], sorted(p0), c, sorted(pc)))
    return problems


def check_plural(locales):
    codes = list(locales)
    problems = []
    base = locales[codes[0]]["strings"]
    for key, val in base.items():
        is_dict = isinstance(val, dict)
        for c in codes[1:]:
            v2 = locales[c]["strings"].get(key)
            if isinstance(v2, dict) != is_dict:
                problems.append("%s: plural-форма не совпадает (%s=%s vs %s=%s)"
                                % (key, codes[0], "dict" if is_dict else "str",
                                   c, "dict" if isinstance(v2, dict) else "str"))
    return problems


def walk_code():
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in files:
            if not fn.endswith((".py", ".js", ".html")):
                continue
            p = os.path.join(dirpath, fn)
            try:
                yield os.path.relpath(p, ROOT), strip_comments(open(p, encoding="utf-8").read())
            except (OSError, UnicodeDecodeError):
                continue


def all_literals():
    used = set()
    for _, text in walk_code():
        used |= set(LITERAL.findall(text))
    return used


def explicit_key_refs():
    refs = set()
    for rel, text in walk_code():
        if rel.startswith("tests" + os.sep):
            continue
        for m in KEYREF.finditer(text):
            refs.add(m.group(1) or m.group(2))
    return refs


def check_used_and_missing(locales):
    problems = []
    base = set(locales[list(locales)[0]]["strings"])
    used = all_literals()
    constructed = {lit for lit in used if lit.endswith(".")}   # напр. "selection.", "role."
    for key in sorted(base):
        if key not in used and not any(key.startswith(p) for p in constructed):
            problems.append("неиспользуемый ключ: %s" % key)
    for key in sorted(explicit_key_refs()):
        if not key.endswith(".") and key not in base:
            problems.append("ссылка на отсутствующий ключ: %s" % key)
    return problems


def check_hardcoded_frontend():
    problems = []
    for rel, text in walk_code():
        if not rel.endswith((".js", ".html")):
            continue
        for i, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if not CYR.search(s):
                continue
            if re.search(r"\bt\(\s*['\"]", line) or "data-i18n" in line or "console." in line:
                continue
            problems.append("%s:%d: %s" % (rel, i, s[:110]))
    return problems


def main():
    locales = load_locales()
    problems = []
    if not locales:
        print("!! нет locales/*.json")
        return 1
    problems += check_key_parity(locales)
    problems += check_params(locales)
    problems += check_plural(locales)
    problems += check_used_and_missing(locales)
    problems += check_hardcoded_frontend()
    if problems:
        for p in problems:
            print("!!", p)
        print("Проблем: %d" % len(problems))
        return 1
    print("i18n OK: ключи, параметры, plural, ссылки и захардкоженные строки в порядке.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
