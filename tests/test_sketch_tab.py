# -*- coding: utf-8 -*-
"""The sketch tab: the outline comes from the photo, a model reads only the sizes, both are checked before saving."""

import base64
import http.server
import json
import os
import threading
import urllib.error
import urllib.request
from unittest import mock

import pytest

cv2 = pytest.importorskip("cv2")
import numpy as np                                                     # noqa: E402
from shapely.geometry import Polygon                                   # noqa: E402

from boardcam import sketch, trace_import                              # noqa: E402
from boardcam.jobs.run import build_design                             # noqa: E402
from boardcam.scad.runner import find_openscad                         # noqa: E402
from boardcam.server import make_handler                               # noqa: E402

BOARD = [(200, 200), (700, 200), (700, 900), (200, 900)]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _photo(pocket=True, crop=None):
    img = np.full((1100, 900, 3), 225, np.uint8)
    cv2.polylines(img, [np.array(BOARD, np.int32)], True, (60, 60, 60), 5)
    cv2.fillPoly(img, [np.array([(560, 190), (712, 190), (712, 420)], np.int32)], (225, 225, 225))
    cv2.line(img, (560, 200), (700, 420), (60, 60, 60), 5)
    if pocket:
        for y in range(480, 800, 9):
            cv2.line(img, (300, y), (600, y), (90, 90, 90), 4)
    if crop:
        x0, y0, x1, y1 = crop
        img = img[y0:y1, x0:x1]
    return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1].tobytes()).decode()


@pytest.fixture()
def server(tmp_path):
    for d in ("data", "ui", "locales"):
        os.symlink(os.path.join(ROOT, d), str(tmp_path / d))
    (tmp_path / "shapes").mkdir()
    srv = http.server.HTTPServer(("127.0.0.1", 0), make_handler(str(tmp_path)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def post(path, body):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (srv.server_address[1], path), json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))["error"]
    post.root = tmp_path
    yield post
    srv.shutdown()
    srv.server_close()


def _body(**kw):
    return dict({"image": _photo(), "size": [150, 210], "thickness": 20, "pocket_depth": 10, "rotate": 0, "pocket": True}, **kw)


def _overlap(a, b):
    a, b = Polygon(a), Polygon(b)
    return a.intersection(b).area / a.union(b).area


def test_the_outline_lies_on_the_drawing_and_nothing_is_saved(server):
    status, res = server("/api/sketch/trace", _body())
    drawn = [(200, 200), (560, 200), (700, 420), (700, 900), (200, 900)]
    assert status == 200 and res["errors"] == [] and res["image"] == [900, 1100]
    assert _overlap(res["outline"], drawn) > .97
    assert _overlap(res["pocket"], [(300, 478), (600, 478), (600, 797), (300, 797)]) > .85
    assert res["size"] == [150, 210] and res["cut_size"] == pytest.approx([150, 210], abs=1.5)
    assert res["wall"] == pytest.approx(30, abs=3) and res["pocket_found"]
    assert os.listdir(str(server.root / "shapes")) == []


def test_a_tight_frame_does_not_eat_the_drawing(server):
    crop = (190, 190, 711, 911)                                        # 8 px of paper around the line
    status, res = server("/api/sketch/trace", _body(image=_photo(crop=crop), cropped=True))
    assert status == 200 and res["image"] == [521, 721]
    assert _overlap(res["outline"], [(10, 10), (370, 10), (510, 230), (510, 710), (10, 710)]) > .97


def test_sizes_win_over_the_proportions_of_the_drawing(server):
    stretched = server("/api/sketch/trace", _body(size=[210, 210]))[1]
    assert stretched["cut_size"] == pytest.approx([210, 210], abs=1.5)
    assert abs(1 - stretched["drawn_ratio"]) > .2
    free = server("/api/sketch/trace", _body(size=[150, None]))[1]
    assert free["size"] == pytest.approx([150, 210], abs=3) and free["drawn_ratio"] == pytest.approx(1, abs=.01)


def test_wrong_numbers_are_refused(server):
    for change, code in (({"size": [None, None]}, "number_size"), ({"size": [5, 100]}, "number_size"),
                         ({"size": "200"}, "number_size"), ({"size": [True, 100]}, "number_size"),
                         ({"thickness": None}, "number_thickness"), ({"thickness": 1e9}, "number_thickness"),
                         ({"pocket_depth": 0}, "number_pocket_depth"), ({"rotate": 45}, "rotate"), ({"image": ""}, "no_image")):
        status, err = server("/api/sketch/trace", _body(**change))
        assert (status, err["code"]) == (400, "errors.sketch." + code), change
    assert server("/api/sketch/trace", _body(name="../x", save=True))[1]["code"] == "errors.shape.invalid_chars"
    assert server("/api/sketch/trace", _body(image="AAAA"))[1]["code"] == "errors.shape.trace_failed"


def test_too_deep_a_pocket_is_shown_and_not_saved(server):
    deep = _body(pocket_depth=18, name="deep")
    assert len(server("/api/sketch/trace", deep)[1]["errors"]) == 1
    assert server("/api/sketch/trace", dict(deep, save=True))[0] == 400
    assert os.listdir(str(server.root / "shapes")) == []
    assert server("/api/sketch/trace", dict(deep, pocket=False))[1]["errors"] == []


