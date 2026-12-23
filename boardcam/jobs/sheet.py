# -*- coding: utf-8 -*-
"""Several saved jobs on one blank: request -> parts -> places -> one set of programs.

Every part keeps the pockets, engravings, tools and options of its job and is planned and
checked by the same code as a single job, with its geometry already turned and its real
place on the blank. Operations of one kind with one bit go into one file; all through cuts
are last, so the blank stays whole while everything else is cut. The written programs are
then checked against the outlines of the neighbours (verify/sheet.py)."""

import copy
import math
import os
import re
import tempfile
import time
import unicodedata

import numpy as np
import shapely
from shapely import affinity

from .. import full_version, i18n, paths
from ..cam import sheet_nest
from ..cam.gcode import GCode
from ..design import transform
from ..design.model import Blank, Design, Message, Outline
from ..geometry.region import Region
from ..post import redline
from ..preview.topview import topview_svg
from ..scad.stl import load_stl, save_stl
from ..selection import rules
from ..verify import lint
from ..verify import sheet as sheet_check
from ..verify.heightmap import HeightMap, grid_for_blank, verify_run
from ..verify.report import Report
from . import jobfile
from . import run as runmod
from .jobsheet import job_sheet

GAP_MARGIN = 1.0             # wood left between two cuts that run side by side, mm
CLEARANCE_TOL = 0.1          # how much of it the check of the finished programs may miss, mm
MAX_PARTS = 99
KINDS = ("rough", "finish", "rest", "clear", "engrave", "groove", "roundover", "profile")   # order of the files
OWN_OPTIONS = ("count", "gap", "keepouts", "keepout_profile", "programs")     # the sheet has its own, the job's are not used

_NAME = re.compile(r"[\w\-][\w.\-]{0,63}")


class SheetError(ValueError):
    """The sheet is refused: i18n key and parameters."""

    def __init__(self, code, **params):
        self.code, self.params = code, params
        super().__init__(i18n.t(code, i18n.DEFAULT_LANG, **params))


def validate(body):
    """Request of the UI -> {name, parts: [(job, count)], blank, gap, rotate, programs, keepouts}."""
    def number(v, lo, hi):
        return not isinstance(v, bool) and isinstance(v, (int, float)) and lo <= v <= hi

    def bad(why):
        raise SheetError("errors.sheet.bad", why=why)
    if not isinstance(body, dict):
        bad("object")
    name = body.get("name") or "sheet"
    name = unicodedata.normalize("NFC", name) if isinstance(name, str) else ""
    if not _NAME.fullmatch(name):
        bad("name")
    parts = body.get("parts")
    if not isinstance(parts, list):
        bad("parts")
    if not parts:
        raise SheetError("errors.sheet.empty")
    counts = {}
    for p in parts:
        if not isinstance(p, dict) or not isinstance(p.get("job"), str):
            bad("parts")
        n = p.get("count", 1)
        if not number(n, 1, MAX_PARTS) or n != int(n):
            bad("count")
        counts[p["job"]] = counts.get(p["job"], 0) + int(n)
    if sum(counts.values()) > MAX_PARTS:
        bad("count")
    blank = body.get("blank")
    if not isinstance(blank, list) or len(blank) != 3 or not all(number(v, 1.0, 5000.0) for v in blank):
        bad("blank")
    gap = body.get("gap", 0.0)
    if not number(gap, 0.0, 500.0):
        bad("gap")
    rotate, programs = body.get("rotate", True), body.get("programs", "separate")
    if not isinstance(rotate, bool):
        bad("rotate")
    if programs not in ("separate", "single"):
        bad("programs")
    keepouts = body.get("keepouts") or []
    jobfile._validate_keepouts(keepouts)
    return {"name": name, "parts": list(counts.items()), "blank": [float(v) for v in blank], "gap": float(gap),
            "rotate": rotate, "programs": programs, "keepouts": keepouts}


class Piece(object):
    """One part on the blank: turned by angle about its origin, which stands at (dx, dy) from the centre of the blank."""

    def __init__(self, n, job, angle, dx, dy):
        self.n, self.job, self.angle, self.dx, self.dy = n, job, angle, dx, dy


