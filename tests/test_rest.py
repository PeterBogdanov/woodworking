# -*- coding: utf-8 -*-
"""Rest machining: a small end mill cuts only the corners the finishing bit left."""

import math
import os

import numpy as np
import pytest
import shapely

from boardcam.cam import rest
from boardcam.cam.ops import fillet_offset
from boardcam.design.model import Blank, Design, Outline, Pocket
from boardcam.geometry.region import Region
from boardcam.jobs import run as runmod
from boardcam.jobs.jobfile import JobError, validate_job
from boardcam.library import store
from boardcam.selection import rules
from boardcam.verify.heightmap import HeightMap, stamp_moves

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEPTH = 8.0


def _box(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


STAR = [((34, 17)[k % 2] * math.cos(math.pi * k / 5 + 0.3), (34, 17)[k % 2] * math.sin(math.pi * k / 5 + 0.3)) for k in range(10)]
SHAPES = {"box": Region(_box(56, 40)), "star": Region(STAR), "island": Region(_box(70, 56), [_box(8, 6)])}


def _plan(region, fillet, lib=None, tools=None, rest_on="on"):
    design = Design("p", "x", Blank(140.0, 120.0, 18.0), 18.0, Outline("polygon", region=Region(_box(104, 84))),
                    pockets=[Pocket("1", [region], DEPTH, fillet)])
    lib = lib or store.load(os.path.join(ROOT, "data"))
    return design, rules.plan(design, lib, None, tools or {}, {"rest": rest_on}), lib


@pytest.fixture
def moves(monkeypatch):
    """(tool, moves) of every operation of the run, in order."""
    seen = []
    for name in ("op_rough", "op_finish", "op_rest"):
        old = getattr(runmod.ops, name)

        def wrapped(g, items, *a, _old=old, _name=name, **kw):
            out = _old(g, items, *a, **kw)
            seen.append((a[1] if _name == "op_rest" else a[0], g.moves))
            return out
        monkeypatch.setattr(runmod.ops, name, wrapped)
    return seen


@pytest.mark.parametrize("fillet", [0, 6.35])
@pytest.mark.parametrize("name", sorted(SHAPES))
def test_simulated_pocket_matches_the_design(name, fillet, moves, tmp_path):
    region = SHAPES[name]
    design, plan, lib = _plan(region, fillet)
    assert plan.ok, [m.text for m in plan.refusals]
    res = runmod.generate(design, plan, lib, str(tmp_path / "run"))
    assert "past the wall 0.0" in res.report
    assert [f["name"][:9] for f in res.files] == ["01_rough_", "02_finish", "02r_rest_", "03_profil"]
    pitch = 0.5
    hm = HeightMap(-36.0, -36.0, 144, 144, pitch, 0.0)
    for tool, mv in moves:
        stamp_moves(hm, mv, tool)
    z = np.array(hm.z).reshape(144, 144)
    c = -36.0 + (np.arange(144) + 0.5) * pitch
    pts = shapely.points(*np.meshgrid(c, c))
    poly = shapely.Polygon(region.outer, region.holes)
    out = shapely.distance(poly, pts)
    side = np.where(out > 0.0, -out, shapely.distance(shapely.boundary(poly), pts))     # distance to the wall, minus outside

    def design_z(shift):
        """Designed surface with the walls moved outwards by shift."""
        d = side + shift
        if not fillet:
            return np.where(d > 0, -DEPTH, 0.0)
        u = np.clip(fillet - d, 0.0, fillet)
        return np.where(d > 0, fillet - np.sqrt(fillet ** 2 - u ** 2) - DEPTH, 0.0)
    assert (z - design_z(0.05)).min() > -0.01               # nowhere deeper than the design, 0.05 mm sideways allowed

    # the lowest point the small bit can reach at every cell without cutting the design
    r = plan.tools["rest"]["dia"] / 2.0
    reach = np.zeros_like(z)
    for h in np.linspace(fillet, 0.0, 26 if fillet else 1):
        level = shapely.buffer(poly, -fillet_offset(h, fillet) if fillet else 0.0)
        fits = shapely.buffer(shapely.buffer(level, -r, quad_segs=24), r - 0.02, quad_segs=24)
        reach = np.where(shapely.contains(fits, pts), np.minimum(reach, h - DEPTH), reach)
    assert (z - reach).max() < (0.45 if fillet else 0.01)
    before = HeightMap(-36.0, -36.0, 144, 144, pitch, 0.0)
    for tool, mv in moves[:2]:
        stamp_moves(before, mv, tool)
    assert (np.array(before.z).reshape(144, 144) - reach).max() > 5.0 # the finishing bit alone leaves full-height corners


def test_small_bit_stays_in_the_corners(tmp_path):
    design, plan, lib = _plan(SHAPES["box"], 0)
    assert plan.tools["finish"]["id"] == "jenny_spiral_14" and plan.tools["rest"]["id"] == "jenny_125dj"
    pk = plan.cam_pockets[0][0]
    from boardcam.cam.gcode import GCode
    from boardcam.cam.ops import op_finish
    fin = op_finish(GCode(), [(pk, DEPTH)], plan.tools["finish"], plan.cfg)
    r = rest.prepare(pk.fid, pk.region, DEPTH, 0.0, fin[pk.fid], plan.tools["finish"], plan.tools["rest"])
    assert len(r.groups) == 4 and r.before.area == pytest.approx(4 * (1 - math.pi / 4) * 3.175 ** 2, rel=0.15)
    for levels in r.groups:
        assert [z for z, _, _ in levels] == [2.0, 4.0, 6.0, 8.0]
        for _, lines, allowed in levels:
            for ln in lines:
                assert shapely.LineString(ln).length < 14
                assert shapely.covers(shapely.buffer(allowed, 0.01), shapely.LineString(ln))


def test_round_pocket_needs_no_rest():
    ring = [(20 * math.cos(a / 60 * math.pi), 20 * math.sin(a / 60 * math.pi)) for a in range(120)]
    _, plan, _ = _plan(Region(ring), 6.35)
    assert plan.ok and "rest" not in plan.tools and "rest" not in [op.kind for op in plan.ops]
    assert "selection.note.rest_nothing" in [m.code for m in plan.notes]


def test_refusals():
    lib = store.load(os.path.join(ROOT, "data"))
    for t in lib.tools:
        t["roles"] = [r for r in t["roles"] if r != "rest"]
    assert [m.code for m in _plan(SHAPES["box"], 6.35, lib)[1].refusals] == ["selection.rest_none"]
    lib = store.load(os.path.join(ROOT, "data"))
    lib.tool("jenny_125dj")["loc"] = 6.0
    assert [m.code for m in _plan(SHAPES["box"], 6.35, lib, {"rest": "jenny_125dj"})[1].refusals] == ["selection.rest_loc"]
    with pytest.raises(JobError):
        validate_job({"name": "a", "shape": "tray", "options": {"rest": "maybe"}})


def test_check_sees_a_bit_in_the_wall_and_a_skipped_corner():
    _, plan, _ = _plan(SHAPES["box"], 0)
    pk, mill = plan.cam_pockets[0][0], plan.tools["rest"]
    r = rest.Rest("1", rest.polygon(pk.region), DEPTH, 0.0, rest.corners(rest.polygon(pk.region), 3.175), [])
    assert rest.check(r, [], mill) == (0.0, pytest.approx(r.before.area))
    x, y = 28 - 1.5875, 20 - 1.5875
    good = [(x - 5, y, -DEPTH, x, y, -DEPTH, True), (x, y, -DEPTH, x, y - 5, -DEPTH, True)]
    over, left = rest.check(r, good, mill)
    assert over < 1e-6 and left < r.before.area - 1.0
    assert rest.check(r, [(x - 5, y, -DEPTH, x + 0.4, y, -DEPTH, True)], mill)[0] == pytest.approx(0.4, abs=1e-6)


def test_levels_follow_the_rounded_floor():
    lv = rest.heights(10.0, 6.35, 2.0)
    assert lv[0] == (pytest.approx(3.65 / 2), 0.0) and lv[-1] == (pytest.approx(10.0), pytest.approx(6.35))
    assert all(b[0] > a[0] and b[1] >= a[1] for a, b in zip(lv, lv[1:]))
    assert all(f == pytest.approx(fillet_offset(10.0 - z, 6.35), abs=1e-6) for z, f in lv)
