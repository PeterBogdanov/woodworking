# -*- coding: utf-8 -*-
"""Thumbnails: the drawing, the cache and its key, the route, the pictures of runs, the bits drawn by the page."""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import HTTPServer

import pytest

from boardcam.design.model import Blank, Design, Engraving, Groove, Hole, Message, Outline, Pocket
from boardcam.geometry.polyline import circle_points
from boardcam.geometry.region import Region
from boardcam.jobs import run as runmod
from boardcam.jobs.dirs import JobDirs
from boardcam.preview import thumbs as thumbsmod
from boardcam.preview.thumbs import ThumbError, Thumbs, design_svg
from boardcam.scad import runner

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
needs_openscad = pytest.mark.skipif(runner.find_openscad() is None, reason="OpenSCAD is not installed")
SQUARE = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">%s<rect width="10" height="10"/></svg>'


def _box(w, h, cx=0.0, cy=0.0):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def _design(w=80.0, h=40.0, **kw):
    return Design("probe", "x", Blank(100.0, 60.0, 12.0), 12.0, Outline("polygon", region=Region(_box(w, h))), **kw)


def _fills(svg):
    return re.findall(r'fill="(#\w+|none)"', svg)


# ----------------------------------------------------------------- drawing ---

def test_every_feature_is_drawn_and_nothing_else():
    d = _design(pockets=[Pocket("p", [Region(_box(40, 20), [_box(5, 5)])], 5.0, 0.0)],
                holes=[Hole("h", (30, 0), 8.0, True), Hole("b", (-30, 0), 8.0, False, 5.0)],
                grooves=[Groove("g", "polygon", path=_box(70, 34), depth=2.0, tool_corner_r=3.0)],
                engravings=[Engraving("t", "I", [Region(_box(2, 10))])])
    svg = design_svg(d)
    root = ET.fromstring(svg)
    assert {e.tag.rpartition("}")[2] for e in root} == {"path"}               # no text, axes or background
    assert _fills(svg) == [thumbsmod.PART, thumbsmod.POCKET, thumbsmod.POCKET, "none", thumbsmod.DARK]
    assert [e.get("d").count("M") for e in root] == [2, 1, 2, 1, 1]           # a hole in the part, an island in the pocket
    assert root.get("viewBox") == "-14 -14 1028 528"                          # the part fills the picture, 80 x 40 mm


def test_a_detailed_part_stays_small():
    dots = [Region(circle_points((x * 1.5 - 60, y * 1.5 - 60), 0.6, 0.002)) for x in range(80) for y in range(80)]
    svg = design_svg(_design(150.0, 150.0, engravings=[Engraving("t", "dots", dots)]))
    ET.fromstring(svg)
    assert len(svg) <= thumbsmod.MAX_BYTES


# ------------------------------------------------------------------- cache ---

@pytest.fixture
def world(tmp_path, monkeypatch):
    """-> (Thumbs, application root, list of drawn jobs): OpenSCAD is replaced, a shape file says what it "builds"."""
    monkeypatch.setenv("BOARDCAM_DATA_DIR", str(tmp_path / "data"))
    app = tmp_path / "app"
    for d in ("shapes", "jobs", "art"):
        (app / d).mkdir(parents=True)
    drawn = []

    def design_for_job(job, root, lib, openscad=None, want_stl=True, art_dir=None):
        drawn.append(job)
        assert not want_stl
        text = (app / "shapes" / (job["shape"] + ".scad")).read_text()
        if text == "crash":
            raise runner.OpenScadError("Compiling\nERROR: no such module")
        return _design(messages=[Message("error", "design.msg.feature_empty", params={"fid": 1})] if text == "empty" else []), None
    monkeypatch.setattr(runmod, "design_for_job", design_for_job)
    monkeypatch.setattr(Thumbs, "_openscad", lambda self: None)
    (app / "shapes" / "tray.scad").write_text("good")
    (app / "shapes" / "tray.json").write_text("{}")
    (app / "art" / "leaf.svg").write_text(SQUARE % "")
    return Thumbs(str(app), JobDirs(str(app / "jobs"), str(tmp_path / "jobs")), str(app / "art")), app, drawn


def _save(app, name="j", **job):
    (app / "jobs" / (name + ".json")).write_text(json.dumps(dict({"name": name, "shape": "tray"}, **job)))


def test_the_second_request_does_not_draw(world):
    thumbs, app, drawn = world
    _save(app)
    first = thumbs.job("j", None)
    assert first.startswith("<svg") and thumbs.job("j", None) == first and len(drawn) == 1
    assert Thumbs(str(app), thumbs.jobs, thumbs.art_dir).job("j", None) == first and len(drawn) == 1      # after a restart
    _save(app, "copy", notes="other words", material="walnut")                # the part is the same
    assert thumbs.job("copy", None) == first and len(drawn) == 1


