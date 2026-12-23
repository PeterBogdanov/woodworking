# -*- coding: utf-8 -*-
"""V-carve inlay: the plug must fit the pocket, checked on the moves of both programs."""

import math
import os

import numpy as np
import pytest

from boardcam.cam import inlay
from boardcam.design.model import Blank, Design, Engraving, Outline, Pocket
from boardcam.geometry.region import Region
from boardcam.jobs import run as runmod
from boardcam.jobs.jobfile import JobError, validate_job
from boardcam.library import store
from boardcam.selection import rules
from boardcam.verify.heightmap import HeightMap, stamp_moves

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
T30 = math.tan(math.radians(30.0))


def _box(w, h, cx=0.0, cy=0.0):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


SHAPES = {
    "star": [Region([((20, 9)[k % 2] * math.cos(math.pi * k / 5 + 0.3) + 6, (20, 9)[k % 2] * math.sin(math.pi * k / 5 + 0.3) - 4)
                     for k in range(10)])],
    "ring": [Region(_box(36, 30), [_box(16, 12, 3, 2)])],
    "angle": [Region([(-15, -12), (15, -12), (15, -4), (-7, -4), (-7, 14), (-15, 14)])],
    "strokes": [Region(_box(30, 2, 0, -8)), Region(_box(2, 14, -10, 4)), Region(_box(9, 9, 6, 4))],
}


def _plan(regions, options=None, tools=None, lib=None, thick=20.0, pockets=(), **kw):
    e = Engraving("text1", "x", regions, **dict({"depth": 4.0, "inlay": True}, **kw))
    design = Design("p", "x", Blank(140.0, 120.0, thick), thick, Outline("polygon", region=Region(_box(100, 84))),
                    pockets=pockets, engravings=[e])
    lib = lib or store.load(os.path.join(ROOT, "data"))
    return design, rules.plan(design, lib, None, tools or {}, options or {}), lib


@pytest.fixture
def seen(monkeypatch):
    """GCode objects of the run by operation name."""
    out = {}
    for name in ("op_engrave", "op_clear", "op_plug"):
        old = getattr(runmod.ops, name)

        def wrapped(g, *a, _old=old, _name=name, **kw):
            res = _old(g, *a, **kw)
            tool = a[2] if _name == "op_clear" or _name == "op_plug" else a[1]
            out.setdefault(_name, []).append((tool, g.moves))
            return res
        monkeypatch.setattr(runmod.ops, name, wrapped)
    return out


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_plug_fits_the_pocket_in_simulation(name, seen, tmp_path):
    design, plan, lib = _plan(SHAPES[name])
    assert plan.ok, [m.text for m in plan.refusals]
    res = runmod.generate(design, plan, lib, str(tmp_path / "run"))
    assert res.ok, res.report
    plug = plan.inlays[0]
    assert plug.seat == pytest.approx(3.5) and plug.depth == pytest.approx(5.5)
    pitch, n = 0.25, 280
    # cells of the plug map are the mirrored cells of the part map
    cx, cy = plug.center
    part = HeightMap(cx - 35.0, cy - 35.0, n, n, pitch, 0.0)
    for tool, moves in seen["op_engrave"] + seen.get("op_clear", []):
        stamp_moves(part, moves, tool)
    stock = HeightMap(-35.0, -35.0, n, n, pitch, 0.0)
    for tool, moves in seen["op_plug"]:
        stamp_moves(stock, moves, tool)
    pocket = -np.array(part.z).reshape(n, n)
    wood = plug.seat + np.array(stock.z).reshape(n, n)[:, ::-1]      # depth the plug reaches once turned over
    c = (np.arange(n) + 0.5) * pitch - 35.0
    board = (np.abs(c)[None, :] < plug.blank.size_x / 2) & (np.abs(c)[:, None] < plug.blank.size_y / 2)
    assert (wood - pocket)[board].max() < 0.05 / T30                 # wood never meets wood before the plug is seated
    inside = pocket > 0.3
    assert (pocket - wood)[inside].max() < plug.glue + 0.1           # and the gap is nowhere wider than the glue line
    clearance = -wood[board & (pocket < 0.01)]
    assert np.quantile(clearance, 0.5) == pytest.approx(plug.saw, abs=0.01)


def test_files_blank_and_sheet(tmp_path):
    design, plan, lib = _plan(SHAPES["angle"], {"count": 1})
    res = runmod.generate(design, plan, lib, str(tmp_path / "run"))
    names = [f["name"] for f in res.files]
    assert names[-2:] == ["10_plug_clear_jenny_spiral_14.nc", "11_plug_vcarve_groovee_v60.nc"]
    assert "(limit 0.05)" in res.report and "INLAY" in res.report
    xs = []
    for fn in names[-2:]:
        text = open(os.path.join(res.dir, "nc", fn), encoding="utf-8").read()
        assert "50.0 x 46.0" in text
        xs += [float(w[1:]) for line in text.split("\n") if line.startswith("G") for w in line.split() if w[0] == "X"]
    assert min(xs) >= 0.0 and max(xs) <= 50.0
    sheet = open(os.path.join(res.dir, "job_sheet.md"), encoding="utf-8").read()
    assert "X 50 × Y 46 × Z 10 mm" in sheet


