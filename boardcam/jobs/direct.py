# -*- coding: utf-8 -*-
"""Runs without a job: relief from a photo and surfacing.

The server makes the programs and checks them; save() writes them to out/<kind>/<stamp>/ the way the run of
a job is written, so the Runs tab lists them. It changes no program and adds no check: the verdict is bad
exactly when there are errors. `kind` in design.json tells such a run from the run of a job of the same name."""

import os
import re

from .. import full_version, i18n
from ..cam import motion
from ..design.model import Blank
from ..library.store import dial_for
from ..verify.report import Report
from . import run as runmod

MAX_LISTED = 20      # errors written out in the report: a program outside the blank has one for every move


class Program(object):
    """One .nc file: its operation, the bit as the postprocessor got it, the toolpath and the finished text."""

    def __init__(self, role, tool, title, gcode, text):
        self.role, self.tool, self.title, self.gcode, self.text = role, tool, title, gcode, text
        self.minutes = None              # set by save()


def save(kind, out_root, stamp, blank, facts, programs, picture, machine, errors, warnings, t_start, stl=None, lang=None):
    """-> RunResult. facts - lines of the report about the work, picture - SVG text or PNG bytes, stl - bytes."""
    rep, res = Report(lang=lang), runmod.RunResult()
    res.stamp = stamp
    run_dir = os.path.join(out_root, kind, stamp)
    axes = motion.Machine(machine)
    tools, ops = {}, []

    rep.section(i18n.t("runs.report." + kind, lang, version=full_version()))
    for line in facts:
        rep.line(line)
    rep.section(i18n.t("report.section.tools", lang))
    for p in programs:
        tool = dict(p.tool)
        tool.setdefault("dial", dial_for(machine, tool["rpm"]))
        tools[p.role] = tool
        rep.line(i18n.t("report.tools.line", lang, role=p.role, id=tool["id"], dia=float(tool["dia"]), corner="",
                        rpm=int(tool["rpm"]), dial=tool["dial"], feed=tool["feed"]))

    tmp_dir = runmod.open_run(run_dir)
    rep.section(i18n.t("report.section.files", lang))
    total = air = 0.0
    for n, p in enumerate(programs, 1):
        fn = "%02d_%s_%s.nc" % (n, p.role, re.sub(r"[^A-Za-z0-9_.\-]+", "_", p.tool["id"]))
        with open(os.path.join(tmp_dir, "nc", fn), "w", encoding="utf-8") as f:
            f.write(p.text)
        p.minutes, in_air = runmod.program_time(p.gcode, axes)
        total += p.minutes
        air += in_air
        size = len(p.text.encode("utf-8"))
        rep.line(i18n.t("report.files.line", lang, fn=fn, n=p.text.count("\n"), kb=size / 1024.0,
                        path=p.gcode.cut_len / 1000.0, mins=p.minutes))
        res.files.append({"name": fn, "size": size, "minutes": int(round(p.minutes)), "role": p.tool["id"]})
        ops.append({"kind": p.role, "filename": fn, "role": p.role, "title": p.title, "side": "top"})
    rep.line(i18n.t("report.files.total", lang, total=total))
    rep.line(i18n.t("report.time.line", lang, accel=axes.accel_xy, air=air, part=100.0 * air / max(total, 1e-9)))

    rep.section(i18n.t("runs.report.checks", lang))
    for m in errors[:MAX_LISTED]:
        rep.fail(i18n.t(m["code"], lang, **m["params"]))
    if len(errors) > MAX_LISTED:
        rep.fail(i18n.t("runs.report.more", lang, n=len(errors) - MAX_LISTED))
    if not errors:
        rep.line(i18n.t("runs.report.clean", lang))
    for m in warnings:
        rep.warn(i18n.t(m["code"], lang, **m["params"]))

    if stl is not None:
        with open(os.path.join(tmp_dir, "model.stl"), "wb") as f:
            f.write(stl)
    size = Blank(blank.size_x, blank.size_y, blank.thick, blank.origin)
    meta = {"job": kind, "kind": kind, "design": {"shape": kind, "source": {"preset": None}, "blank": size.to_dict()},
            "plan": {"tools": tools, "ops": ops}}
    return runmod.close_run(rep, res, tmp_dir, run_dir, None, picture, meta, t_start)
