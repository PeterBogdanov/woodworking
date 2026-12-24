# -*- coding: utf-8 -*-
"""Постпроцессор Redline RTS-2 (RealTime CNC): шапка и преамбула файла.

Тело и хвост пишут операции; render() приводит весь текст к диалекту контроллера:
закрытые комментарии без вложенных скобок, M3/M5 без ведущего нуля.
G94 не выводится: его нет в списке команд RTS-2 (docs.realtimecnc.com/gcodes).
"""

import re

from .. import VERSION, full_version, i18n
from ..library.store import active_router, dial_for


def zero_note(blank, side="top", lang=None):
    if blank.origin == "corner":
        s = i18n.t("gcode.zero_corner", lang, w=blank.size_x, h=blank.size_y)
    else:
        s = i18n.t("gcode.zero_center", lang)
    if side == "bottom":
        s += i18n.t("gcode.zero_flip", lang)
    return s


SPINUP_SEC = 5.0    # пауза на разгон роутера, с


def spindle_start(rpm, lang=None):
    """Пуск шпинделя с паузой на разгон."""
    return ["S%d M3" % rpm, "G4 P%.1f (" % SPINUP_SEC + i18n.t("gcode.header.spinup_pause", lang, sec=SPINUP_SEC) + ")"]


def _tool_lines(tool, ctx, lang):
    m = ctx.get("machine") or {}
    return ["( TOOL     : %s" % tool["name"],
            "( " + i18n.t("gcode.header.dia", lang, dia=tool["dia"], shank=float(tool.get("shank", 6.35))),
            "( " + i18n.t("gcode.header.rpm", lang, rpm=tool["rpm"],
                          router=active_router(m)["name"], dial=_dial(tool, m)),
            "( " + i18n.t("gcode.header.feeds", lang, feed=tool["feed"],
                          plunge=tool["plunge"], ramp=tool["ramp"])]


def _dial(tool, machine):
    return tool["dial"] if "dial" in tool else dial_for(machine, tool["rpm"])


def _banner(title, tool_lines, ctx, lang):
    """Комментарии в начале файла: изделие, фреза (или список фрез), ноль, заготовка."""
    m = ctx.get("machine") or {}
    L = []
    L.append("(" + "=" * 68 + ")")
    L.append("( " + title)
    L.append("( " + i18n.t("gcode.header.units", lang, version=full_version(),
                          oscad=ctx.get("openscad_version", "?")))
    L.append("( SHAPE    : %s / %s  |  job: %s  |  run: %s" % (ctx.get("shape"), ctx.get("preset") or "-",
                                                             ctx.get("job") or "-", ctx.get("stamp") or "-"))
    L.append("(" + "=" * 68 + ")")
    L += tool_lines
    L.append("( ZERO     : %s" % ctx["zero"])
    b = ctx["blank"]
    stock_key = "gcode.header.stock_whole" if ctx.get("whole_blank") else "gcode.header.stock"
    L.append("( " + i18n.t(stock_key, lang, x=b.size_x, y=b.size_y, t=b.thick))
    L.append("( WOOD     : %s" % ctx.get("material", "-"))
    L.append("( " + i18n.t("gcode.header.control", lang, controller=m.get("controller", "Redline RTS-2"),
                          name=m.get("name", ""),
                          fx=m.get("field", [0, 0])[0], fy=m.get("field", [0, 0])[1]))
    L.append("(" + "=" * 68 + ")")
    return L


def header_lines(title, tool, ctx, lang=None):
    """ctx: dict(openscad_version, shape, preset, job, stamp, zero, blank, material, machine).

    M0 до первого M3: если в HMI остался тип шпинделя PWM, S роутера включает лазер на полную мощность."""
    m = ctx.get("machine") or {}
    L = _banner(title, _tool_lines(tool, ctx, lang), ctx, lang)
    L.append("G21 G17 G90")
    L.append("G54")
    L.append("G0 Z" + _fnum(ctx["z_safe"]))
    L.append("( MSG: " + i18n.t("gcode.header.spindle_msg", lang, router=active_router(m)["name"],
                               dial=_dial(tool, m), rpm=tool["rpm"]) + " )")
    L.append("M5")
    L.append("M0 (" + i18n.t("gcode.check_start", lang, name=tool["name"], dial=_dial(tool, m)) + ")")
    L += spindle_start(tool["rpm"], lang)
    L.append("G0 Z" + _fnum(ctx["z_safe"]))
    return L


