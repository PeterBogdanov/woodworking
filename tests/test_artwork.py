# -*- coding: utf-8 -*-
"""SVG and DXF drawings for V-carving: reading, storage, jobs, HTTP upload."""

import base64
import http.server
import json
import math
import os
import random
import threading
import urllib.error
import urllib.request

import pytest

from boardcam.cam import vcarve
from boardcam.cam.gcode import GCode
from boardcam.cam.settings import CamSettings
from boardcam.design import artwork
from boardcam.jobs.dirs import save_artwork, user_art_dir
from boardcam.jobs.jobfile import JobError, load_job, validate_job
from boardcam.jobs.run import build_engravings, run_job
from boardcam.library import store
from boardcam.scad.runner import find_openscad

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MM2 = artwork.PX ** 2
needs_openscad = pytest.mark.skipif(find_openscad() is None, reason="OpenSCAD is not installed")


def _svg(body, attrs='viewBox="0 0 100 100"', head=""):
    return ('%s<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" %s>%s</svg>'
            % (head, attrs, body)).encode("utf-8")


def _px(body, **kw):
    """Area in squared user units."""
    return artwork.parse(_svg(body, **kw), "a.svg")[0].area / MM2


def _dxf(*ents, **kw):
    head = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n%d\n0\nENDSEC\n" % kw["units"] if "units" in kw else ""
    blocks = "0\nSECTION\n2\nBLOCKS\n%s0\nENDSEC\n" % kw["blocks"] if "blocks" in kw else ""
    return (head + blocks + "0\nSECTION\n2\nENTITIES\n" + "".join(ents) + "0\nENDSEC\n0\nEOF\n").encode("ascii")


def _ent(kind, *pairs):
    return "0\n%s\n8\n0\n" % kind + "".join("%s\n%s\n" % p for p in pairs)


def _line(a, b, c, d):
    return _ent("LINE", (10, a), (20, b), (11, c), (21, d))


def _box(x0, y0, x1, y1, *bulges):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pairs = [(90, 4), (70, 1)]
    for i, (x, y) in enumerate(pts):
        pairs += [(10, x), (20, y)] + ([(42, bulges[i])] if bulges else [])
    return _ent("LWPOLYLINE", *pairs)


@pytest.mark.parametrize("body, area", [
    ('<path d="M0,0 H100 V100 H0 Z M20,20 H80 V80 H20 Z"/>', 10000),                       # nonzero, same direction
    ('<path d="M0,0 H100 V100 H0 Z M20,20 V80 H80 V20 Z"/>', 6400),
    ('<path fill-rule="evenodd" d="M0,0 H100 V100 H0 Z M20,20 H80 V80 H20 Z"/>', 6400),
    ('<rect width="100" height="100" fill="#fff"/><path d="M30 30h40v40h-40z"/>', 1600),    # white background
    ('<rect width="60" height="60"/><rect width="20" height="20" fill="white"/>', 3200),    # white on black
    ('<rect width="60" height="60" fill="#fefefe"/>', 3600),                                # white logo alone
    ('<circle cx="50" cy="50" r="40"/>', math.pi * 1600),
    ('<path d="M10 50 a40 40 0 1 1 80 0 a40 40 0 1180 0z M10 50"/>', None),                 # flags glued to numbers
    ('<circle cx="50" cy="50" r="40" fill="none" stroke="#000" stroke-width="4"/>', math.pi * (42 ** 2 - 38 ** 2)),
    ('<path d="M10,10 H90" fill="none" stroke="black" stroke-width="6"/>', 480),
    ('<g transform="translate(5 5) scale(2)"><rect width="10" height="10"/></g>', 400),
    ('<defs><rect id="r" width="10" height="10"/></defs><use xlink:href="#r"/><use href="#r" x="50"/>', 200),
    ('<style>.w{fill:#fff} rect{fill:red}</style><rect width="50" height="50"/><rect class="w" width="10" height="50"/>', 2000),
    ('<rect width="10" height="10"/><rect x="50" width="10" height="10" style="display:none"/>', 100),
    ('<rect width="10mm" height="10mm"/>', 100 / MM2),
    ('<rect width="10" height="10" fill-opacity="50%"/>', 100),
])
def test_svg_areas(body, area):
    got = _px(body)
    if area is None:
        assert got > 0
    else:
        assert got == pytest.approx(area, rel=0.003)


def test_svg_curves_and_orientation():
    geom, _ = artwork.parse(_svg('<path d="M0 0 Q50 100 100 0 Z"/>', 'width="100mm" height="100mm" viewBox="0 0 100 100"'), "a.svg")
    assert geom.area == pytest.approx(100 * 50 * 2 / 3, rel=0.002)
    assert geom.bounds == pytest.approx((0, -50, 100, 0), abs=0.05)             # Y down in the file, up in the part


