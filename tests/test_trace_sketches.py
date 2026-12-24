# -*- coding: utf-8 -*-
"""Tracing of pencil sketches: what is the board, what is the pocket, what is only paper."""

import os

import pytest

cv2 = pytest.importorskip("cv2")
pytest.importorskip("pydantic")
import numpy as np                                                     # noqa: E402
from shapely.geometry import Point, Polygon                            # noqa: E402

from boardcam import trace                                             # noqa: E402

CLOVER = os.path.join(os.path.dirname(__file__), "fixtures", "sketch.jpg")
LEAF = [(450, 420), (520, 500), (680, 515), (600, 610), (700, 740), (570, 700),
        (450, 850), (330, 700), (200, 740), (300, 610), (220, 515), (380, 500)]


def _paper(h=1200, w=900):
    return np.full((h, w, 3), 225, np.uint8)


def _draw(img, pts, color=(70, 70, 70), width=5):
    cv2.polylines(img, [np.array(pts, np.int32)], True, color, width, cv2.LINE_AA)


def _trace(tmp_path, img, size=(200.0, 200.0), rotate=0):
    path = str(tmp_path / "s.png")
    cv2.imwrite(path, img)
    return trace.trace_sketch(path, trace.SketchSpec(size_mm=list(size), rotate_deg=rotate), str(tmp_path / "out"), lang="en")


def _px(res, pts):
    """Part of the drawn figure that the traced outline covers, and the other way round."""
    drawn = Polygon(pts)
    x0, y0, x1, y1 = drawn.bounds
    k = max(x1 - x0, y1 - y0) / 200.0
    got = Polygon([((x0 + x1) / 2 + x * k, (y0 + y1) / 2 - y * k) for x, y in res.outline_pts])
    return got.intersection(drawn).area / got.union(drawn).area


def test_pocket_of_the_clover_is_found_whole_and_survives_rounding():
    ink, norm = trace.extract_ink_mask(trace.load_image(CLOVER, 90))
    outline, mask, _ = trace.find_outer_outline(trace.filter_junk(ink))
    pocket, warnings = trace.find_pocket(ink, norm, outline, mask)
    assert warnings == []
    assert .2 < cv2.contourArea(pocket) / cv2.contourArea(outline) < .35
    for x, y in ((320, 160), (395, 175), (310, 240)):                    # hatched in all three lobes
        assert cv2.pointPolygonTest(pocket, (x, y), False) > 0
    for x, y in ((440, 190), (375, 260), (330, 100)):                    # the rim and the stem
        assert cv2.pointPolygonTest(pocket, (x, y), False) < 0


def test_dark_table_behind_the_paper_is_not_the_board(tmp_path):
    img = _paper()
    img[:140] = 25
    _draw(img, LEAF)
    res = _trace(tmp_path, img)
    assert res.success and not res.pocket_pts and _px(res, LEAF) > .93


def test_ruled_paper_and_the_frame_of_the_blank(tmp_path):
    img = _paper()
    for y in range(60, 1200, 60):
        cv2.line(img, (0, y), (899, y), (205, 160, 120), 3)
    _draw(img, [(120, 300), (780, 306), (776, 960), (126, 954)])
    _draw(img, LEAF)
    res = _trace(tmp_path, img)
    assert res.success and _px(res, LEAF) > .9


def test_thick_line_is_not_a_pocket(tmp_path):
    img = _paper()
    _draw(img, LEAF)
    cv2.line(img, LEAF[4], LEAF[5], (60, 60, 60), 22)
    assert _trace(tmp_path, img).pocket_pts == []


def test_thin_tail_is_cut_off_and_reported(tmp_path):
    img = _paper()
    cv2.circle(img, (350, 600), 220, (70, 70, 70), 5)
    cv2.rectangle(img, (566, 590), (740, 604), (70, 70, 70), 5)
    cv2.circle(img, (780, 600), 45, (70, 70, 70), 5)
    res = _trace(tmp_path, img)
    x = [p[0] for p in res.outline_pts]
    assert any("thinner than" in w for w in res.warnings)
    assert max(x) - min(x) < 160 and res.metrics["outline_width_mm"] < 160
    assert max(x) + min(x) == pytest.approx(0, abs=.01)                    # still in the middle of the blank


def test_pocket_radius_follows_the_width_of_the_pocket():
    def strip(w):
        return list(Polygon([(0, 0), (100, 0), (100, w), (0, w)]).exterior.coords)[:-1]
    assert trace.pocket_radius(list(Point(0, 0).buffer(50).exterior.coords)[:-1])[0] == 11
    r, kept = trace.pocket_radius(strip(23))
    assert r == 11 and kept >= .9
    assert trace.pocket_radius(strip(18)) == (10.5, 0.0)                    # the bowl bit is 19.05 mm wide


def test_long_board_fits_its_long_blank():
    res = trace.TraceResult(outline_pts=[[-45, -75], [45, -75], [45, 75], [-45, 75]])
    res.metrics = {"outline_width_mm": 90.0, "outline_height_mm": 150.0}
    code = trace.generate_scad(res, trace.SketchSpec(size_mm=[90.0, 150.0]))
    assert "blank_x = 130" in code and "blank_y = 190" in code
    assert "size_x + 20 > blank_x || size_y + 20 > blank_y" in code


def test_sizes_read_from_the_sketch():
    read = lambda size, units="mm": trace._spec_from_content(
        '{"rotate_deg": 90, "outline_size_mm": %s, "units_detected": "%s"}' % (size, units), "en")
    assert read("[200, 100]").size_mm == [200, 100]
    assert read("[254, 127]", "inch").size_mm == [254, 127]                # already in mm, not multiplied again
    for nothing in ("null", "[null, null]"):
        spec = read(nothing)
        assert spec.size_mm == [200, 200] and spec.rotate_deg == 90 and any("No size" in a for a in spec.assumptions)


def test_one_known_side_sets_the_scale(tmp_path):
    img = _paper()
    cv2.ellipse(img, (450, 600), (150, 300), 0, 0, 360, (70, 70, 70), 5)
    spec = trace._spec_from_content('{"outline_size_mm": [null, 150]}', "en")
    path = str(tmp_path / "s.png")
    cv2.imwrite(path, img)
    res = trace.trace_sketch(path, spec, str(tmp_path / "out"), lang="en")
    assert res.metrics["outline_height_mm"] == pytest.approx(150, abs=2)
    assert res.metrics["outline_width_mm"] == pytest.approx(75, abs=3)
    assert not any("aspect" in w for w in res.warnings)