class Part(object):
    def __init__(self, job, design, stl, plan):
        self.job, self.design, self.stl, self.plan = job, design, stl, plan
        self.polygon = shapely.Polygon(design.outline.ring(plan.cfg.sag_finish))


class Sheet(object):
    """parts - {job name: Part}, pieces - [Piece], left - names of the jobs whose pieces did not fit."""

    def __init__(self, request, blank, parts, gap, border):
        self.request, self.blank, self.parts, self.gap, self.border = request, blank, parts, gap, border
        self.pieces, self.left = [], []

    def groups(self):
        """[(job, angle, [Piece])]: pieces that share the geometry, the plan and the checks."""
        out = {}
        for p in self.pieces:
            out.setdefault((p.job, p.angle), []).append(p)
        return [(job, angle, pieces) for (job, angle), pieces in out.items()]

    def outline(self, piece):
        """Finished outline of the piece in machine coordinates, straight from the drawing of the job."""
        ox, oy = runmod.machine_offset(self.blank)
        return affinity.translate(affinity.rotate(self.parts[piece.job].polygon, piece.angle, origin=(0.0, 0.0)),
                                  piece.dx + ox, piece.dy + oy)

    @property
    def used(self):
        """Share of the blank covered by the parts, %."""
        area = sum(self.parts[p.job].polygon.area for p in self.pieces)
        return 100.0 * area / (self.blank.size_x * self.blank.size_y)

    def to_dict(self):
        def ring(r):
            return [[round(x, 2), round(y, 2)] for x, y in r.coords]
        ox, oy = runmod.machine_offset(self.blank)
        placed = []
        for p in self.pieces:
            pockets = [shapely.Polygon(r.outer, r.holes) for k in self.parts[p.job].design.pockets for r in k.regions]
            pockets = [affinity.translate(affinity.rotate(q, p.angle, origin=(0.0, 0.0)), p.dx + ox, p.dy + oy).simplify(0.1)
                       for q in pockets]
            placed.append({"n": p.n, "job": p.job, "angle": p.angle, "x": round(p.dx + ox, 3), "y": round(p.dy + oy, 3),
                           "outline": ring(self.outline(p).simplify(0.1).exterior),
                           "pockets": [[ring(r) for r in [q.exterior] + list(q.interiors)] for q in pockets]})
        return {"placed": placed, "left": self.left, "total": len(self.pieces) + len(self.left), "used": round(self.used, 1),
                "blank": [self.blank.size_x, self.blank.size_y, self.blank.thick],
                "gap": round(self.gap, 2), "border": round(self.border, 2)}


def _refuse_plan(name, plan, lang):
    raise SheetError("errors.sheet.plan", job=name, text="; ".join(m.resolved(lang) for m in plan.refusals))


def _reach(design, plan):
    """How far beyond the finished outline the bits of this part cut, mm."""
    edge = shapely.LinearRing(design.outline.ring(plan.cfg.sag_finish))

    def past(tool, lines):
        return max(tool["dia"] / 2.0 - shapely.LinearRing(r).distance(edge) for r in lines)
    out = [plan.tools["profile"]["dia"]]
    if plan.tools.get("engrave"):
        out.append(past(plan.tools["engrave"], [r for e in design.engravings for reg in e.regions for r in reg.rings()]))
    if design.grooves:
        out.append(past(plan.tools["groove"], [g.centerline(plan.cfg.sag_finish) for g in design.grooves]))
    if plan.roundover_scope in ("outer", "all"):
        out.append(plan.tools["roundover"]["dia"] / 2.0)
    if plan.roundover_scope == "pockets":
        out.append(past(plan.tools["roundover"], [r for p in design.pockets for reg in p.regions for r in reg.rings()]))
    if plan.roundover_scope == "holes" and design.holes:
        out += [h.dia / 2.0 + plan.tools["roundover"]["dia"] / 2.0 - edge.distance(shapely.Point(h.center)) for h in design.holes]
    return max(out)


def _same(parts, code, value, text):
    """Refusal unless value(part) is the same for all parts."""
    if len({value(p) for p in parts.values()}) > 1:
        raise SheetError(code, list=", ".join("%s - %s" % (name, text(p)) for name, p in parts.items()))


