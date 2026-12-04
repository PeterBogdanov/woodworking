# -*- coding: utf-8 -*-
"""Коды отказов и помощники выбора инструмента (текст — в locales/*.json).

Стабильный код отказа (FINISH_FILLET, ROUGH_NONE, ...) отображается на i18n-ключ
"selection.<code_snake_case>". Текст резолвится из локали при рендере.
"""

from .. import i18n


def key(code):
    """Код отказа → i18n-ключ (FINISH_FILLET → selection.finish_fillet)."""
    return "selection." + code.lower()


def text(code, lang=None, **kw):
    """Резолвит текст отказа по коду (для совместимости)."""
    return i18n.t(key(code), lang, **kw)


def tool_short(t):
    return "%s (%s, D%.2f%s)" % (t["id"], t.get("title") or t["name"], t["dia"],
                                 ", R%.2f" % t["corner_r"] if t.get("corner_r") else "")


def nearest(tools, field, target):
    best = None
    for t in tools:
        v = t.get(field)
        if v is None:
            continue
        if best is None or abs(v - target) < abs(best.get(field) - target):
            best = t
    return best
