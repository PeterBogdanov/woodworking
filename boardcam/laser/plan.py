# -*- coding: utf-8 -*-
"""Request of POST /api/laser -> program, check, picture and, unless it is a preview, a run in out/laser/<stamp>/."""

import os
import re
import time

import numpy as np
import shapely
import shapely.affinity

from .. import full_version, i18n, paths
from ..cam import motion
from ..design import artwork
from ..design.model import Blank
from ..jobs import jobfile
from ..jobs import run as runmod
from ..relief import keepout
from ..verify.report import Report
from . import lint, program, toolpath
from .library import OPS, LaserError, by_id, is_num, load, mode_kerf
from .preview import picture

KEYS = {"preview", "op", "blank", "source", "mode", "power", "speed", "passes", "preset", "kerf", "bridges", "fill",
        "grid", "keepouts", "material"}
SAFE = re.compile(r"[A-Za-z0-9_.\-]{1,80}\Z")
MIN_SPEED = 10.0
MAX_CELLS = 10              # columns or rows of the test grid


def describe(dirs, machine):
    """Answer of GET /api/laser: data/laser.json, the spot-based kerf of every mode and the limits of the fields."""
    doc = load(*dirs)
    modes = [dict(m, kerf=mode_kerf(m)[0], kerf_measured=mode_kerf(m)[1]) for m in doc["modes"]]
    axes = motion.Machine(machine)
    return dict(doc, modes=modes, ops=list(OPS),
                limits={"blank": _field(machine), "speed": [MIN_SPEED, axes.rapid_xy], "power": [1, 100], "passes": [1, 50],
                        "kerf": [0, 2], "step": [0.05, 5], "cells": MAX_CELLS})


def _field(machine):
    top = float(machine.get("max_blank", 1e9))
    return [min(float(v), top) for v in machine["field"]]


# ------------------------------------------------------------- reading the request ---

def _num(d, key, lo, hi, default=None, name=None, whole=False):
    v = d.get(key)
    if v is None and default is not None:
        return default
    if not is_num(v) or not lo <= v <= hi or (whole and int(v) != v):
        raise LaserError("errors.laser.value", {"k": name or key, "lo": lo, "hi": hi})
    return int(v) if whole else float(v)


def _dict(d, key):
    v = d.get(key)
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise LaserError("errors.laser.type", {"k": key})
    return v