def test_an_existing_shape_is_replaced_only_on_request(server):
    body = _body(name="board", save=True)
    status, res = server("/api/sketch/trace", body)
    assert (status, res["file"]) == (200, "shapes/board.scad") and '["shape", "board"]' in res["code"]
    path = server.root / "shapes" / "board.scad"
    path.write_text("mine", encoding="utf-8")
    for url in ("/api/sketch/trace", "/api/sketch/process"):
        status, err = server(url, body)
        assert (status, err["code"], path.read_text(encoding="utf-8")) == (409, "errors.sketch.exists", "mine")
    assert server("/api/sketch/trace", dict(body, overwrite=True))[0] == 200
    assert path.read_text(encoding="utf-8").strip() == res["code"].strip()


def test_tracing_sends_nothing(server):
    with mock.patch("boardcam.sketch.urllib.request.urlopen", wraps=urllib.request.urlopen) as sent:
        server("/api/sketch/trace", _body())
    assert all("127.0.0.1" in c[0][0].full_url for c in sent.call_args_list)


@pytest.mark.skipif(not find_openscad(), reason="OpenSCAD is not installed")
def test_the_part_is_what_the_screen_showed(server):
    res = server("/api/sketch/trace", _body(size=[180, 210], name="same", save=True))[1]
    design, _ = build_design(str(server.root), "same", want_stl=False)
    x0, y0, x1, y1 = design.outline.bbox()
    assert [x1 - x0, y1 - y0] == pytest.approx(res["cut_size"], abs=.3)
    assert design.blank.thick == design.thick == 20 and design.pockets[0].depth == 10
    # the photo and the part in one scale: the pocket lies where the red line was
    px = [p[0] for p in res["outline"]]
    py = [p[1] for p in res["outline"]]
    qx0, qy0, qx1, qy1 = design.pockets[0].regions[0].bbox()
    kx, ky = (x1 - x0) / (max(px) - min(px)), (y1 - y0) / (max(py) - min(py))
    shown = [(min(p[0] for p in res["pocket"]) - min(px)) * kx, (max(py) - max(p[1] for p in res["pocket"])) * ky,
             (max(p[0] for p in res["pocket"]) - min(px)) * kx, (max(py) - min(p[1] for p in res["pocket"])) * ky]
    assert [qx0 - x0, qy0 - y0, qx1 - x0, qy1 - y0] == pytest.approx(shown, abs=.5)


def _lines(*shapes, **kw):
    img = np.full((1100, 900, 3), 225, np.uint8)
    for pts in shapes:
        cv2.polylines(img, [np.array(pts, np.int32)], True, (60, 60, 60), 5)
    for y in range(*kw.get("hatch", (0, 0)), 9):
        cv2.line(img, (300, y), (600, y), (90, 90, 90), 4)
    return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", img)[1].tobytes()).decode()


def test_a_rectangle_is_the_board_unless_a_figure_is_drawn_in_it(server):
    figure = [(300, 550), (450, 350), (600, 550), (450, 800)]
    pocket = [(300, 480), (600, 480), (600, 800), (300, 800)]
    for picture, board, frame in ((_lines(BOARD), BOARD, False), (_lines(BOARD, hatch=(480, 800)), BOARD, False),
                                  (_lines(BOARD, pocket, hatch=(480, 800)), BOARD, False),
                                  (_lines(BOARD, figure), figure, True)):
        status, res = server("/api/sketch/trace", _body(image=picture))
        assert status == 200 and _overlap(res["outline"], board) > .94, (res, board)
        assert res["outer_found"] is frame
    # the choice of the user is stronger
    res = server("/api/sketch/trace", _body(image=picture, outer=True))[1]
    assert _overlap(res["outline"], BOARD) > .97 and res["outer_found"]


ANSWER = '{"rotate_deg": %s, "outline_size_mm": %s, "thickness_mm": %s, "pocket_depth_mm": null, ' \
         '"other_features": [{"type": "hole", "d_mm": 20}], "transcription": [{"label": "150", "meaning": "width"}]}'


def test_sizes_are_read_and_the_guessed_ones_are_named():
    with mock.patch.object(sketch, "call_vision", return_value="```json\n" + ANSWER % (-90, "[150, null]", 18) + "\n```"):
        res = sketch.read_sizes("x", "m", {}, "en")
    assert (res["rotate"], res["size"], res["thickness"], res["guessed"]) == (270, [150, 0], 18, ["pocket_depth"])
    assert res["skipped"] == ["hole"] and res["read"][0]["label"] == "150"
    with mock.patch.object(sketch, "call_vision", return_value=ANSWER % (0, "null", "null")):
        res = sketch.read_sizes("x", "m", {}, "en")
    assert res["guessed"] == ["size", "thickness", "pocket_depth"] and res["size"] == [200, 0]


def test_a_bad_answer_is_asked_again_once():
    good = ANSWER % (0, "[150, 200]", 18)
    with mock.patch.object(sketch, "call_vision", side_effect=["I see a board", good]):
        assert sketch.read_sizes("x", "m", {}, "en")["size"] == [150, 200]
    with mock.patch.object(sketch, "call_vision", side_effect=['{"rotate_deg": "up"}', "no"]) as asked:
        with pytest.raises(RuntimeError, match="twice"):
            sketch.read_sizes("x", "m", {}, "en")
    assert asked.call_count == 2


def test_limits_of_the_page_and_of_the_server_are_the_same():
    with open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8") as f:
        page = f.read()
    for ident, field in (("sketch-w", "size"), ("sketch-h", "size"), ("sketch-thick", "thickness"), ("sketch-depth", "pocket_depth")):
        lo, hi = trace_import.LIMITS[field]
        assert 'id="%s" type="number" min="%g" max="%g"' % (ident, lo, hi) in page