def prepare(request, jobs, root, lib, lang=None, openscad=None, want_stl=False, art_dir=None):
    """Loads the jobs (jobs - dirs.JobDirs) and refuses those that cannot share a blank. -> Sheet without places."""
    bx, by, bz = request["blank"]
    fx, fy = (float(v) for v in lib.machine.get("field", [812.0, 812.0]))
    side = float(lib.machine.get("max_blank", 1e9))
    if bx > min(fx, side) or by > fy:
        raise SheetError("selection.blank_field", bx=bx, by=by, fx=min(fx, side), fy=fy)
    parts = {}
    for name, _ in request["parts"]:
        job = jobs.load(name)
        job["options"] = {k: v for k, v in job["options"].items() if k not in OWN_OPTIONS}
        design, stl = runmod.design_for_job(job, root, lib, openscad, want_stl=want_stl, art_dir=art_dir)
        if any(e.inlay for e in design.engravings):
            raise SheetError("errors.sheet.inlay", job=name)
        # the largest blank of the machine: whether the part fits the real one is decided by the placement
        whole = Blank(min(fx, side), fy, design.thick, "corner")
        plan = _plan(job, design, whole, 0, lib, lang)
        if plan.profile.get("mode") == "flip":
            raise SheetError("errors.sheet.flip", job=name)
        if not plan.ok:
            _refuse_plan(name, plan, lang)
        parts[name] = Part(job, design, stl, plan)
    _same(parts, "errors.sheet.thick", lambda p: round(p.design.thick, 3), lambda p: "%g mm" % p.design.thick)
    _same(parts, "errors.sheet.material", lambda p: p.plan.material["id"], lambda p: p.plan.material["id"])
    thick = next(iter(parts.values())).design.thick
    if abs(bz - thick) > 1e-3:
        raise SheetError("errors.sheet.blank_thick", blank=bz, part=thick)
    reach = max(_reach(p.design, p.plan) for p in parts.values())
    return Sheet(request, Blank(bx, by, thick, "corner"), parts, max(request["gap"], reach + GAP_MARGIN), reach)


def lay_out(sheet, pitch=2.0):
    """Finds the places; fills sheet.pieces and sheet.left."""
    b, req = sheet.blank, sheet.request
    zones = [shapely.make_valid(shapely.Polygon(rules._keepout_ring(k, b.size_x / 2.0, b.size_y / 2.0))) for k in req["keepouts"]]
    # rules.plan wants the axis of the bit one radius and 1 mm away from a clamp; the rest is for rounding of the arcs
    clear = sheet.border + 1.1
    wanted = [(name, sheet.parts[name].polygon) for name, n in req["parts"] for _ in range(n)]
    placed, sheet.left = sheet_nest.place(wanted, b.size_x, b.size_y, sheet.gap, sheet.border, req["rotate"],
                                          [(z, clear) for z in zones], pitch)
    sheet.pieces = [Piece(i + 1, *p) for i, p in enumerate(placed)]
    return sheet


def _plan(job, design, blank, angle, lib, lang, offsets=None, keepouts=()):
    options = dict(job["options"], keepouts=list(keepouts))
    return rules.plan(transform.on_blank(design, blank, angle), lib, job.get("material"), job.get("tools"), options,
                      lang=lang, offsets=offsets)


class _Group(object):
    """Pieces of one job with one turn: the design on the sheet, its plan and its toolpaths."""

    def __init__(self, sheet, job, angle, pieces, lib, lang):
        self.part, self.job, self.angle, self.pieces = sheet.parts[job], job, angle, pieces
        self.plan = _plan(self.part.job, self.part.design, sheet.blank, angle, lib, lang, [(p.dx, p.dy) for p in pieces],
                          sheet.request["keepouts"])
        if not self.plan.ok:
            _refuse_plan(job, self.plan, lang)
        self.design = self.plan.design
        self.plan.layout["marks"] = [sheet_check.part_mark(p.n, "%s, turned %d deg" % (p.job, p.angle)) for p in pieces]
        self.cut = None

    def verifier(self, tmp):
        """Height map check on a blank just large enough for the part; the model is turned like the part."""
        if not self.part.stl:
            return None
        stl = os.path.join(tmp, "part.stl")
        save_stl(stl, self.triangles())
        x0, y0, x1, y1 = self.design.outline.bbox()
        room = 2.0 * max(t["dia"] for t in self.plan.tools.values())
        local = Blank(2.0 * math.ceil(max(-x0, x1) + room), 2.0 * math.ceil(max(-y0, y1) + room), self.design.thick, "corner")

        def verify(rep, design, plan, pockets, files, res, lang=None):
            return verify_run(rep, transform.on_blank(design, local), plan, pockets, files, res, stl, lang)
        return verify

    def triangles(self, dx=0.0, dy=0.0):
        return transform.triangles(load_stl(self.part.stl), self.angle, dx, dy, self.part.design.source.get("shift") or (0.0, 0.0, 0.0))