@pytest.mark.parametrize("change", [
    lambda t, app: (app / "shapes" / "tray.scad").write_text("good "),
    lambda t, app: (app / "shapes" / "tray.json").write_text('{"parameterSets": {}}'),
    lambda t, app: (app / "art" / "leaf.svg").write_text(SQUARE % "<!-- -->"),
    lambda t, app: _save(app, options={"engrave": [{"file": "leaf.svg", "size": 21}]}),
    lambda t, app: _save(app, overrides={"width": 5}, options={"engrave": [{"file": "leaf.svg", "size": 20}]}),
    lambda t, app: setattr(t, "version", "other"),
], ids=["shape", "presets", "drawing", "engraving", "override", "version"])
def test_the_key_covers_what_the_picture_depends_on(world, change):
    thumbs, app, drawn = world
    _save(app, options={"engrave": [{"file": "leaf.svg", "size": 20}]})
    thumbs.job("j", None)
    thumbs.job("j", None)
    assert len(drawn) == 1
    change(thumbs, app)
    thumbs.job("j", None)
    assert len(drawn) == 2


def test_the_cache_is_bounded_and_drops_what_was_not_shown(world, monkeypatch):
    thumbs, app, drawn = world
    monkeypatch.setattr(thumbsmod, "KEEP", 3)
    now = time.time()
    for i in range(6):
        _save(app, "j%d" % i, overrides={"n": i})
        thumbs.job("j%d" % i, None)
        for k, fn in enumerate(sorted(os.listdir(thumbs.dir), key=lambda f: os.path.getmtime(os.path.join(thumbs.dir, f)))):
            os.utime(os.path.join(thumbs.dir, fn), (now - 100 + k,) * 2)       # clear order of age
        thumbs.job("j0", None)                                                  # shown all the time
    assert len(os.listdir(thumbs.dir)) == 3 and len(drawn) == 6
    thumbs.job("j1", None)
    assert len(drawn) == 7


def test_a_job_that_does_not_build(world):
    thumbs, app, drawn = world
    _save(app)
    for text, code, word in (("empty", "design.msg.feature_empty", "1"), ("crash", "error", "ERROR: no such module")):
        (app / "shapes" / "tray.scad").write_text(text)
        n = len(drawn)
        for _ in range(3):
            with pytest.raises(ThumbError) as e:
                thumbs.job("j", None)
            assert e.value.reason.code == code and word in e.value.reason.resolved("en")
        assert len(drawn) == n + 1                                              # a failure is not built again and again
    assert not os.path.isdir(thumbs.dir)
    (app / "shapes" / "tray.scad").write_text("good")
    assert thumbs.job("j", None).startswith("<svg")