def test_svg_reports_what_is_lost():
    geom, notes = artwork.parse(_svg('<rect width="9" height="9"/><text>A</text><text>B</text>'), "a.svg")
    assert notes == [("artwork.lost.text", {"n": 2})]
    with pytest.raises(artwork.ArtworkError) as e:                               # the background must not become the logo
        artwork.parse(_svg('<rect width="99" height="99" fill="white"/><text>A</text>'), "a.svg")
    assert e.value.code == "errors.art.text"


BOMB = '<!DOCTYPE svg [<!ENTITY a "aaaa"><!ENTITY b "%s">]>' % ("&a;" * 50)
NEST = "".join('<g id="g%d">%s</g>' % (i, '<use href="#g%d"/>' % (i - 1) * 10 if i else '<rect width="1" height="1"/>')
               for i in range(9))


@pytest.mark.parametrize("data, name, code", [
    (b"not xml", "a.svg", "errors.art.read"),
    (b"<html/>", "a.svg", "errors.art.read"),
    (_svg("<g/>"), "a.svg", "errors.art.empty"),
    (_svg('<rect width="9" height="9"/>', head=BOMB), "a.svg", "errors.art.read"),
    (_svg(NEST), "a.svg", "errors.art.complex"),
    (b" " * (artwork.MAX_BYTES + 1), "a.svg", "errors.art.big"),
    (b"x", "a.png", "errors.art.type"),
    (b"AutoCAD Binary DXF\r\n\x1a\x00", "a.dxf", "errors.art.binary_dxf"),
    (b"a\nb\n", "a.dxf", "errors.art.read"),
    (_dxf(), "a.dxf", "errors.art.empty"),
    (_dxf(_line(0, 0, 40, 0), _line(40, 0, 40, 30)), "a.dxf", "errors.art.open"),
])
def test_bad_files(data, name, code):
    with pytest.raises(artwork.ArtworkError) as e:
        artwork.parse(data, name)
    assert e.value.code == code


def test_illustrator_entities_are_accepted():
    head = '<!DOCTYPE svg [<!ENTITY ns_svg "http://www.w3.org/2000/svg">]>'
    assert _px('<rect width="9" height="9"/>', head=head) == pytest.approx(81)


CIRCLE = _ent("CIRCLE", (10, 50), (20, 25), (40, 15))
BLOCK = "0\nBLOCK\n2\nB\n10\n0\n20\n0\n" + _box(0, 0, 10, 10) + "0\nENDBLK\n"
SPLINE = _ent("SPLINE", (71, 2), *[(40, k) for k in (0, 0, 0, 1, 1, 1)]
              + [p for x, y in ((0, 0), (50, 100), (100, 0)) for p in ((10, x), (20, y))])


@pytest.mark.parametrize("data, area", [
    (_dxf(_box(0, 0, 100, 50), CIRCLE), 5000 - math.pi * 225),
    (_dxf(_box(0, 0, 100, 50), _box(0, 0, 100, 50)), 5000),                                 # drawn twice
    (_dxf(_box(0, 0, 40, 20, 0, 1, 0, 1)), 800 + math.pi * 100),                            # slot from bulges
    (_dxf(_line(0, 0, 40, 0), _line(0, 30, 0, 0), _line(40, 30, 40, 0), _line(0, 30, 40, 30)), 1200),
    (_dxf(_line(0, 0, 40, 0), _ent("ARC", (10, 20), (20, 0), (40, 20), (50, 0), (51, 180))), math.pi * 200),
    (_dxf(_ent("ELLIPSE", (10, 0), (20, 0), (11, 20), (21, 0), (40, 0.5), (41, 0), (42, 2 * math.pi))), math.pi * 200),
    (_dxf(SPLINE, _line(0, 0, 100, 0)), 100 * 50 * 2 / 3),
    (_dxf(_box(0, 0, 1, 1), units=1), 25.4 ** 2),
    (_dxf(_ent("INSERT", (2, "B"), (10, 5), (20, 5), (41, 2), (42, 3), (50, 30)), blocks=BLOCK), 600),
])
def test_dxf_areas(data, area):
    geom, notes = artwork.parse(data, "a.dxf")
    assert geom.area == pytest.approx(area, rel=0.003) and not notes


def test_dxf_reports_open_lines_and_unknown_objects():
    _, notes = artwork.parse(_dxf(_box(0, 0, 9, 9), _line(20, 0, 30, 0), _ent("TEXT", (1, "A"))), "a.dxf")
    assert notes == [("artwork.lost.open", {"n": 1}), ("artwork.lost.entities", {"list": "TEXT: 1"})]


def test_place_sets_height_centre_and_angle():
    geom, _ = artwork.parse(_dxf(_box(0, 0, 40, 10)), "a.dxf")
    box = artwork.place(geom, 20, 5, -3)[0].bbox()
    assert box == pytest.approx((-35, -13, 45, 7), abs=0.01)
    box = artwork.place(geom, 20, 5, -3, 90)[0].bbox()
    assert box == pytest.approx((-5, -43, 15, 37), abs=0.01)


