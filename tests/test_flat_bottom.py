# -*- coding: utf-8 -*-
"""V-carving with a depth limit: flat bottom by an end mill, slopes and corners by the V-bit."""

import math
import os

import numpy as np
import pytest
import shapely

from boardcam.cam import clear, vcarve
from boardcam.cam.gcode import GCode
from boardcam.cam.settings import CamSettings
from boardcam.design.model import Blank, Design, Engraving, Outline
from boardcam.geometry.region import Region
from boardcam.jobs.jobfile import JobError, validate_job
from boardcam.jobs.run import generate
from boardcam.library import store
from boardcam.selection import rules
from boardcam.verify.heightmap import HeightMap, stamp_moves

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VEE = {"angle": 60, "doc": 1.5, "plunge": 200, "feed": 1200, "dia": 9.525, "loc": 7.62, "type": "vee"}
MILL = {"dia": 3.175, "stepover": 1.2, "doc": 2.0, "feed": 1100, "plunge": 220, "ramp": 700, "type": "flat"}
T30 = math.tan(math.radians(30))


def _box(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


def _star(a, b):
    return [((a, b)[k % 2] * math.cos(math.pi * k / 5), (a, b)[k % 2] * math.sin(math.pi * k / 5)) for k in range(10)]


def _turns(ring):
    n = len(ring)
    for k in range(n):
        (ax, ay), (bx, by), (cx, cy) = ring[k - 1], ring[k], ring[(k + 1) % n]
        yield (bx, by), (bx - ax) * (cy - by) - (by - ay) * (cx - bx)


SHAPES = {"square": Region(_box(24, 24)), "star": Region(_star(18, 8)), "frame": Region(_box(30, 24), [_box(12, 6)]),
          "neck": Region([(-15, -8), (-4, -8), (-3, -1), (3, -1), (4, -8), (15, -8), (15, 8), (4, 8), (3, 1), (-3, 1),
                          (-4, 8), (-15, 8)])}


def _carve(region, depth, base=0.0):
    chains, floor = vcarve.flat_bottom(region, vcarve.medial_axis(region), depth * T30, MILL)
    a, b = GCode(), GCode()
    cfg = CamSettings({})
    clear.cut(a, floor.lines, [base + depth / 2, base + depth], base, floor.allowed, MILL, cfg)
    vcarve.cut_region(b, chains, base, VEE, cfg)
    return a, b


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_simulated_surface_is_sloped_to_the_limit_and_flat_below(name):
    """The stock removal simulation knows nothing about the planner: depth = min(distance / tan, limit)."""
    region, depth, pitch = SHAPES[name], 2.0, 0.25
    a, b = _carve(region, depth)
    hm = HeightMap(-17.0, -13.0, int(34 / pitch), int(26 / pitch), pitch, 0.0)
    if name == "star":
        hm = HeightMap(-19.0, -19.0, int(38 / pitch), int(38 / pitch), pitch, 0.0)
    stamp_moves(hm, a.moves, MILL)
    stamp_moves(hm, b.moves, VEE)
    z = np.array(hm.z).reshape(hm.ny, hm.nx)
    X, Y = np.meshgrid(hm.x0 + (np.arange(hm.nx) + 0.5) * pitch, hm.y0 + (np.arange(hm.ny) + 0.5) * pitch)
    poly = vcarve.polygon(region)
    pts = shapely.points(X, Y)
    dist = np.where(shapely.contains(poly, pts), shapely.distance(shapely.boundary(poly), pts), 0.0)
    want = -np.minimum(dist / T30, depth)
    diff = z - want
    assert diff.min() > -0.06                           # never deeper than the shape asks
    # wood corners pointing into the cut keep a sharp edge on the slope instead of a round one
    sharp = [p for ring in region.rings() for p, turn in _turns(ring) if turn < 0]
    if sharp:
        near = shapely.distance(shapely.multipoints(sharp), pts) < 3.0 * depth * T30
        diff = np.where(near, np.minimum(diff, 0.0), diff)
    assert diff.max() < 0.30                            # ridges of the V-bit between its 0.25 mm lines
    assert np.percentile(diff[dist > 0], 95) < 0.12


def test_check_notices_a_mill_in_the_slope_and_a_skipped_floor():
    region = SHAPES["square"]
    a, b = _carve(region, 2.0)
    good = vcarve.check([region], 0.0, b.moves, VEE, flat=(2.0, MILL, a.moves))
    assert good[0] < 0.01 and good[1] < 0.002
    shifted = [(m[0] + 0.5, m[1], m[2], m[3] + 0.5) + tuple(m[4:]) for m in a.moves]
    assert vcarve.check([region], 0.0, b.moves, VEE, flat=(2.0, MILL, shifted))[0] > 0.4
    assert vcarve.check([region], 0.0, b.moves, VEE, flat=(2.0, MILL, []))[1] > 0.5


def test_mill_enters_with_a_ramp_and_never_rapids_in_wood():
    a, _ = _carve(SHAPES["frame"], 2.0, base=5.0)
    for x0, y0, z0, x1, y1, z1, cutting in a.moves:
        run = math.hypot(x1 - x0, y1 - y0)
        if not cutting:
            assert (z1 >= z0 or z1 > -5.0) and (run == 0 or min(z0, z1) >= 3.0)
        elif z1 < z0 and z1 < -5.0 - 1e-6 and run > 1e-6:
            assert (z0 - z1) / run <= clear.RAMP * 1.01


def test_rings_cover_everything_within_one_step():
    area = shapely.Polygon(_star(18, 8))
    lines = clear.rings(area, 1.2)
    assert shapely.difference(area, clear.swept(lines, 1.25)).area < 0.01
    corner = shapely.box(10, -3, 20, 3)
    assert all(shapely.intersects(corner, shapely.linestrings(p)) for p in clear.rings(area, 1.2, need=corner))


def _plan(regions, depth, lib=None, **tools):
    outline = Outline("polygon", region=Region(_box(200, 120)))
    design = Design("probe", "cut", Blank(300.0, 200.0, 20.0, origin="corner"), 20.0, outline,
                    engravings=[Engraving("t%d" % i, "T%d" % i, [r], depth=depth) for i, r in enumerate(regions)])
    lib = lib or store.load(os.path.join(ROOT, "data"))
    return design, rules.plan(design, lib, None, tools, {}), lib


def test_wide_shape_needs_a_limit_and_picks_the_mill():
    big = Region(_box(60, 40))
    assert [m.code for m in _plan([big], None)[1].refusals] == ["selection.engrave_depth"]
    _, plan, _ = _plan([big], 3.0)
    assert plan.ok, [m.text for m in plan.refusals]
    assert [op.kind for op in plan.ops] == ["clear", "engrave", "profile"]
    assert plan.tools["clear"]["id"] == "jenny_spiral_14"                  # the largest that reaches the floor
    _, small, _ = _plan([Region(_box(30, 9))], 3.0)
    assert small.tools["clear"]["id"] == "jenny_125dj"                     # 1/4" does not fit between the slopes
    _, narrow, _ = _plan([Region(_box(30, 3))], 4.0)
    assert "clear" not in narrow.tools and not narrow.floors               # the limit is not reached


def test_no_mill_in_the_library_is_refused():
    lib = store.load(os.path.join(ROOT, "data"))
    for t in lib.tools:
        t["roles"] = [r for r in t["roles"] if r != "clear"]
    assert [m.code for m in _plan([Region(_box(60, 40))], 3.0, lib)[1].refusals] == ["selection.clear_none"]


def test_run_reports_the_flat_bottom(tmp_path):
    design, plan, lib = _plan([Region(_star(30, 13)), Region([(x + 60, y) for x, y in _box(30, 3)])], 3.0)
    res = generate(design, plan, lib, str(tmp_path / "run"))
    assert res.ok, res.report
    assert res.report.count("flat bottom at 3.00 mm") == 1
    names = [f["name"] for f in res.files]
    assert names[0].startswith("02u_clear_") and names[1].startswith("02v_engrave_")


@pytest.mark.parametrize("depth", [0, 0.2, 25, True, "3", float("nan")])
def test_bad_depth_is_rejected(depth):
    with pytest.raises(JobError):
        validate_job({"name": "a", "shape": "tray", "options": {"engrave": [{"text": "a", "size": 20, "depth": depth}]}})


def test_clear_role_is_for_flat_bits_only():
    lib = store.load(os.path.join(ROOT, "data"))
    mill = lib.tools_for("clear", "flat")[0]
    assert not store.validate_tool(mill)
    assert store.validate_tool(dict(mill, type="ball", corner_r=1.0))
    assert store.validate_tool(dict(mill, stepover=0))
