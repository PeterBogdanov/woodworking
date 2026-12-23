# -*- coding: utf-8 -*-
"""Wall pass of a pocket whose contour has sharp corners and long straight edges."""

import math

import pytest
import shapely

from boardcam.cam.pocket import Pocket as CamPocket
from boardcam.geometry.region import Region
from boardcam.verify.analytic import coverage_check


def _box(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


STAR = [((34, 17)[k % 2] * math.cos(math.pi * k / 5 + 0.3), (34, 17)[k % 2] * math.sin(math.pi * k / 5 + 0.3)) for k in range(10)]
SHAPES = {"box": Region(_box(56, 40)), "star": Region(STAR), "island": Region(_box(70, 56), [_box(8, 6)])}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_wall_pass_survives_sharp_corners(name):
    """Whole straight walls used to be dropped when their end was near a sharp corner."""
    pk = CamPocket(SHAPES[name], "1")
    runs, _ = pk.contour_runs(3.175)
    poly = shapely.Polygon(SHAPES[name].outer, SHAPES[name].holes)
    lines = shapely.union_all([shapely.LineString(r) for r in runs])
    assert shapely.distance(shapely.boundary(poly), lines) > 3.175 - 0.1
    fits = shapely.buffer(shapely.buffer(poly, -3.175), 3.175 - 0.05)
    wall = shapely.intersection(shapely.boundary(poly), shapely.buffer(fits, 0.06)).length
    near = shapely.intersection(shapely.boundary(poly), shapely.buffer(lines, 3.175 + 0.05)).length
    assert near > 0.97 * wall


def _coverage(allow, skip=0.0):
    """Roughing of the star with a 6.35 mm bit; skip drops the moves right of this x."""
    pk = CamPocket(SHAPES["star"], "1")
    r = 3.175
    segs = []
    for run in pk.contour_runs(r + allow)[0]:
        segs += [(a, b) for a, b in zip(run, run[1:]) if not skip or max(a[0], b[0]) < skip]
    area = shapely.buffer(shapely.Polygon(STAR), -(r + allow))
    for y in range(-34, 35):
        cut = shapely.intersection(area, shapely.LineString([(-40, y), (40, y)]))
        for part in shapely.get_parts(cut):
            if part.geom_type == "LineString" and part.length and (not skip or part.bounds[2] < skip):
                x0, _, x1, _ = part.bounds
                segs.append(((x0, float(y)), (x1, float(y))))
    return coverage_check(pk, segs, r, allow + 0.01, 1.0, keep=r + allow)


def test_allowance_in_a_sharp_corner_is_not_a_hole():
    _, missed, holes, _ = _coverage(0.6)
    assert missed > 0 and holes == 0


def test_real_hole_is_still_found():
    _, _, holes, worst = _coverage(0.6, skip=10.0)
    assert holes > 5 and worst > 1.2