def _sheet_design(sheet, groups):
    """All parts as one design, for the preview, the run page and the headers. Its outline is the box around the parts."""
    pockets, holes, grooves, engravings = [], [], [], []
    for g in groups:
        for p in g.pieces:
            for out, more in zip((pockets, holes, grooves, engravings), transform.features_at(g.design, p.dx, p.dy, "%d-" % p.n)):
                out.extend(more)
    ox, oy = runmod.machine_offset(sheet.blank)
    x0, y0, x1, y1 = shapely.union_all([sheet.outline(p) for p in sheet.pieces]).bounds
    box = Region([(x0 - ox, y0 - oy), (x1 - ox, y0 - oy), (x1 - ox, y1 - oy), (x0 - ox, y1 - oy)])
    versions = [g.part.design.source.get("openscad_version") for g in groups]          # a job from an STL has none
    source = {"openscad_version": next((v for v in versions if v), "?")}
    return Design("sheet", "sheet", sheet.blank, sheet.blank.thick, Outline("polygon", region=box), pockets, holes, grooves,
                  {}, [], source, engravings=engravings)


def _sheet_plan(sheet, design, groups, lib, lang):
    """One plan for the whole sheet: operations merged by kind and bit. -> (Plan, {id of the operation: [(group, number)]})"""
    first = groups[0].plan
    pl = rules.Plan(design, lib, first.material, copy.copy(first.cfg), lang)
    tabs = sorted({g.plan.cfg.tabs for g in groups})
    pl.cfg.tabs = "-".join(str(n) for n in tabs[:1] + tabs[1:][-1:])         # text of the job sheet: "3-5"
    pl.programs, pl.keepouts = sheet.request["programs"], first.keepouts
    pl.profile, pl.roughing = first.profile, first.roughing
    pl.layout = {"count": len(sheet.pieces), "max": len(sheet.pieces), "gap": round(sheet.gap, 3)}
    merged = []
    for number, kind in enumerate(KINDS, 1):
        by_tool = {}
        for g in groups:
            for i, op in enumerate(g.plan.ops):
                if op.kind == kind:
                    by_tool.setdefault(g.plan.tools[op.role]["id"], []).append((g, i))
        for k, (tid, sources) in enumerate(by_tool.items(), 1):
            g, i = sources[0]
            op, tool = g.plan.ops[i], g.plan.tools[g.plan.ops[i].role]
            role = kind if k == 1 else "%s_%d" % (kind, k)
            pl.tools[role], pl.reasons[role] = tool, g.plan.reasons.get(op.role, "")
            title = op.title if kind != "rough" else i18n.t(
                "selection.op_title.rough", lang, n=sum(len(s.plan.cam_pockets) * len(s.pieces) for s, _ in sources), name=tool["name"])
            pl.ops.append(rules.OpSpec(kind, "%02d_%s_%s.nc" % (number, kind, tid), role,
                                       "%02d %s" % (number, re.sub(r"^\d+\w*\s+", "", title)), side="top"))
            merged.append(sources)
    known = {op.kind for g in groups for op in g.plan.ops}
    if not known <= set(KINDS):
        raise ValueError("operations %s have no place in the programs of a sheet" % sorted(known - set(KINDS)))
    seen = set()
    for g in groups:
        for m in g.plan.notes:
            text = m.resolved(lang)
            if (g.job, text) not in seen:
                seen.add((g.job, text))
                pl.notes.append(Message(m.level, "sheet.part_note", params={"job": g.job, "text": text}))
    if pl.programs == "single":
        rules._join_programs(pl)
        if not pl.ok:
            _refuse_plan(sheet.request["name"], pl, lang)
    return pl, merged


