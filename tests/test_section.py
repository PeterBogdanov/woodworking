# -*- coding: utf-8 -*-
"""Section of the blank under the top view (boardcam/preview/section.py)."""

import math

import pytest

from boardcam.design.model import Blank, Design, Groove, Hole, Outline, Pocket
from boardcam.geometry.region import Region
from boardcam.preview.section import section


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _design(pockets=(), holes=(), grooves=(), outline=None, blank=(200.0, 100.0, 20.0), thick=20.0):
    """The part is 160 x 60 in the middle of the blank: X 20..180, Y 20..80 from the corner."""
    outline = outline or Outline("polygon", region=Region(_rect(-80, -30, 80, 30)))
    return Design("probe", "cut", Blank(*blank), thick, outline, pockets, holes, grooves)


def _pocket(x0, y0, x1, y1, depth, r=0.0, holes=()):
    return Pocket("p", [Region(_rect(x0, y0, x1, y1), holes)], depth, r)


def _area(polygon):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(polygon, polygon[1:] + polygon[:1]))) / 2.0


def _depth(polygon, x):
    """Depth of the top line at x; the polygon ends with the two corners of its bottom."""
    top = polygon[:-2]
    for (x1, z1), (x2, z2) in zip(top, top[1:]):
        if x1 <= x <= x2 and x2 > x1:
            return -(z1 + (z2 - z1) * (x - x1) / (x2 - x1))
    raise AssertionError(x)


def test_plain_part_and_the_rest_of_the_blank():
    s = section(_design())
    assert (s["y"], s["size"], s["thick"], s["top"], s["levels"]) == (50.0, [200.0, 100.0], 20.0, 0.0, [])
    assert s["part"] == [[[20.0, 0.0], [180.0, 0.0], [180.0, -20.0], [20.0, -20.0]]]
    assert s["blank"] == [[0.0, 20.0], [180.0, 200.0]]


def test_flat_pocket_is_exact():
    s = section(_design([_pocket(-50, -20, 50, 20, 12)]))
    assert s["part"] == [[[20, 0], [50, 0], [50, -12], [150, -12], [150, 0], [180, 0], [180, -20], [20, -20]]]
    assert s["levels"] == [12.0]


def test_floor_radius_is_a_quarter_circle():
    r, depth = 3.0, 12.0
    s = section(_design([_pocket(-50, -20, 50, 20, depth, r)]))
    part, = s["part"]
    assert [50.0, 0.0] in part and [50.0, -(depth - r)] in part             # straight wall down to the radius
    left = [p for p in part if 50 < p[0] < 53]
    assert len(left) > 8
    for x, z in left:                                                       # the centre is at X 53, Z -9
        assert math.hypot(x - 53.0, z + 9.0) == pytest.approx(r, abs=2e-3)
    assert _depth(part, 53.0) == pytest.approx(depth, abs=2e-3) and _depth(part, 100.0) == depth
    assert _area(part) == pytest.approx(160 * 20 - (100 * depth - 2 * r * r * (1 - math.pi / 4)), abs=0.05)


def test_line_close_to_a_wall_runs_over_the_radius():
    """1 mm from the wall along X the floor is not reached yet: the distance is measured in the plane, not along the line."""
    s = section(_design([_pocket(-50, -20, 50, 20, 12, 3.0)]), y=50 + 19)
    deep = 12 - 3 + math.sqrt(9 - 4)
    assert _depth(s["part"][0], 100.0) == pytest.approx(deep, abs=2e-3)
    assert s["levels"] == [round(deep, 2)]


def test_two_compartments_and_an_island():
    two = section(_design([_pocket(-70, -20, -10, 20, 8), _pocket(10, -20, 70, 20, 14)]))
    assert two["levels"] == [8.0, 14.0]
    assert [_depth(two["part"][0], x) for x in (60, 100, 140)] == [8, 0, 14]
    island = section(_design([_pocket(-70, -20, 70, 20, 10, holes=[_rect(-10, -10, 10, 10)])]))
    assert [_depth(island["part"][0], x) for x in (60, 100, 140)] == [10, 0, 10]


def test_holes():
    through = Hole("h", (0, 0), 10, True)
    s = section(_design(holes=[through]))
    assert [(min(x for x, _ in p), max(x for x, _ in p)) for p in s["part"]] == [(20, 95), (105, 180)]
    assert s["levels"] == []                                               # no floor there
    off = section(_design(holes=[through]), y=53)                          # chord of the circle at 3 mm: 4 mm each way
    assert [(min(x for x, _ in p), max(x for x, _ in p)) for p in off["part"]] == [(20, 96), (104, 180)]
    assert len(section(_design(holes=[through]), y=56)["part"]) == 1
    blind = section(_design(holes=[Hole("h", (0, 0), 10, False, 7)]))
    assert len(blind["part"]) == 1 and blind["levels"] == [7.0] and _depth(blind["part"][0], 100) == 7
    deeper = section(_design([_pocket(-50, -20, 50, 20, 12)], [through]))  # a hole in the floor of a pocket
    assert len(deeper["part"]) == 2 and deeper["levels"] == [12.0]


@pytest.mark.parametrize("groove", [
    Groove("g", "circle", dia=40, depth=2, tool_corner_r=5),
    Groove("g", "polygon", path=_rect(-20, -20, 20, 20), depth=2, tool_corner_r=5),
])
def test_groove_is_an_arc_of_the_ball(groove):
    s = section(_design(grooves=[groove]))
    part, = s["part"]
    half = math.sqrt(25 - 9)
    assert s["levels"] == [2.0]
    for mid in (80, 120):
        assert [_depth(part, mid + d) for d in (-half - 0.1, 0, half + 0.1)] == pytest.approx([0, 2, 0], abs=5e-3)
        assert _depth(part, mid + 3) == pytest.approx(2 - 5 + 4, abs=5e-3)


def test_line_misses_the_part_or_the_blank():
    s = section(_design([_pocket(-50, -20, 50, 20, 12)]), y=10)
    assert (s["part"], s["blank"], s["levels"]) == ([], [[0.0, 200.0]], [])
    assert section(_design(), y=-40)["y"] == 0.0 and section(_design(), y=400)["y"] == 100.0


def test_round_part_and_a_part_of_two_pieces():
    s = section(_design(outline=Outline("circle", dia=100), blank=(120, 120, 20)), y=60 + 30)
    assert s["blank"] == [[0.0, 20.0], [100.0, 120.0]]                     # half the chord at 30 mm is 40 mm
    u = Region([(-80, -30), (80, -30), (80, 30), (40, 30), (40, -10), (-40, -10), (-40, 30), (-80, 30)])
    s = section(_design(outline=Outline("polygon", region=u)))
    assert len(s["part"]) == 2 and s["blank"] == [[0.0, 20.0], [60.0, 140.0], [180.0, 200.0]]


def test_thicker_blank_stands_above_the_part():
    s = section(_design(blank=(200.0, 100.0, 23.5)))
    assert s["top"] == 3.5 and max(z for _, z in s["part"][0]) == 0.0
