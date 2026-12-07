# -*- coding: utf-8 -*-
"""Конфигурируемый постпроцессор G-code (по умолчанию — консервативный GRBL).

Все детали диалекта вынесены в конфиг (dict): шапка, единицы, шпиндель,
задержка, нумерация строк, дуги, хвост. Тело траектории — только линейные
ходы G0/G1 (без циклов и дуг). MASSO-постпроцессор старого конвейера не трогаем.
"""

import re

from ..cam.gcode import fnum

_ARC_RE = re.compile(r"^G0?[23]\b")


def default_config():
    """Консервативный, широко совместимый диалект GRBL."""
    return {
        "header": ["( UNVERIFIED on target machine — air cut first )"],
        "units": "G21",           # миллиметры
        "absolute": "G90",        # абсолютные координаты
        "plane": "G17",           # плоскость XY
        "feed_mode": "G94",       # подача в мм/мин
        "spindle_on": "M3 S{rpm}",
        "spindle_off": "M5",
        "dwell": "G4 P{sec}",     # пауза на разгон шпинделя
        "line_numbers": False,
        "arcs": False,            # только линейные ходы (дуги не генерируем)
        "program_end": "M2",
        "park": "G0 X0 Y0",
        "spinup_sec": 3.0,
    }


def render(gcode, cfg=None, title="", z_safe=9.0, rpm=12000):
    """Полный текст .nc: шапка + тело gcode + хвост, по конфигу cfg (dict).

    gcode — объект GCode (тело с атрибутом .L — список строк). Нумерация строк
    (если включена) применяется только к строкам тела. Арки не эмитируются.
    """
    merged = dict(default_config())
    merged.update(cfg or {})
    out = []

    for line in merged["header"]:
        out.append(line)
    if title:
        out.append("( " + title + " )")

    out.append(merged["units"])
    out.append(merged["absolute"])
    out.append(merged["plane"])
    out.append(merged["feed_mode"])
    out.append("G0 Z" + fnum(float(z_safe)))
    out.append(merged["spindle_on"].format(rpm=int(rpm)))
    if merged.get("spinup_sec"):
        out.append(merged["dwell"].format(sec=merged["spinup_sec"]))

    body = list(getattr(gcode, "L", []) or [])
    if merged["line_numbers"]:
        for i, line in enumerate(body):
            out.append("N%d %s" % (10 * (i + 1), line))
    else:
        out.extend(body)

    out.append("G0 Z" + fnum(float(z_safe)))   # отвод на безопасную высоту
    out.append(merged["spindle_off"])
    if merged.get("park"):
        out.append(merged["park"])
    out.append(merged["program_end"])
    return "\n".join(out) + "\n"


def has_arcs(text):
    """True, если в тексте есть ходы G2/G3 (дуги)."""
    return any(_ARC_RE.match(l) for l in text.splitlines())