def _joined(sources, tool, off, lang):
    """One program from the programs of several groups, joined the way copies of one part follow each other."""
    out = GCode(off)
    for g, i in sources:
        one = g.cut.files[i][1]
        if out.L:
            if out.L[-1] == "M30":
                out.L.pop()
            out.L += redline.spindle_start(tool["rpm"], lang)
        out.L += one.L
        out.moves += one.moves
        out.feeds += one.feeds
        out.cut_len += one.cut_len
    return out


def _check_neighbours(rep, sheet, tmp_dir, files, single, lang):
    """The written programs against the outlines of the parts."""
    names = list(dict.fromkeys(f[0] for f in files))
    programs = []
    for fn in names:
        tools = [f[2] for f in files if f[0] == fn]
        programs.append((os.path.join(tmp_dir, "nc", fn), tools[0]["dia"] / 2.0,
                         {t["num"]: t["dia"] / 2.0 for t in tools} if single else None))
    need = GAP_MARGIN - CLEARANCE_TOL
    result, strangers = sheet_check.check(programs, {p.n: sheet.outline(p) for p in sheet.pieces}, sheet.blank.thick)
    rep.section(i18n.t("report.section.sheet_check", lang))
    for r in result:
        good = r.ok(need)
        status = "OK" if good else i18n.t("report.status.violation", lang)
        rep.line(i18n.t("report.sheet.alone" if r.other is None else "report.sheet.neighbour", lang, n=r.n, other=r.other,
                        clear=r.clearance, need=need, own=r.own, status=status))
        rep.ok = rep.ok and good
    if strangers:
        rep.fail(i18n.t("report.sheet.strangers", lang, list=", ".join("?" if n is None else "#%d" % n for n in strangers)))


def _stitch(sheet, maps, pitch):
    """Height maps of the groups -> one map of the sheet for the 3D view."""
    x0, y0, nx, ny = grid_for_blank(sheet.blank, pitch)
    z = np.zeros((ny, nx), np.float32)
    cx, cy = x0 + (np.arange(nx) + 0.5) * pitch, y0 + (np.arange(ny) + 0.5) * pitch
    for pieces, hm in maps:
        part = np.frombuffer(hm.z, np.float32).reshape(hm.ny, hm.nx)
        for p in pieces:
            i = np.floor((cx - p.dx - hm.x0) / pitch).astype(int)
            j = np.floor((cy - p.dy - hm.y0) / pitch).astype(int)
            ok_i, ok_j = np.nonzero((i >= 0) & (i < hm.nx))[0], np.nonzero((j >= 0) & (j < hm.ny))[0]
            at = np.ix_(ok_j, ok_i)
            z[at] = np.minimum(z[at], part[np.ix_(j[ok_j], i[ok_i])])
    out = HeightMap(x0, y0, nx, ny, pitch, 0.0)
    out.z = type(out.z)("f", z.tobytes())
    return out


