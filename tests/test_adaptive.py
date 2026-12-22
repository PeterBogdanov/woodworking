# -*- coding: utf-8 -*-
"""Adaptive roughing: light cutter load, full coverage, walls untouched."""

import math
import os

import numpy as np
import pytest

from boardcam.cam import adaptive, ops
from boardcam.cam.gcode import GCode
from boardcam.cam.pocket import Pocket
from boardcam.cam.settings import CamSettings
from boardcam.design.model import Blank, Design, Outline
from boardcam.design.model import Pocket as DesignPocket
from boardcam.geometry.polyline import circle_points
from boardcam.geometry.region import Region
from boardcam.jobs.jobfile import JobError, validate_job
from boardcam.jobs.run import generate
from boardcam.library import store
from boardcam.selection import rules

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TOOL = {"id": "t", "dia": 6.35, "doc": 3.0, "feed": 1500, "ramp": 1000, "plunge": 300, "stepover": 3.2}
R = TOOL["dia"] / 2.0
CELL = 0.25

SHAPES = {
    "square": Region([(-30, -30), (30, -30), (30, 30), (-30, 30)]),
    # two rooms joined by an 11 mm wide channel
    "dumbbell": Region([(-50, -20), (-15, -20), (-15, -5.5), (15, -5.5), (15, -20), (50, -20),
                        (50, 20), (15, 20), (15, 5.5), (-15, 5.5), (-15, 20), (-50, 20)]),
    "island": Region([(-35, -30), (35, -30), (35, 30), (-35, 30)], [circle_points((0.0, 0.0), 9.0, 0.05)]),
}


def _rough(region, roughing, depth=5.0):
    pk = Pocket(region, fid="1")
    pk.strategy = "linear"
    g = GCode()
    cfg = CamSettings({})
    ops.op_rough(g, [(pk, depth, 0.0)], TOOL, cfg, roughing=roughing)
    return pk, g, cfg


def _simulate(pk, moves, z):
    """Width of cut (removed area / path) in 3 mm windows, and the material left at depth z."""
    xs, ys = [p[0] for p in pk.outer], [p[1] for p in pk.outer]
    X = np.arange(min(xs), max(xs) + CELL, CELL)
    Y = np.arange(min(ys), max(ys) + CELL, CELL)
    stock = np.ones((len(Y), len(X)), dtype=bool)
    k = int(R / CELL) + 2
    length, area = [0.0], [0.0]
    for x0, y0, z0, x1, y1, z1, cutting in moves:
        if not cutting or min(z0, z1) > -z + 1.0 or min(z0, z1) < -z - 0.01:
            continue
        L = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(math.ceil(L / 0.5)))
        for i in range(1, n + 1):
            cx, cy = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            j, m = int((cx - X[0]) / CELL), int((cy - Y[0]) / CELL)
            sy, sx = slice(max(0, m - k), m + k), slice(max(0, j - k), j + k)
            hit = stock[sy, sx] & (np.hypot(X[sx][None, :] - cx, Y[sy][:, None] - cy) <= R)
            stock[sy, sx] &= ~hit
            if L > 1e-9 and abs(z0 - z1) < 1e-9:        # the helix is not a side cut
                length.append(length[-1] + L / n)
                area.append(area[-1] + hit.sum() * CELL ** 2)
    length, area = np.array(length), np.array(area)
    end = np.searchsorted(length, length + 3.0)
    ok = end < len(length)
    width = (area[end[ok]] - area[:-1][ok[:-1]]) / (length[end[ok]] - length[:-1][ok[:-1]])
    return width, stock, X, Y


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_load_is_light_and_everything_is_cut(name):
    pk, g, cfg = _rough(SHAPES[name], "adaptive")
    z = ops.rough_levels(5.0 - cfg.floor_allow, TOOL["doc"])[0]
    width, stock, X, Y = _simulate(pk, g.moves, z)
    load = adaptive.LOAD * TOOL["dia"]
    assert np.percentile(width, 50) < 1.2 * load
    # a front that fans out of a channel or the entry helix is wider for a moment
    rows = _simulate(pk, _rough(SHAPES[name], "raster")[1].moves, z)[0]
    assert np.mean(width > 2.0 * load) < 0.25 * np.mean(rows > 2.0 * load)
    assert width.max() < 0.8 * TOOL["dia"]
    # whatever the tool can reach is gone
    left = [(X[j], Y[i]) for i, j in zip(*np.nonzero(stock))]
    left = [p for p in left if pk.inside(p) and pk.dist_fast(p) > R + cfg.wall_allow + 0.3]
    assert left == []