class Request(object):
    """Checked fields of the request with the preset filled in."""

    def __init__(self, body, doc, machine):
        if not isinstance(body, dict):
            raise LaserError("errors.laser.type", {"k": "{}"})
        extra = sorted(set(body) - KEYS)
        if extra:
            raise LaserError("errors.laser.unknown_key", {"k": ", ".join(extra)[:80]})
        self.op = body.get("op")
        if self.op not in OPS:
            raise LaserError("errors.laser.op", {"list": ", ".join(OPS)})
        if not isinstance(body.get("preview", False), bool):
            raise LaserError("errors.laser.type", {"k": "preview"})
        self.preview = body.get("preview", False)
        size = body.get("blank")
        if not isinstance(size, list) or len(size) != 3:
            raise LaserError("errors.laser.type", {"k": "blank"})
        b, (fx, fy) = dict(zip("xyz", size)), _field(machine)
        self.width = _num(b, "x", 1.0, fx, name="blank X")
        self.height = _num(b, "y", 1.0, fy, name="blank Y")
        self.thick = _num(b, "z", 0.1, 200.0, name="blank Z")
        self.source = _dict(body, "source")
        self.x = _num(self.source, "x", -2000.0, 2000.0, self.width / 2.0, "source.x")
        self.y = _num(self.source, "y", -2000.0, 2000.0, self.height / 2.0, "source.y")
        self.angle = _num(self.source, "angle", -360.0, 360.0, 0.0, "source.angle")

        self.preset = None
        if body.get("preset") is not None:
            self.preset = by_id(doc["presets"], body["preset"])
            if self.preset is None:
                raise LaserError("errors.laser.preset", {"id": str(body["preset"])[:80]})
            if self.preset["op"] != self.op:
                raise LaserError("errors.laser.preset_op", {"id": self.preset["id"], "op": self.preset["op"]})
        base = self.preset or {}
        self.mode = by_id(doc["modes"], body.get("mode") or base.get("mode"))
        if self.mode is None:
            raise LaserError("errors.laser.mode", {"list": ", ".join(m["id"] for m in doc["modes"])})
        self.max_speed = motion.Machine(machine).rapid_xy
        self.passes = _num(body, "passes", 1, 50, base.get("passes", 1), whole=True)
        self.power = self.speed = None
        if self.op != "grid":
            self.power = _num(body, "power", 1.0, 100.0, base.get("power"))
            self.speed = _num(body, "speed", MIN_SPEED, self.max_speed, base.get("speed"))
        # a preset stays a preset only while nothing of it is changed
        self.as_preset = bool(self.preset) and all(
            base[k] == v for k, v in (("mode", self.mode["id"]), ("power", self.power), ("speed", self.speed), ("passes", self.passes)))

        kerf, self.kerf_known = mode_kerf(self.mode)
        self.kerf_known = self.kerf_known or body.get("kerf") is not None
        self.kerf = _num(body, "kerf", 0.0, 2.0, kerf)
        br = _dict(body, "bridges")
        self.bridges = None
        if br.get("count"):
            self.bridges = (_num(br, "count", 0, 50, name="bridges.count", whole=True),
                            _num(br, "length", 0.2, 20.0, name="bridges.length"))
        fl = _dict(body, "fill")
        self.step = _num(fl, "step", 0.05, 5.0, min(self.mode["spot"]), "fill.step")
        self.hatch = _num(fl, "angle", 0, 90, 0, "fill.angle", whole=True)
        if self.hatch not in (0, 90):
            raise LaserError("errors.laser.angle")
        self.grid = self._grid(_dict(body, "grid")) if self.op == "grid" else None
        material = body.get("material")
        if material is not None and not isinstance(material, str):
            raise LaserError("errors.laser.type", {"k": "material"})
        self.material = program.one_line(material or "")
        raw = body.get("keepouts") or []
        try:
            jobfile._validate_keepouts(raw)
        except jobfile.JobError as e:
            raise LaserError(e.code, e.params)
        self.zones = keepout.normalize(raw)

    def _grid(self, g):
        def values(key, lo, hi):
            v = g.get(key)
            if not isinstance(v, list) or not 1 <= len(v) <= MAX_CELLS:
                raise LaserError("errors.laser.grid_list", {"k": "grid." + key, "max": MAX_CELLS})
            return sorted({round(_num({"v": x}, "v", lo, hi, name="grid." + key), 1) for x in v})
        powers, speeds = values("powers", 1.0, 100.0), values("speeds", MIN_SPEED, self.max_speed)
        squares = g.get("squares", ["fill"])
        if not isinstance(squares, list) or not squares or not set(map(str, squares)) <= {"fill", "cut"}:
            raise LaserError("errors.laser.type", {"k": "grid.squares"})
        label = g.get("label")
        if label is None or label is True:
            label = {}
        if label is not False:
            if not isinstance(label, dict):
                raise LaserError("errors.laser.type", {"k": "grid.label"})
            label = (_num(label, "power", 1.0, 100.0, powers[len(powers) // 2], "grid.label.power"),
                     _num(label, "speed", MIN_SPEED, self.max_speed, speeds[len(speeds) // 2], "grid.label.speed"))
        layout = toolpath.Grid(powers, speeds, _num(g, "cell", 5.0, 50.0, 10.0, "grid.cell"),
                               _num(g, "gap", 1.0, 50.0, 5.0, "grid.gap"), label is not False)
        return {"layout": layout, "squares": squares, "label": label}


def _move(geom, req, height=None):
    """Drawing with its centre at source.x, source.y; height in mm or None = as drawn."""
    x0, y0, x1, y1 = geom.bounds
    k = height / (y1 - y0) if height and y1 > y0 else 1.0
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    geom = shapely.affinity.affine_transform(geom, [k, 0, 0, k, -k * cx, -k * cy])
    geom = shapely.affinity.rotate(geom, req.angle, origin=(0, 0))
    return shapely.affinity.translate(geom, req.x, req.y)


def _polygons(regions):
    return shapely.union_all([shapely.make_valid(shapely.Polygon(r.outer, r.holes)) for r in regions])


def geometry(req, root, art_dir, lang=None):
    """Source of the request -> (area or closed lines in blank coordinates, name, notes)."""
    from ..scad.runner import OpenScadError
    src, kind = req.source, req.source.get("kind")
    try:
        if kind == "text":
            text, font = src.get("text"), src.get("font")
            if not isinstance(text, str) or not text.strip() or len(text) > 200:
                raise LaserError("errors.laser.type", {"k": "source.text"})
            if font is not None and (not isinstance(font, str) or len(font) > 120):
                raise LaserError("errors.laser.type", {"k": "source.font"})
            from ..scad.text import text_regions
            size = _num(src, "size", 1.0, 500.0, name="source.size")
            regions, _family = text_regions(text, size, os.path.join(paths.out_dir(root), ".cache"), font, req.angle, lang=lang)
            if not regions:
                raise LaserError("errors.laser.empty")
            return shapely.affinity.translate(_polygons(regions), req.x, req.y), program.one_line(text, 40), []
        if kind == "art":
            name = src.get("file")
            if not isinstance(name, str) or not jobfile._ART.match(name):
                raise LaserError("errors.laser.type", {"k": "source.file"})
            size = _num(src, "size", 1.0, 2000.0, name="source.size") if src.get("size") is not None else None
            geom, notes = _drawing(os.path.join(art_dir, name), req.op)
            return _move(geom, req, size), name, [{"code": c, "params": dict(p, name=name)} for c, p in notes]
        if kind == "shape":
            shape, preset, params = src.get("shape"), src.get("preset") or None, _dict(src, "params")
            if not isinstance(shape, str) or not SAFE.match(shape) or not os.path.isfile(paths.shape_file(root, shape)):
                raise LaserError("errors.laser.shape", {"name": str(shape)[:80]})
            if preset is not None and not isinstance(preset, str):
                raise LaserError("errors.laser.type", {"k": "source.preset"})
            design, _res = runmod.build_design(root, shape, preset, {k: v for k, v in params.items() if SAFE.match(k)}, want_stl=False)
            out = design.outline
            area = _polygons([out.region]) if out.kind == "polygon" else shapely.Polygon(out.ring(0.02))
            area = shapely.affinity.rotate(area, req.angle, origin=(0, 0))
            return shapely.affinity.translate(area, req.x, req.y), shape, []
    except OpenScadError as e:
        raise LaserError("errors.laser.openscad", {"err": str(e)[:300]})
    raise LaserError("errors.laser.source")


def _drawing(path, op):
    """A fill takes the dark areas. A cut and a line take the drawn lines, so that a contour is not a thin ring."""
    if op == "fill":
        return artwork.load(path)
    try:
        with open(path, "rb") as f:
            rings, notes = artwork.contours(f.read(), os.path.basename(path))
    except OSError:
        raise artwork.ArtworkError("errors.art.missing", {"name": os.path.basename(path)})
    if op == "line":
        return shapely.multilinestrings([shapely.linearrings(r) for r in rings]), notes
    area = artwork._polygonal(artwork.fill(rings, True))
    if area.is_empty:
        raise LaserError("errors.laser.empty")
    return area, notes


# ---------------------------------------------------------------- building the program ---

def _s(power, doc):
    return max(1, min(doc["s_max"], int(round(power / 100.0 * doc["s_max"]))))


def beam_path(req, geom, doc, accel):
    """-> (Beam, warnings, longest overscan)."""
    beam, warnings, over = toolpath.Beam(), [], 0.0
    warn = lambda key, **p: warnings.append({"code": "laser.warn." + key, "params": p})      # noqa: E731
    if req.op == "grid":
        g, layout = req.grid, req.grid["layout"]
        ox, oy = req.x - layout.width / 2.0, req.y - layout.height / 2.0
        if g["label"]:
            toolpath.strokes(beam, layout.label_lines(ox, oy), _s(g["label"][0], doc), g["label"][1])
        for power, speed, square in layout.cells(ox, oy):
            if "fill" in g["squares"]:
                run = toolpath.overscan(speed, accel)
                over = max(over, run)
                toolpath.fill(beam, square, _s(power, doc), speed, req.step, req.hatch, run)
            if "cut" in g["squares"]:
                toolpath.contours(beam, toolpath.rings_of(square), _s(power, doc), speed, req.passes)
        return beam, warnings, over
    s = _s(req.power, doc)
    if req.op == "fill":
        over = toolpath.overscan(req.speed, accel)
        for _ in range(req.passes):
            toolpath.fill(beam, geom, s, req.speed, req.step, req.hatch, over)
    elif req.op == "line":
        toolpath.contours(beam, toolpath.rings_of(geom), s, req.speed, req.passes, kind="line")
    else:
        parts, lost, close = toolpath.offset_kerf(geom, req.kerf)
        rings = [r for p in parts for r in toolpath.rings_of(p)]
        without = toolpath.contours(beam, rings, s, req.speed, req.passes, req.bridges)
        if lost:
            warn("holes_lost", n=lost, kerf=req.kerf)
        if close:
            warn("parts_close", kerf=req.kerf)
        if without:
            warn("no_bridges", n=without)
        if req.kerf > 0 and not req.kerf_known:
            warn("kerf", kerf=req.kerf)
    if not any(m[4] for m in beam.moves):
        raise LaserError("errors.laser.empty")
    return beam, warnings, over


def _settings_warnings(req):
    out = []
    if req.op != "grid":
        if not req.as_preset:
            out.append({"code": "laser.warn.own_values", "params": {}})
        elif not req.preset["verified"]:
            out.append({"code": "laser.warn.unverified", "params": {"source": req.preset["source"]}})
        known = req.preset.get("thickness") if req.as_preset else None
        if req.op == "cut" and (known is None or req.thick > known + 1e-6):
            out.append({"code": "laser.warn.thickness", "params": {"t": req.thick, "n": req.passes}})
    if req.zones:
        out.append({"code": "laser.warn.first_move", "params": {}})
    return out


def _facts(req, over):
    """Lines of the header and of the report: [(key, parameters)]."""
    if req.op == "grid":
        g = req.grid["layout"]
        out = [("grid_cols", {"list": ", ".join(g.names[0])}), ("grid_rows", {"list": ", ".join(g.names[1])}),
               ("grid_cell", {"cell": g.cell, "gap": g.pitch - g.cell, "passes": req.passes})]
    else:
        out = [("beam", {"power": req.power, "speed": req.speed, "passes": req.passes})]
    if req.op == "cut":
        out.append(("kerf", {"kerf": req.kerf}))
        if req.bridges:
            out.append(("bridges", {"n": req.bridges[0], "length": req.bridges[1]}))
    if req.op == "fill" or (req.op == "grid" and "fill" in req.grid["squares"]):
        out.append(("fill", {"step": req.step, "angle": req.hatch, "over": over}))
    return out


class Made(object):
    """answer - body of the response, run - RunResult or None (preview, or the check found errors)."""

    def __init__(self, answer, run):
        self.answer, self.run = answer, run


def make(body, root, lib, art_dir, lang=None):
    t_start = time.time()
    doc = load(*paths.library_dirs(root))
    machine = lib.machine
    req = Request(body, doc, machine)
    axes = motion.Machine(machine)
    geom, name, notes = (None, "", []) if req.op == "grid" else geometry(req, root, art_dir, lang)
    beam, warnings, over = beam_path(req, geom, doc, axes.accel_xy)
    facts = _facts(req, over)

    out_root = paths.out_dir(root)
    stamp = "preview" if req.preview else runmod.free_stamp(os.path.join(out_root, "laser"))
    title = i18n.t("laser.title." + req.op, lang, name=name, w=req.width, h=req.height)
    blank = Blank(req.width, req.height, req.thick, "corner")
    text = program.render(title, beam.moves, {
        "blank": blank, "machine": machine, "stamp": stamp, "material": req.material, "mode": req.mode, "module": doc["module"],
        "s_aim": doc["s_aim"], "facts": [i18n.t("laser.fact." + k, lang, **p) for k, p in facts]}, lang)

    lint.selftest(doc)
    errors = lint.check(text, req.width, req.height, doc, req.zones)
    moves = beam.moves
    burnt = np.array([m[:4] for m in moves if m[4]], dtype=float).reshape(-1, 2)
    lo, hi = burnt.min(axis=0), burnt.max(axis=0)
    inside = lo.min() >= -lint.EDGE and hi[0] <= req.width + lint.EDGE and hi[1] <= req.height + lint.EDGE
    if over and inside and any(e["code"] == "laser.lint.outside" for e in errors):
        errors.insert(0, {"code": "laser.err.overscan", "params": {"over": over}})
    secs = motion.durations(beam.array(), [m[5] for m in moves], axes)
    minutes = float(secs.sum()) / 60.0
    lit = float(sum(t for t, m in zip(secs, moves) if m[4])) / 60.0
    warnings = _settings_warnings(req) + warnings + notes + [{"code": "laser.warn.time", "params": {"min": minutes}}]
    svg = picture(moves, beam.chains, req.width, req.height, req.thick, doc, req.zones, title, lang)
    path_m = float(np.hypot(*(burnt[1::2] - burnt[::2]).T).sum()) / 1000.0

    answer = {
        "ok": not errors, "safe": not errors, "refused": bool(errors), "saved": False, "title": title,
        "warnings": warnings, "errors": errors, "preview_svg": svg,
        "summary": {"op": req.op, "mode": req.mode["id"], "power": req.power, "s": _s(req.power, doc) if req.power else None,
                    "speed": req.speed, "passes": req.passes, "preset": req.preset["id"] if req.as_preset else None,
                    "kerf": req.kerf if req.op == "cut" else None, "overscan": round(over, 2),
                    "bounds": [round(float(v), 2) for v in (lo[0], lo[1], hi[0], hi[1])],
                    "est_time_min": round(minutes, 1), "beam_min": round(lit, 1), "path_m": round(path_m, 2),
                    "moves": len(moves), "nc_lines": text.count("\n"), "size_bytes": len(text.encode("utf-8"))},
        "preview": "\n".join(text.splitlines()[:60])}
    if errors or req.preview:
        return Made(answer, None)
    res = _save(req, doc, body, blank, title, text, svg, facts, warnings, (minutes, lit, path_m), out_root, stamp, t_start, lang)
    answer.update(saved=True, filename=res.files[0]["name"])
    return Made(answer, res)


def _save(req, doc, body, blank, title, text, svg, facts, warnings, times, out_root, stamp, t_start, lang):
    minutes, lit, path_m = times
    rep, res = Report(lang=lang), runmod.RunResult()
    res.stamp = stamp
    run_dir = os.path.join(out_root, "laser", stamp)
    t = lambda key, **kw: i18n.t(key, lang, **kw)                    # noqa: E731
    rep.section(t("laser.report.title", version=full_version()))
    rep.line("  " + title)
    rep.line(t("report.product.blank", x=blank.size_x, y=blank.size_y, z=blank.thick, zero=t("report.product.zero_corner")))
    if req.material:
        rep.line(t("laser.report.material", name=req.material))
    rep.line(t("laser.report.mode", name=doc["module"]["name"], mode=req.mode.get("title_" + str(lang)) or req.mode["title"]))
    for key, params in facts:
        rep.line("  " + t("laser.fact." + key, **params))
    if req.zones:
        rep.line(t("runs.report.zones", n=len(req.zones)))

    tmp_dir = runmod.open_run(run_dir)
    fn = "01_laser_%s.nc" % req.op
    with open(os.path.join(tmp_dir, "nc", fn), "w", encoding="utf-8") as f:
        f.write(text)
    size = len(text.encode("utf-8"))
    rep.section(t("report.section.files"))
    rep.line(t("report.files.line", fn=fn, n=text.count("\n"), kb=size / 1024.0, path=path_m, mins=minutes))
    rep.line(t("laser.report.time", total=minutes, lit=lit))
    rep.section(t("runs.report.checks"))
    rep.line(t("runs.report.clean"))
    for m in warnings:
        rep.warn(t(m["code"], **m["params"]))
    res.files.append({"name": fn, "size": size, "minutes": int(round(minutes)), "role": "laser"})
    head = {"id": "laser", "name": doc["module"]["name"], "type": "laser", "dia": req.kerf or min(req.mode["spot"]),
            "mode": req.mode["id"]}
    meta = {"job": "laser", "kind": "laser",
            "design": {"shape": "laser", "source": {"preset": None}, "blank": blank.to_dict()},
            "plan": {"tools": {"laser": head}, "ops": [{"kind": "laser", "filename": fn, "role": "laser", "title": title, "side": "top"}]},
            "laser": {k: v for k, v in body.items() if k != "preview"}}
    return runmod.close_run(rep, res, tmp_dir, run_dir, None, svg, meta, t_start)