def test_save_keeps_old_files_and_stays_in_the_folder(tmp_path):
    d = str(tmp_path / "artwork")
    assert save_artwork("logo.SVG", b"1", d) == "logo.svg"
    assert save_artwork("logo.svg", b"1", d) == "logo.svg"
    assert save_artwork("logo.svg", b"2", d) == "logo-2.svg"
    assert (tmp_path / "artwork" / "logo.svg").read_bytes() == b"1"
    for name in ("../../x y.svg", "..\\up.dxf", ".svg.dxf", "Мой логотип (1).svg", "a" * 300 + ".svg"):
        fn = save_artwork(name, b"3", d)
        assert os.path.isfile(os.path.join(d, fn))
        validate_job({"name": "a", "shape": "tray", "options": {"engrave": [{"file": fn, "size": 20}]}})
    assert os.listdir(str(tmp_path)) == ["artwork"]
    assert user_art_dir("/x/jobs") == "/x/artwork"


@pytest.mark.parametrize("fn", ["../a.svg", "/a.svg", "a/b.svg", ".a.svg", "a.png", "a.svg\n", "", None, 5])
def test_bad_file_names_are_rejected(fn):
    with pytest.raises(JobError):
        validate_job({"name": "a", "shape": "tray", "options": {"engrave": [{"file": fn, "size": 20}]}})


RING = _svg('<circle cx="50" cy="50" r="40" fill="none" stroke="#000" stroke-width="10"/><text>x</text>')


def test_missing_file_is_named(tmp_path):
    with pytest.raises(artwork.ArtworkError) as e:
        build_engravings([{"file": "no.svg", "size": 20}], str(tmp_path), art_dir=str(tmp_path))
    assert e.value.code == "errors.art.missing" and "no.svg" in str(e.value)


@pytest.mark.parametrize("seed", [1, 4])
def test_tangled_strokes_are_not_gouged(seed):
    """Crossing curves leave sharp wedges side by side: a branch must not run to the tip of its neighbour."""
    rnd = random.Random(seed)
    curves = "".join('<path d="M%f %f C%f %f %f %f %f %f" fill="none" stroke="#000" stroke-width="%f"/>'
                     % (tuple(rnd.uniform(0, 200) for _ in range(8)) + (rnd.uniform(2, 8),)) for _ in range(20))
    regions = artwork.place(artwork.parse(_svg(curves), "a.svg")[0], 45)
    tool = {"angle": 60, "doc": 1.5, "plunge": 200, "feed": 1200, "dia": 9.525, "loc": 7.62}
    g = GCode()
    for region in regions:
        vcarve.cut_region(g, vcarve.medial_axis(region), 0.0, tool, CamSettings({}))
    over, left = vcarve.check(regions, 0.0, g.moves, tool)
    assert over < 0.03 and left < 0.01


@needs_openscad
def test_job_with_a_logo(tmp_path):
    fn = save_artwork("ring.svg", RING, str(tmp_path / "art"))
    job = load_job(os.path.join(ROOT, "jobs", "tray-1-1.json"))
    job["options"].update(engrave=[{"file": fn, "size": 30}], keepouts=[])
    _, plan, res = run_job(job, ROOT, store.load(os.path.join(ROOT, "data")), out_root=str(tmp_path / "out"),
                           art_dir=str(tmp_path / "art"))
    assert plan.ok, [m.text for m in plan.refusals]
    assert res.ok, res.report
    assert "drawing ring.svg" in res.report
    assert [m.code for m in plan.notes if m.code.startswith("artwork.")] == ["artwork.lost.text"]


@pytest.fixture
def server(tmp_path):
    from boardcam.server import make_handler
    httpd = http.server.HTTPServer(("127.0.0.1", 0), make_handler(ROOT, user_jobs_dir=str(tmp_path / "jobs")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def _post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_upload(server, tmp_path):
    data = "data:image/svg+xml;base64," + base64.b64encode(RING).decode("ascii")
    status, res = _post(server + "/api/artwork", {"name": "ring.svg", "data": data})
    assert status == 200 and res["file"] == "ring.svg"
    assert res["height"] == pytest.approx(90 * artwork.PX, abs=0.05)
    assert res["notes"] == [{"code": "artwork.lost.text", "params": {"n": 1, "name": "ring.svg"}}]
    assert (tmp_path / "artwork" / "ring.svg").read_bytes() == RING
    status, res = _post(server + "/api/artwork", {"name": "x.svg", "data": base64.b64encode(b"junk").decode("ascii")})
    assert status == 400 and res["error"]["code"] == "errors.art.read"
    assert os.listdir(str(tmp_path / "artwork")) == ["ring.svg"]
    assert _post(server + "/api/artwork", {"name": "x.svg"})[0] == 400
