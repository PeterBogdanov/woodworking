# -*- coding: utf-8 -*-
"""Beam moves -> program for the RTS-2 with the spindle type "PWM (Laser/Spindle)".

Rules of the controller (docs.realtimecnc.com/laser): M3 switches the laser on at the current S, S on a G1 line
works from the start of that move, motion does not wait for the laser. There is no Z, no tool change and no pause
for spin-up here: the focus is set by hand, and in PWM mode there is nothing to spin up.
"""

from .. import i18n
from ..cam.gcode import fnum
from ..post.redline import _banner, dialect_line


def one_line(text, limit=80):
    """User text for a comment: a line break in it would become a command."""
    return " ".join(str(text).split())[:limit]


def body_lines(moves):
    out, power, feed = [], None, None
    for _, _, x, y, s, f in moves:
        if f is None:
            out += ["S0", "G0 X%s Y%s" % (fnum(x), fnum(y))]
            power = None
            continue
        line = "G1 X%s Y%s" % (fnum(x), fnum(y))
        if s != power:
            line += " S%d" % s
            power = s
        if f != feed:
            line += " F%s" % fnum(f)
            feed = f
        out.append(line)
    return out


def render(title, moves, ctx, lang=None):
    """ctx: blank, machine, stamp, material (as in post.redline), mode (record of data/laser.json), module,
    s_aim, facts (ready lines without user text)."""
    t = lambda key, **kw: i18n.t("laser.nc." + key, lang, **kw)     # noqa: E731
    mode = one_line(ctx["mode"].get("title_" + str(lang)) or ctx["mode"]["title"])
    tool = ["( TOOL     : %s" % one_line(ctx["module"]["name"]), "( " + t("mode", mode=mode)]
    tool += ["( " + x for x in ctx["facts"]]
    tool += ["( " + t("focus"), "( " + t("aim", s=ctx["s_aim"]), "( " + t("danger")]
    banner = dict(ctx, zero=t("zero"), shape="laser", preset=None, job="laser", whole_blank=True, openscad_version="-",
                  material=one_line(ctx.get("material") or "-"))
    head = _banner(one_line(title, 120), tool, banner, lang)
    head += ["G21 G17 G90", "G54", "M0 (" + t("check", mode=mode) + ")", "M3 S0"]
    lines = head + body_lines(moves) + ["S0", "M5", "M30"]
    return "\n".join(dialect_line(x) for x in "\n".join(lines).split("\n")) + "\n"