def generate(sheet, lib, run_dir, stamp=None, lang=None):
    """Programs, checks and the run directory for a sheet with places. -> RunResult.

    The places are taken as they are: a bad layout gives a run with a bad verdict."""
    t_start = time.time()
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    name, off = sheet.request["name"], runmod.machine_offset(sheet.blank)
    groups = [_Group(sheet, job, angle, pieces, lib, lang) for job, angle, pieces in sheet.groups()]
    design = _sheet_design(sheet, groups)
    plan, merged = _sheet_plan(sheet, design, groups, lib, lang)
    ctx = runmod.run_context(design, plan, lib, name, stamp, lang)
    rep, res = Report(lang=lang), runmod.RunResult()
    res.stamp = stamp
    lint.selftest(sheet.blank, design.thick, plan.cfg.profile_extra, plan.cfg.z_retract)

    rep.section(i18n.t("report.section.sheet", lang, version=full_version(), osc=ctx["openscad_version"]))
    zero = i18n.t("report.product.zero_corner", lang)
    rep.line(i18n.t("report.product.blank", lang, x=sheet.blank.size_x, y=sheet.blank.size_y, z=sheet.blank.thick, zero=zero))
    rep.line(i18n.t("report.product.material", lang, material=ctx["material"], scale=float(plan.material.get("feed_scale", 1.0))))
    rep.line(i18n.t("report.sheet.layout", lang, n=len(sheet.pieces), used=sheet.used, gap=sheet.gap, border=sheet.border))
    where = []
    tabs = {(g.job, g.angle): g.plan.cfg.tabs for g in groups}
    for p in sheet.pieces:
        x0, y0, x1, y1 = sheet.outline(p).bounds
        where.append(dict(n=p.n, job=p.job, angle=p.angle, x0=x0, y0=y0, x1=x1, y1=y1, tabs=tabs[p.job, p.angle]))
        rep.line(i18n.t("report.sheet.part", lang, **where[-1]))

    maps, models = [], []
    with tempfile.TemporaryDirectory(prefix="boardcam_sheet_") as tmp:
        for g in groups:
            g.cut = runmod.cut_operations(g.design, g.plan, off, lang)
            rep.section(i18n.t("report.section.sheet_part", lang, list=", ".join("#%d" % p.n for p in g.pieces), job=g.job, angle=g.angle))
            runmod.describe(rep, g.design, g.plan, {"job": g.job}, lang=lang)
            res.heightmap = None
            runmod.check_part(rep, g.design, g.plan, g.cut, res, g.verifier(tmp), lang)
            if res.heightmap is not None:
                maps.append((g.pieces, res.heightmap))
                models += [g.triangles(p.dx, p.dy) for p in g.pieces]
    res.heightmap = _stitch(sheet, maps, plan.cfg.heightmap_pitch) if maps else None

    files = []
    for op, sources in zip(plan.ops, merged):
        tool = plan.tools[op.role]
        files.append((op.filename, _joined(sources, tool, off, lang), tool, op.title, "top"))
    tmp_dir = runmod.open_run(run_dir)
    steps = runmod.write_programs(rep, res, tmp_dir, files, design, plan, lib, ctx, lang)
    _check_neighbours(rep, sheet, tmp_dir, files, plan.programs == "single", lang)

    paths = []
    for g in groups:
        g.cut.profiles = g.cut.profiles[:1]
        lines = runmod.cut_paths(g.plan, g.design, g.cut)
        paths += [(role, [(q[0] + p.dx, q[1] + p.dy) for q in line]) for p in g.pieces for role, line in lines]
    outlines = [("#%d %s" % (p.n, p.job), [(x - off[0], y - off[1]) for x, y in sheet.outline(p).exterior.coords])
                for p in sheet.pieces]
    preview = topview_svg(design, [pk for pk, _ in rules.cam_pockets_for(design)], paths, title=name, lang=lang,
                          keepouts=plan.keepouts, parts=outlines)
    if models:
        save_stl(os.path.join(tmp_dir, "model.stl"), np.concatenate(models))
    request = dict(sheet.request, parts=[{"job": j, "count": n} for j, n in sheet.request["parts"]])
    meta = {"job": name, "design": design.to_dict(), "plan": plan.to_dict(),
            "sheet": {"request": request, "gap": round(sheet.gap, 3), "border": round(sheet.border, 3), "used": round(sheet.used, 1),
                      "parts": where, "jobs": {n: p.job for n, p in sheet.parts.items()}}}
    return runmod.close_run(rep, res, tmp_dir, run_dir, job_sheet(design, plan, steps, rep.verdict, ctx, lang=lang, parts=where),
                            preview, meta, t_start)


def run_sheet(request, jobs, root, lib, out_root=None, openscad=None, stamp=None, lang=None, art_dir=None):
    """-> (Sheet, RunResult); RunResult is None when not everything fits on the blank."""
    sheet = lay_out(prepare(request, jobs, root, lib, lang, openscad, want_stl=True, art_dir=art_dir))
    if sheet.left:
        return sheet, None
    job_dir = os.path.join(out_root or paths.out_dir(root), request["name"])
    stamp = stamp or runmod.free_stamp(job_dir)
    return sheet, generate(sheet, lib, os.path.join(job_dir, stamp), stamp, lang)


def listed(names):
    """["a", "a", "b"] -> "a x 2, b"."""
    return ", ".join(n if names.count(n) == 1 else "%s x %d" % (n, names.count(n)) for n in dict.fromkeys(names))
