# -*- coding: utf-8 -*-
"""The profile must cut to full depth all the way round and leave every tab whole."""

import math
import os

import pytest

from boardcam.cam import ops
from boardcam.cam.gcode import GCode
from boardcam.cam.settings import CamSettings
from boardcam.cam.tabs import arc_positions, tab_distances, with_marks
from boardcam.design.model import Blank, Design, Outline
from boardcam.geometry.offset import offset_outward
from boardcam.geometry.polyline import circle_points, densify
from boardcam.jobs.run import generate
from boardcam.library import store
from boardcam.selection import rules
from boardcam.verify.analytic import profile_depth
from boardcam.verify.heightmap import HeightMap, stamp_moves

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
R = 3.175
TOOL = {"id": "t", "dia": 2 * R, "doc": 4.0, "feed": 2000, "plunge": 500, "ramp": 800, "type": "flat", "corner_r": 0}
DEPTH, TAB_Z = 21.2, 16.0
CFG = CamSettings({})
RINGS = {
    "square": [(-50, -50), (50, -50), (50, 50), (-50, 50)],
    "narrow": [(-60, -8), (60, -8), (60, 8), (-60, 8)],
    "corner": [(-60, -50), (60, -50), (60, 0), (0, 0), (0, 50), (-60, 50)],
}
PATHS = {k: offset_outward([(float(x), float(y)) for x, y in v], R, 0.01) for k, v in RINGS.items()}
PATHS["circle"] = circle_points((0.0, 0.0), 53.0, 0.01)
PATHS["small"] = circle_points((0.0, 0.0), 30.0, 0.01)          # the first tab begins inside the ramp


def _moves(path, tab_z, depth=DEPTH):
    g = GCode()
    ops.op_profile(g, path, depth, tab_z, TOOL, CFG)
    return g.moves


@pytest.mark.parametrize("tab_z", [None, TAB_Z])
@pytest.mark.parametrize("name", sorted(PATHS))
def test_simulated_depth_along_the_path(name, tab_z):
    path, moves = PATHS[name], _moves(PATHS[name], tab_z)
    pitch, n = 0.5, 320
    hm = HeightMap(-80.0, -80.0, n, n, pitch, 0.0)
    stamp_moves(hm, moves, TOOL)
    dense = densify(path)
    dists, L = tab_distances(dense, CFG.tabs)
    s = arc_positions(dense)[0]
    z = [hm.z[int((y + 80) / pitch) * n + int((x + 80) / pitch)] for x, y in dense]
    for zi, d in zip(z, dists):
        assert zi <= ops._profile_z(DEPTH, tab_z, d, CFG) + 0.25      # cell centre is up to 0.35 mm away on a slope
    if tab_z is not None:
        for k in range(CFG.tabs):
            c = L * (k + 0.5) / CFG.tabs
            assert max(zi for zi, si in zip(z, s) if abs(si - c) < 4.0) == pytest.approx(-TAB_Z, abs=1e-6)
    assert profile_depth(moves, path, DEPTH, tab_z, CFG) == (0.0, 0.0)


@pytest.mark.parametrize("name", sorted(PATHS))
def test_no_move_takes_more_than_one_level(name):
    """Every pass removes at most one depth of cut, the last lap included."""
    path, step = PATHS[name], DEPTH / math.ceil(DEPTH / TOOL["doc"])
    floor = {}
    for m in _moves(path, TAB_Z):
        if not m[6]:
            continue
        key = (round(m[3], 4), round(m[4], 4))
        was = floor.get(key, 0.0)
        assert was - m[5] <= step + 0.05, (key, was, m[5])
        floor[key] = min(was, m[5])


def test_check_sees_a_wedge_and_a_cut_tab():
    path = PATHS["square"]
    moves = _moves(path, TAB_Z)
    last = [m for m in moves if m[6]]
    ramp_lap = next(i for i in range(len(last) - 1, 0, -1) if last[i][:2] == pytest.approx(path[0]))
    assert profile_depth(last[:ramp_lap], path, DEPTH, TAB_Z, CFG)[0] > 10          # the lap under the ramp is missing
    through = _moves(path, None)
    assert profile_depth(through, path, DEPTH, TAB_Z, CFG)[1] > CFG.tabs * CFG.tab_len
    assert profile_depth([], path, DEPTH, TAB_Z, CFG)[0] == pytest.approx(arc_positions(path)[1], rel=0.01)


def test_marks_are_inserted_once_and_keep_the_shape():
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    out = with_marks(square, [3.0, 3.0, 10.0, 35.0, 43.0, -2.0])
    assert out == [(0.0, 0.0), (3.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 5.0), (0.0, 2.0)]


@pytest.mark.parametrize("dia, tabs", [(40, 2), (60, 3), (75, 4), (100, 5), (260, 5)])
def test_small_parts_get_fewer_tabs(dia, tabs, tmp_path):
    lib = store.load(os.path.join(ROOT, "data"))
    design = Design("p", "x", Blank(300.0, 300.0, 20.0), 20.0, Outline("circle", dia=float(dia)))
    plan = rules.plan(design, lib, None, {}, {})
    assert plan.ok and plan.cfg.tabs == tabs
    assert ("selection.note.tabs_fewer" in [m.code for m in plan.notes]) == (tabs < 5)
    res = generate(design, plan, lib, str(tmp_path / "run"))
    assert res.ok, res.report
    path = circle_points((0.0, 0.0), dia / 2.0 + R + 0.01, 0.01)
    dists, L = tab_distances(densify(path), tabs)
    through = sum(d >= plan.cfg.tab_len / 2.0 + plan.cfg.tab_ramp for d in dists) * L / len(dists)
    assert through > 9.0 * tabs                            # a real cut between every two tabs