def test_one_drawing_at_a_time(world, monkeypatch):
    thumbs, app, drawn = world
    inside, most = [], []

    def draw(job, lib):
        inside.append(1)
        most.append(len(inside))
        time.sleep(0.02)
        inside.pop()
        return "<svg/>"
    monkeypatch.setattr(thumbs, "_draw", draw)
    threads = [threading.Thread(target=thumbs.shape, args=("tray", "p%d" % (i % 4))) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most == [1] * 4


def test_openscad_is_asked_for_its_version_once(tmp_path, monkeypatch):
    monkeypatch.setenv("BOARDCAM_DATA_DIR", str(tmp_path))
    made, exe = [], tmp_path / "openscad"
    exe.write_text("1")
    monkeypatch.setattr(runner, "find_openscad", lambda: str(exe))
    monkeypatch.setattr(runner, "OpenScad", lambda: made.append(1) or len(made))
    t = Thumbs(ROOT, JobDirs(str(tmp_path), str(tmp_path)), str(tmp_path))
    assert (t._openscad(), t._openscad()) == (1, 1)
    before = t.design_key({"shape": "tray"}, None)
    os.utime(str(exe), (1, 1))                                                  # another version was installed
    assert t._openscad() == 2 and t.design_key({"shape": "tray"}, None) != before


# --------------------------------------------------------------------- API ---

@pytest.fixture
def call(world, tmp_path):
    from boardcam.server import make_handler
    _, app, _ = world
    shutil.copytree(os.path.join(ROOT, "data"), str(app / "data"))
    httpd = HTTPServer(("127.0.0.1", 0), make_handler(str(app), str(tmp_path / "jobs")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def request(path, lang="en"):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (httpd.server_port, path), headers={"Accept-Language": lang})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers["Content-Type"], r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], e.read().decode("utf-8")
    yield request
    httpd.shutdown()
    httpd.server_close()


def test_route(call, world, tmp_path):
    _, app, _ = world
    _save(app)
    (tmp_path / "artwork").mkdir()
    (tmp_path / "artwork" / "a.svg").write_text(SQUARE % '<script>alert(1)</script><text onclick="x()">evil</text>')
    for query in ("job=j", "shape=tray", "shape=tray&preset=", "art=a.svg"):
        status, ctype, body = call("/api/thumb.svg?" + query)
        assert (status, ctype) == (200, "image/svg+xml") and body.startswith("<svg"), query
        assert not re.search("script|evil|onclick", body)                       # only the contours of a drawing are taken
    (app / "shapes" / "tray.scad").write_text("empty")
    status, _, body = call("/api/thumb.svg?job=j")
    error = json.loads(body)["error"]
    assert status == 422 and error["code"] == "thumb.notBuilt" and "Pocket 1" in error["params"]["why"]
    assert json.loads(call("/api/thumb.svg?job=j", "ru")[2])["error"]["params"]["why"] != error["params"]["why"]
    (app / "jobs" / "torn.json").write_text("{")
    assert call("/api/thumb.svg?job=torn")[0] == 422


@pytest.mark.parametrize("query", [
    "", "job=", "job=none", "job=../jobs/j", "job=..", "shape=none", "shape=../shapes/tray", "shape=..", "shape=tray%00",
    "art=none.svg", "art=../jobs/j.json", "art=../art/leaf.svg", "art=a.png", "art=/etc/hosts", "art=%2e%2e%2fx.svg", "art=a.svg%0a"])
def test_route_refuses_bad_names(call, world, tmp_path, query):
    _save(world[1])
    (tmp_path / "artwork").mkdir()
    (tmp_path / "artwork" / "a.svg").write_text(SQUARE % "")
    status, _, body = call("/api/thumb.svg?" + query)
    assert status == 404 and json.loads(body)["error"]["code"] == "errors.http.not_found"


def test_runs_name_their_picture(call, tmp_path):
    for job, files in (("both", ("preview.svg", "preview.png")), ("photo", ("preview.png",)), ("old", ())):
        run = tmp_path / "data" / "out" / job / "S"
        run.mkdir(parents=True)
        (run / "design.json").write_text("{}")
        for fn in files:
            (run / fn).write_bytes(b"picture")
    runs = {r["job"]: r["preview"] for r in json.loads(call("/api/runs")[2])}
    assert runs == {"both": "/runs/both/S/preview.svg", "photo": "/runs/photo/S/preview.png", "old": None}
    assert call(runs["photo"]) == (200, "image/png", "picture")
    assert call("/runs/photo/S/other.png")[0] == 404


@needs_openscad
def test_example_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("BOARDCAM_DATA_DIR", str(tmp_path))
    t = Thumbs(ROOT, JobDirs(os.path.join(ROOT, "jobs"), str(tmp_path)), str(tmp_path))
    svg = t.job("tray-3x2-walnut", None)
    assert _fills(svg) == [thumbsmod.PART] + [thumbsmod.POCKET] * 6 and len(svg) < 4096
    with pytest.raises(ThumbError) as e:
        t.shape("tray", "no such preset")
    assert "no such preset" in e.value.reason.text


# -------------------------------------------------------------------- page ---

@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_profiles_of_bits():
    with open(os.path.join(ROOT, "data", "tools.json"), encoding="utf-8") as f:
        tools = json.load(f)
    tools += [{"type": "flat"}, {"type": "ball", "dia": "x", "loc": None}, {"type": "vee", "dia": 10, "loc": 5}]      # damaged records
    p = subprocess.run([NODE, "-e", "const T = require(process.argv[1] + '/ui/thumbs.js').BoardcamThumbs;"
                        "console.log(JSON.stringify(JSON.parse(process.argv[2]).map(T.profile)))", ROOT, json.dumps(tools)],
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    seen = {t.get("id"): pts for t, pts in zip(tools, json.loads(p.stdout))}
    for t in tools[:-3]:
        pts = seen[t["id"]]
        assert pts[0][1] == 0 and all(a[1] <= b[1] and a[0] <= b[0] + 1e-9 for a, b in zip(pts, pts[1:])), t["id"]
        assert pts[-1][1] == pytest.approx(max(t["loc"], pts[-1][1]))
        if not (t["type"] == "ball" and t.get("angle")):
            assert pts[-1][0] == pytest.approx(t["dia"] / 2)
    assert seen["jenny_spiral_14"] == [[3.175, 0], [3.175, 25.4]]
    assert seen["whiteside_1372"][0] == [pytest.approx(19.05 / 2 - 6.35), 0]    # the flat part of the bottom
    assert seen["groovee_v60"][:2] == [[0, 0], [4.7625, pytest.approx(8.2489, abs=1e-3)]]
    assert seen["roundover_14"][0][0] == pytest.approx(0) and seen["roundover_14"][4][0] < 6.35 / 2      # hollow side
    assert seen["skinny_jenny_116"][-1] == [pytest.approx(3.175, abs=0.2), 28.575]                       # tapered up to the shank
