# -*- coding: utf-8 -*-
"""SVG and DXF contours as a part: outline, pockets, islands."""

import math
import os

import pytest
import shapely

from boardcam.design import artwork, drawing
from boardcam.jobs import run as runmod
from boardcam.library import store
from boardcam.scad.runner import find_openscad
from boardcam.selection import rules

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
needs_openscad = pytest.mark.skipif(find_openscad() is None, reason="OpenSCAD is not installed")

BOARD = """<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="150mm" viewBox="0 0 200 150">
<rect width="200" height="150" fill="white"/>
<g fill="none" stroke="black"><rect x="10" y="10" width="180" height="130"/>
<rect x="30" y="30" width="60" height="90"/><circle cx="140" cy="75" r="35"/>
<circle cx="140" cy="75" r="10" stroke="red"/></g></svg>"""


def _svg(body, box="0 0 100 100"):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="%s">%s</svg>' % (box, body)).encode()


def _parts(data, name="a.svg"):
    rings, notes = artwork.contours(data, name)
    return drawing.split(rings) + (notes,)


def _dxf(lines):
    body = "".join("0\nLINE\n8\n0\n10\n%s\n20\n%s\n11\n%s\n21\n%s\n" % ln for ln in lines)
    return ("0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n%s0\nENDSEC\n0\nEOF\n" % body).encode()


def _box(x0, y0, x1, y1):
    p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [p[k] + p[(k + 1) % 4] for k in range(4)]


def test_nesting_gives_outline_pockets_and_island():
    outline, pockets, notes = _parts(BOARD.encode())
    assert outline.area == pytest.approx(180 * 130, abs=1e-3)          # the line itself, not its painted width
    assert not notes
    assert [len(p.interiors) for p in pockets] == [0, 1]
    assert pockets[0].area == pytest.approx(60 * 90, abs=1e-3)
    assert pockets[1].area == pytest.approx(math.pi * (35 ** 2 - 10 ** 2), rel=2e-3)


def test_colour_does_not_matter_but_a_white_hole_is_a_pocket():
    outline, pockets, _ = _parts(_svg('<rect width="100" height="100"/><circle cx="50" cy="50" r="20" fill="#fff"/>'))
    assert outline.area == pytest.approx(1e4) and len(pockets) == 1


def test_svg_is_not_mirrored():
    outline, pockets, _ = _parts(_svg('<rect width="100" height="100"/><rect x="10" y="10" width="20" height="10" fill="red"/>'))
    out, inner = drawing.fit(outline, pockets, None)
    x0, y0, x1, y1 = inner[0].bounds
    assert x1 < 0 < y0                                                 # top left in the drawing, top left on the part


def test_dxf_lines_are_joined_into_contours():
    outline, pockets, notes = _parts(_dxf(_box(0, 0, 120, 80) + _box(20, 20, 60, 60)), "a.dxf")
    assert outline.area == pytest.approx(9600) and pockets[0].area == pytest.approx(1600)


@pytest.mark.parametrize("body,code", [
    ('<rect width="40" height="40"/><rect x="50" width="40" height="40"/>', "errors.shape.drawing_parts"),
    ('<rect width="60" height="60"/><rect x="50" y="20" width="30" height="20"/>', "errors.shape.drawing_cross"),
    ('<path d="M0 0 L50 50 L50 0 L0 50 Z"/>', "errors.shape.drawing_loop")])
def test_ambiguous_drawings_are_refused(body, code):
    with pytest.raises(drawing.DrawingError) as e:
        _parts(_svg(body))
    assert e.value.code == code


def test_size_thickness_and_pockets_switch():
    code, info = drawing.build(BOARD.encode(), "b.svg", "b", size=[90.0, 90.0], thickness=12, pocket_depth=5)
    assert info["size"] == [90.0, 65.0] and info["pockets"] == 2 and info["wall"] == pytest.approx(7.5, abs=0.01)
    code, info = drawing.build(BOARD.encode(), "b.svg", "b", with_pocket=False)
    assert info["size"] == [180.0, 130.0] and (info["pockets"], info["skipped"]) == (0, 2)
    assert '["features", []]' in code
    with pytest.raises(drawing.DrawingError):
        drawing.build(BOARD.encode(), "b.svg", "b", thickness=8, pocket_depth=7)


@needs_openscad
@pytest.mark.parametrize("floor_r", [0, 6.35])
def test_drawing_becomes_a_part_and_passes_the_height_map(tmp_path, floor_r):
    os.makedirs(str(tmp_path / "shapes"))
    code, _ = drawing.build(BOARD.encode(), "b.svg", "b", thickness=18, pocket_depth=8)
    with open(str(tmp_path / "shapes" / "b.scad"), "w", encoding="utf-8") as f:
        f.write(code)
    lib = store.load(os.path.join(ROOT, "data"))
    job = {"name": "b", "shape": "b", "material": None, "overrides": {"floor_r": floor_r, "size_x": 198.0, "size_y": 143.0},
           "tools": {}, "options": {}}
    design, plan, res = runmod.run_job(job, str(tmp_path), lib)
    assert res is not None, [m.text for m in plan.refusals]
    assert res.ok, res.report
    x0, y0, x1, y1 = design.outline.bbox()
    assert (x1 - x0, y1 - y0) == (pytest.approx(198.0, abs=0.02), pytest.approx(143.0, abs=0.02))
    assert len(design.pockets[0].regions) == 2 and design.derived["wall_min"] == pytest.approx(15.0 * 1.1, abs=0.02)


def test_server_writes_the_shape_and_explains_a_refusal(tmp_path):
    import base64
    import http.server
    import json
    import threading
    import urllib.error
    import urllib.request
    from boardcam.server import make_handler
    httpd = http.server.HTTPServer(("127.0.0.1", 0), make_handler(str(tmp_path), user_jobs_dir=str(tmp_path / "jobs")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def post(svg, **kw):
        body = dict({"image": "data:image/svg+xml;base64," + base64.b64encode(svg).decode(), "filename": "b.SVG",
                     "name": "b", "size": "", "thickness": "18", "pocket_depth": "0", "pocket": True}, **kw)
        req = urllib.request.Request("http://127.0.0.1:%d/api/shapes/import" % httpd.server_port,
                                     json.dumps(body).encode(), {"Content-Type": "application/json", "Accept-Language": "en"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    try:
        res = post(BOARD.encode())
        assert res["size"] == [180.0, 130.0] and res["pockets"] == 2 and res["notes"] == []
        assert "pocket_depth = 7.2;" in (tmp_path / "shapes" / "b.scad").read_text(encoding="utf-8")
        with pytest.raises(urllib.error.HTTPError) as e:
            post(_svg('<rect width="40" height="40"/><rect x="50" width="40" height="40"/>'), name="c")
        assert e.value.code == 400 and b"drawing" in e.value.read()
        assert not (tmp_path / "shapes" / "c.scad").exists()
    finally:
        httpd.shutdown()
        httpd.server_close()
