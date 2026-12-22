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


def header_lines(title, tool, ctx, lang=None):
    """ctx: dict(openscad_version, shape, preset, job, stamp, zero, blank, material, machine)."""
    m = ctx.get("machine") or {}
    router_name = active_router(m)["name"]
    dial_val = tool["dial"] if "dial" in tool else dial_for(m, tool["rpm"])
    L = []
    L.append("(" + "=" * 68 + ")")
    L.append("( " + title)
    L.append("( " + i18n.t("gcode.header.units", lang, version=full_version(),
                          oscad=ctx.get("openscad_version", "?")))
    L.append("( SHAPE    : %s / %s  |  job: %s  |  run: %s" % (ctx.get("shape"), ctx.get("preset") or "-",
                                                             ctx.get("job") or "-", ctx.get("stamp") or "-"))
    L.append("(" + "=" * 68 + ")")
    L.append("( TOOL     : %s" % tool["name"])
    L.append("( " + i18n.t("gcode.header.dia", lang, dia=tool["dia"],
                          shank=float(tool.get("shank", 6.35))))
    L.append("( " + i18n.t("gcode.header.rpm", lang, rpm=tool["rpm"],
                          router=router_name, dial=dial_val))
    L.append("( " + i18n.t("gcode.header.feeds", lang, feed=tool["feed"],
                          plunge=tool["plunge"], ramp=tool["ramp"]))
    L.append("( ZERO     : %s" % ctx["zero"])
    b = ctx["blank"]
    stock_key = "gcode.header.stock_whole" if ctx.get("whole_blank") else "gcode.header.stock"
    L.append("( " + i18n.t(stock_key, lang, x=b.size_x, y=b.size_y, t=b.thick))
    L.append("( WOOD     : %s" % ctx.get("material", "-"))
    L.append("( " + i18n.t("gcode.header.control", lang, controller=m.get("controller", "Redline RTS-2"),
                          name=m.get("name", ""),
                          fx=m.get("field", [0, 0])[0], fy=m.get("field", [0, 0])[1]))
    L.append("(" + "=" * 68 + ")")
    L.append("G21 G17 G90")
    L.append("G54")
    L.append("G0 Z" + _fnum(ctx["z_safe"]))
    L.append("( MSG: " + i18n.t("gcode.header.spindle_msg", lang, router=router_name,
                               dial=dial_val, rpm=tool["rpm"]) + " )")
    L.append("M5")
    L += spindle_start(tool["rpm"], lang)
    L.append("G0 Z" + _fnum(ctx["z_safe"]))
    return L


def _fnum(v):
    from ..cam.gcode import fnum
    return fnum(v)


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