def test_single_program_keeps_the_plug_apart(tmp_path):
    design, plan, lib = _plan(SHAPES["angle"], {"programs": "single"})
    res = runmod.generate(design, plan, lib, str(tmp_path / "run"))
    assert res.ok, res.report
    assert [f["name"] for f in res.files] == ["01_all_tools.nc", "10_plug_all_tools.nc"]
    text = open(os.path.join(res.dir, "nc", "10_plug_all_tools.nc"), encoding="utf-8").read()
    assert text.count("\nM6") == 2


def test_two_plugs_and_an_ordinary_text(tmp_path):
    design, _, lib = _plan(SHAPES["angle"])
    small = [Region(_box(12, 12, 32, 22))]
    design.engravings += [Engraving("t2", "plain", [Region(_box(3, 20, -35, 0))]), Engraving("t3", "y", small, depth=3.0, inlay=True)]
    plan = rules.plan(design, lib, None, {}, {})
    assert [(p.n, p.index) for p in plan.inlays] == [(1, 0), (2, 2)]
    res = runmod.generate(design, plan, lib, str(tmp_path / "run"))
    assert res.ok, res.report
    assert [f["name"][:7] for f in res.files][-4:] == ["10_plug", "11_plug", "20_plug", "21_plug"]


@pytest.mark.parametrize("kw, code", [
    ({"depth": None}, "selection.inlay_depth"),
    ({"depth": 1.2}, "selection.inlay_depth"),
    ({"options": {"inlay": {"saw": 5.0}}}, "selection.inlay_limit"),
    ({"options": {"inlay": {"thick": 7.0}}}, "selection.inlay_thin"),
])
def test_refusals(kw, code):
    regions = SHAPES["strokes"][:1] if kw.get("depth", 1) is None else SHAPES["angle"]
    assert code in [m.code for m in _plan(regions, **kw)[1].refusals]


def test_inlay_on_a_pocket_floor_is_refused():
    pocket = Pocket("1", [Region(_box(80, 64))], 8.0, 6.35)
    _, plan, _ = _plan(SHAPES["angle"], pockets=[pocket])
    assert [m.code for m in plan.refusals] == ["selection.inlay_pocket"]


def test_check_sees_a_shifted_and_a_not_mirrored_plug():
    design, plan, lib = _plan(SHAPES["angle"])
    from boardcam.cam import ops
    from boardcam.cam.gcode import GCode
    plug, vee, mill = plan.inlays[0], plan.tools["engrave"], plan.tools["plug"]
    a, b, pocket, clear = GCode(), GCode(), GCode(), GCode()
    inlay.cut_clear(a, plug, mill, plan.cfg)
    inlay.cut_vee(b, plug, vee, plan.cfg)
    v = ops.op_engrave(pocket, plan.engravings, vee, plan.cfg)[0]
    c = ops.op_clear(clear, plan.engravings, plan.floors, plan.tools["clear"], plan.cfg)[0]
    whole = [(v, vee), (c, plan.tools["clear"])]
    over, gap, left = inlay.check(plug, [(a.moves, mill), (b.moves, vee)], whole)
    assert over <= 0.05 and gap <= 0.05 and left < 0.5

    def moved(moves, k=1, dx=0.0):
        return [(k * m[0] + dx, m[1], m[2], k * m[3] + dx) + m[4:] for m in moves]
    over, gap, _ = inlay.check(plug, [(moved(a.moves, dx=0.3), mill), (moved(b.moves, dx=0.3), vee)], whole)
    assert over == pytest.approx(0.3, abs=0.05) and gap == pytest.approx(0.3, abs=0.05)
    assert inlay.check(plug, [(moved(a.moves, -1), mill), (moved(b.moves, -1), vee)], whole)[0] > 3.0
    assert inlay.check(plug, [(b.moves, vee)], whole)[2] > 100.0                       # nothing cleared around the plug
    assert inlay.check(plug, [(a.moves, mill), (b.moves, vee)], [(v, vee)])[0] > 1.0   # the pocket floor is not cut


def test_job_file():
    ok = {"name": "a", "shape": "tray", "options": {"engrave": [{"text": "A", "size": 30, "depth": 4, "inlay": True}],
                                                      "inlay": {"glue": 0.3, "thick": 12}}}
    validate_job(ok)
    for bad in ({"inlay": {"glue": -1}}, {"inlay": {"wood": 1}}, {"inlay": 5}, {"engrave": [{"text": "A", "size": 30, "inlay": 1}]}):
        with pytest.raises(JobError):
            validate_job({"name": "a", "shape": "tray", "options": bad})
    e = Engraving("1", "x", SHAPES["angle"], depth=4.0, inlay=True)
    assert Engraving.from_dict(e.to_dict()).inlay is True