def test_rows_load_the_cutter_more():
    pk, g, cfg = _rough(SHAPES["square"], "raster")
    z = ops.rough_levels(5.0 - cfg.floor_allow, TOOL["doc"])[0]
    width = _simulate(pk, g.moves, z)[0]
    assert width.max() > 0.9 * TOOL["dia"]


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_walls_keep_the_allowance(name):
    pk, g, cfg = _rough(SHAPES[name], "adaptive")
    need = R + cfg.wall_allow
    assert adaptive.path_clearance([pk], g.segs, 0.5) >= need - 0.05
    for x0, y0, z0, x1, y1, z1, cutting in g.moves:
        if not cutting and (x0, y0) != (x1, y1):
            assert min(z0, z1) >= cfg.z_link - 1e-9     # no rapid travel inside the stock


def test_path_clearance_sees_a_bad_move():
    pk = Pocket(SHAPES["island"], fid="1")
    assert adaptive.path_clearance([pk], [((-20.0, 0.0), (20.0, 0.0))]) < 0       # over the island
    assert adaptive.path_clearance([pk], [((-20.0, 0.0), (-20.0, 5.0))]) == pytest.approx(11.0, abs=0.1)


def test_levels_go_down_step_by_step():
    pk, g, cfg = _rough(SHAPES["square"], "adaptive", depth=9.0)
    levels = ops.rough_levels(9.0 - cfg.floor_allow, TOOL["doc"])
    assert min(m[5] for m in g.moves) == pytest.approx(-levels[-1])
    for z in levels:
        assert any(abs(m[2] + z) < 1e-9 and abs(m[5] + z) < 1e-9 and m[6] for m in g.moves)


def test_narrow_pocket_is_left_to_the_wall_pass():
    slot = Region([(-30, -3.9), (30, -3.9), (30, 3.9), (-30, 3.9)])
    pk, g, _ = _rough(slot, "adaptive")
    assert adaptive.plan(pk, R, 0.6, 0.0, TOOL["dia"])[1] == []
    assert g.segs


def test_program_from_a_job_passes_the_checks(tmp_path):
    lib = store.load(os.path.join(ROOT, "data"))
    outline = Outline("polygon", region=Region([(-60, -50), (60, -50), (60, 50), (-60, 50)]))
    design = Design("probe", "cut", Blank(200.0, 180.0, 20.0, origin="corner"), 20.0, outline,
                    pockets=[DesignPocket("1", [SHAPES["island"]], 8.0, 6.35)])
    plan = rules.plan(design, lib, None, {}, {"roughing": "adaptive"}, lang="en")
    assert plan.ok, [m.code for m in plan.refusals]
    assert plan.to_dict()["roughing"] == "adaptive"
    res = generate(design, plan, lib, str(tmp_path / "run"), lang="en")
    assert res.ok, res.report
    assert "adaptive roughing: closest to the wall" in res.report
    assert "ADAPTIVE Z-" in next((tmp_path / "run" / "nc").glob("01_*.nc")).read_text(encoding="utf-8")


def test_job_option_is_validated():
    job = {"schema": 1, "name": "t", "shape": "tray", "options": {"roughing": "adaptive"}}
    assert validate_job(job)["options"]["roughing"] == "adaptive"
    with pytest.raises(JobError):
        validate_job(dict(job, options={"roughing": "magic"}))
