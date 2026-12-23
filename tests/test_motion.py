# -*- coding: utf-8 -*-
"""Time estimate with acceleration, rapid descents and the check that they stay in cleared space."""

import math
import os

import numpy as np
import pytest

from boardcam.cam import ops
from boardcam.cam.gcode import GCode
from boardcam.cam.motion import Machine, durations, total
from boardcam.cam.pocket import Pocket as CamPocket
from boardcam.cam.settings import CamSettings
from boardcam.geometry.region import Region
from boardcam.library import store
from boardcam.verify.heightmap import HeightMap, stamp_moves

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
M = Machine({"motion": {"accel_xy": 500.0, "accel_z": 250.0, "rapid_xy": 6000.0, "rapid_z": 3000.0, "corner": 0.05}})
TOOL = {"id": "t", "dia": 6.35, "doc": 4.0, "stepover": 2.6, "feed": 2000, "plunge": 500, "ramp": 800, "type": "flat", "corner_r": 0}
CFG = CamSettings({})


def _line(*pts):
    return [a + b + (True,) for a, b in zip(pts, pts[1:])]


def test_long_and_short_move():
    v, a = 50.0, 500.0                                   # 3000 mm/min
    assert total(_line((0, 0, 0), (100, 0, 0)), [3000], M) == pytest.approx(100 / v + v / a)
    assert total(_line((0, 0, 0), (1, 0, 0)), [3000], M) == pytest.approx(2 * math.sqrt(1 / a))      # never reaches the feed


def test_collinear_points_cost_nothing_and_corners_do():
    straight = _line(*[(x, 0, 0) for x in range(0, 101, 10)])
    assert total(straight, [3000] * 10, M) == pytest.approx(total(_line((0, 0, 0), (100, 0, 0)), [3000], M))
    corner = _line((0, 0, 0), (50, 0, 0), (50, 50, 0))
    back = _line((0, 0, 0), (50, 0, 0), (0, 0, 0))
    one = total(straight, [3000] * 10, M)
    stop = 2 * total(_line((0, 0, 0), (50, 0, 0)), [3000], M)
    assert one < total(corner, [3000] * 2, M) < stop
    assert total(back, [3000] * 2, M) == pytest.approx(stop)


def test_rapids_use_the_speed_of_their_axis():
    up = [(0, 0, 0, 0, 0, 100, False)]
    side = [(0, 0, 0, 100, 0, 0, False)]
    assert total(up, [None], M) == pytest.approx(100 / 50.0 + 50.0 / 250.0)
    assert total(side, [None], M) == pytest.approx(100 / 100.0 + 100.0 / 500.0)
    assert durations([(1, 1, 1, 1, 1, 1, True)], [500], M).tolist() == [0.0]


def test_gcode_keeps_a_feed_for_every_move():
    g = GCode()
    g.go(z=5, move="G0")
    g.go(x=1, f=800)
    g.go(x=2, y=2, z=-1, f=500)
    assert g.feeds == [None, 800, 500] and len(g.moves) == 3


def _rough(roughing, region):
    g = GCode()
    ops.op_rough(g, [(CamPocket(region, "1"), 16.0, 6.35)], TOOL, CFG, roughing=roughing)
    return g


COMB = Region([(-40, -30), (40, -30), (40, 30), (24, 30), (24, -6), (8, -6), (8, 30), (-8, 30), (-8, -6), (-24, -6), (-24, 30), (-40, 30)])


@pytest.mark.parametrize("roughing", ["raster", "adaptive"])
def test_rapid_descents_stay_in_cleared_space(roughing):
    g = _rough(roughing, COMB)
    down = [m for m, f in zip(g.moves, g.feeds) if f is None and m[5] < m[2] and m[5] < 0]
    assert len(down) > 5                                  # the pocket makes the bit lift and come back
    assert all(m[:2] == m[3:5] for m in down)
    hits = []
    hm = HeightMap(-45.0, -35.0, 180, 140, 0.5, 0.0)
    stamp_moves(hm, g.moves, TOOL, hits=hits)
    assert max([h[3] for h in hits] or [0.0]) < 0.01


def test_simulation_sees_a_rapid_into_wood():
    hits = []
    hm = HeightMap(-20.0, -20.0, 80, 80, 0.5, 0.0)
    moves = [(-5, 0, -4, 5, 0, -4, True), (0, 0, 5, 0, 0, -3.5, False), (0, 0, 5, 0, 0, -6.0, False), (0, 2, 5, 0, 2, -3.0, False)]
    stamp_moves(hm, moves, TOOL, hits=hits)
    assert [(h[1], pytest.approx(h[3])) for h in hits] == [(0, 2.0), (2, 3.0)]


def test_machine_file_and_its_check():
    lib = store.load(os.path.join(ROOT, "data"))
    assert Machine(lib.machine).accel_xy == 500.0
    bad = dict(lib.machine, motion={"accel_xy": 0})
    assert [e["code"] for e in store.validate_machine(bad)] == ["errors.library.machine_motion"]
    assert store.validate_machine(dict(lib.machine, motion=[1])) and not store.validate_machine(lib.machine)
    assert Machine({}).rapid_z > 0
