# -*- coding: utf-8 -*-
"""Прогон по диапазонам Customizer: фигура не должна падать ни на одной комбинации.

Диапазоны читаются из аннотаций .scad (// [min:step:max], // [a, b], // [a:Label, ...]).
Варианты: значения по умолчанию, каждый параметр по одному на краях диапазона,
плюс случайные комбинации (seed фиксирован). Для каждого - построение дизайна
(без STL) и план. Исключение = провал; отказ плана или ошибка фигуры = норма,
считается и печатается.
"""

import os
import random
import re
import time

from . import i18n

_PARAM = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*([^;]+);\s*//\s*\[([^\]]*)\]")


def customizer_params(script):
    """-> [(имя, значение по умолчанию (строка), список вариантов (строки))]. Только до первого module/function."""
    out = []
    hidden = False
    with open(script, encoding="utf-8") as f:
        for line in f:
            if re.match(r"^\s*(module|function)\b", line):
                break
            m = re.match(r"^\s*/\*\s*\[(.*?)\]\s*\*/", line)
            if m:
                hidden = m.group(1).strip().lower() == "hidden"
                continue
            if hidden:
                continue
            m = _PARAM.match(line)
            if not m:
                continue
            name, default, spec = m.group(1), m.group(2).strip().strip('"'), m.group(3)
            if ":" in spec and "," not in spec:
                parts = [p.strip() for p in spec.split(":")]
                if len(parts) == 3:
                    lo, step, hi = (float(x) for x in parts)
                elif len(parts) == 2:
                    lo, hi = (float(x) for x in parts)
                    step = 1.0
                else:
                    continue
                n = int(round((hi - lo) / step))
                vals = [lo + step * k for k in range(n + 1)]
                out.append((name, default, [_fmt(v) for v in vals]))
            else:
                vals = []
                for item in spec.split(","):
                    item = item.strip()
                    if not item:
                        continue
                    vals.append(item.split(":")[0].strip())
                out.append((name, default, vals))
    return out


_LITERAL = re.compile(r"""^\s*([A-Za-z_]\w*)\s*=\s*(-?\d+\.?\d*|"[^"]*"|true|false)\s*;\s*(?://\s*(.*?))?\s*$""")
_SERVICE = {"export", "floor_style", "floor_steps", "seg_2d", "seg_3d"}     # выбирает сам boardcam


def shape_params(script):
    """Параметры формы для редактора: [{name, default, values, label}].

    Кроме переменных с диапазоном в комментарии берутся и простые присваивания чисел и строк:
    в скетчах от модели диапазонов нет. label - пояснение из комментария рядом или строкой выше."""
    ranged = {n: (d, v) for n, d, v in customizer_params(script)}
    out, hidden, above = [], False, ""
    with open(script, encoding="utf-8") as f:
        for line in f:
            if re.match(r"^\s*(module|function)\b", line):
                break
            m = re.match(r"^\s*/\*\s*\[(.*?)\]\s*\*/", line)
            if m:
                hidden, above = m.group(1).strip().lower() == "hidden", ""
                continue
            text = re.match(r"^\s*//\s*(.*?)\s*$", line)
            if text:
                above = "" if re.match(r"^\W*$|^=", text.group(1)) else text.group(1)
                continue
            m = re.match(r"^\s*([A-Za-z_]\w*)\s*=", line)
            name = m.group(1) if m else None
            if name in ranged and not hidden:
                default, values = ranged[name]
                out.append({"name": name, "default": default, "values": values, "label": above})
            elif name and not hidden and name not in _SERVICE:
                m = _LITERAL.match(line)
                if m:
                    value = m.group(2)
                    out.append({"name": name, "default": value.strip('"'), "label": m.group(3) or "",
                                "values": ["true", "false"] if value in ("true", "false") else []})
            above = ""
    return out


def _fmt(v):
    return ("%.6g" % v)


def sweep(root, shape, lib, samples=40, material=None, budget=2.0, seed=1, lang=None):
    from .jobs.run import build_design
    from .selection import rules
    from .scad import runner
    script = os.path.join(root, "shapes", shape + ".scad")
    params = customizer_params(script)
    if not params:
        print(i18n.t("sweep.no_params", lang, script=script))
        return 1
    osc = runner.OpenScad()
    base = {n: d for n, d, v in params}
    cases = [("default", dict(base))]
    for n, d, vals in params:
        for v in (vals[0], vals[-1]):
            if v != d:
                c = dict(base)
                c[n] = v
                cases.append(("%s=%s" % (n, v), c))
    rnd = random.Random(seed)
    for k in range(samples):
        c = {n: rnd.choice(vals) for n, d, vals in params}
        cases.append(("random%d" % k, c))
    params_text = i18n.t("sweep.params", lang, n=len(params))
    variants_text = i18n.t("sweep.variants", lang, n=len(cases))
    print(i18n.t("sweep.shape_summary", lang, shape=shape, params=params_text, variants=variants_text))
    fails = refusals = errors = slow = 0
    worst = 0.0
    t_all = time.time()
    for label, c in cases:
        t0 = time.time()
        try:
            design, res = build_design(root, shape, None, c, openscad=osc, want_stl=False)
            plan = rules.plan(design, lib, material, lang=lang)
            dt = time.time() - t0
            worst = max(worst, dt)
            if design.errors():
                errors += 1
                status = i18n.t("sweep.status_figure_error", lang,
                                codes="; ".join(m.code for m in design.errors()))
            elif not plan.ok:
                refusals += 1
                status = i18n.t("sweep.status_refusal", lang,
                                codes="; ".join(m.code for m in plan.refusals))
            else:
                status = i18n.t("sweep.status_ok", lang,
                                files=", ".join(o.filename for o in plan.ops))
            if dt > budget:
                slow += 1
                status += i18n.t("sweep.slow", lang, seconds=dt)
        except Exception as e:      # noqa: BLE001 - именно исключения и ищем
            fails += 1
            dt = time.time() - t0
            status = i18n.t("sweep.exception", lang, type=type(e).__name__, error=e)
        print(i18n.t("sweep.case_row", lang, label=label, seconds=dt, status=status))
    print(i18n.t("sweep.total", lang,
                 variants=i18n.t("sweep.variants", lang, n=len(cases)),
                 total=time.time() - t_all,
                 exceptions=i18n.t("sweep.exceptions", lang, n=fails),
                 refusals=i18n.t("sweep.refusals", lang, n=refusals),
                 errors=i18n.t("sweep.errors", lang, n=errors),
                 budget=budget, slow=slow, worst=worst))
    return 1 if fails else 0