def _fnum(v):
    from ..cam.gcode import fnum
    return fnum(v)


_XY = re.compile(r"^G0*[01]\b.*?X(-?[\d.]+).*?Y(-?[\d.]+)")


def _start_xy(lines):
    """Первая точка XY операции (координаты станка) или None."""
    for line in lines:
        m = _XY.match(line.partition("(")[0])
        if m:
            return float(m.group(1)), float(m.group(2))
    return None


def tool_change(tool, dial_val, start, z_safe, lang=None, first=False):
    """Смена фрезы и выход к началу операции.

    T и M6 - на разных строках: в одной строке контроллер смену не выполняет.
    M0 после M6 - проверка глазами: в режиме Tool Change Mode = Disabled контроллер
    пропускает M6 молча и продолжил бы старой фрезой. Переезды по XY - на верху оси Z
    (G53 G0 Z0): датчик длины и точка смены могут быть за прижимами.
    first: шпиндель в программе ещё не включался, та же пауза напоминает про лазер."""
    check = i18n.t("gcode.check_tool", lang, num=tool["num"], name=tool["name"], dial=dial_val)
    if first:
        check += ". " + i18n.t("gcode.check_laser", lang)
    L = ["M5", "G53 G0 Z0", "T%d" % tool["num"], "M6",
         "M0 (" + check + ")",
         "G21 G17 G90", "G54", "G53 G0 Z0"]
    if start:
        L.append("G0 X%s Y%s" % (_fnum(start[0]), _fnum(start[1])))
    L += spindle_start(tool["rpm"], lang)
    L.append("G0 Z" + _fnum(z_safe))
    return L


def render_multi(title, steps, ctx, lang=None):
    """Одна программа на несколько операций: steps = [(заголовок, фреза, GCode)].

    Смена фрезы пишется перед каждой операцией, где фреза другая, и в начале файла:
    если номер уже стоит, контроллер её пропускает."""
    m = ctx.get("machine") or {}
    listed = {}
    for _, tool, _ in steps:
        listed.setdefault(tool["num"], tool)
    L = _banner(title, ["( T%-2d %s" % (n, t["name"]) for n, t in listed.items()]
                + ["( " + i18n.t("gcode.header.toolset_mode", lang),
                   "( " + i18n.t("gcode.header.toolset_order", lang)], ctx, lang)
    prev = None
    body = []
    for k, (name, tool, g) in enumerate(steps):
        lines = list(g.L)
        while lines and lines[-1] in ("M30", "M05", ""):
            lines.pop()
        body.append("( ---- " + name)
        if prev is None or prev["num"] != tool["num"]:
            body += tool_change(tool, _dial(tool, m), _start_xy(lines), ctx["z_safe"], lang, first=prev is None)
        else:
            body += spindle_start(tool["rpm"], lang)
        body += lines
        prev = tool
    body += ["M5", "M30"]
    return "\n".join(dialect_line(line) for line in "\n".join(L + body).split("\n")) + "\n"


_LEADING_ZERO = re.compile(r"\b([GM])0(\d)\b")
_COMMENT_CHARS = str.maketrans({"(": "[", ")": "]", "\u00d7": "x", "\u2014": "-", "\u2013": "-"})


def dialect_line(line):
    """Строка в диалекте RTS-2: код без ведущих нулей, один закрытый комментарий."""
    code, paren, comment = line.partition("(")
    code = _LEADING_ZERO.sub(r"\1\2", code)
    if not paren:
        return code
    comment = comment.rstrip()
    # закрывающая скобка есть, только если она не парная к вложенной
    if comment.endswith(")") and comment.count(")") > comment.count("("):
        comment = comment[:-1]
    return code + "(" + comment.translate(_COMMENT_CHARS).rstrip() + ")"


def render(title, tool, ctx, body, lang=None):
    """Полный текст файла .nc: шапка + тело (тело уже содержит M5/M30)."""
    lines = "\n".join(header_lines(title, tool, ctx, lang) + body.L).split("\n")
    return "\n".join(dialect_line(line) for line in lines) + "\n"
