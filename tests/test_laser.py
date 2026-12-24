# -*- coding: utf-8 -*-
"""Laser programs: geometry of the beam, the text of the file, the API and the saved run."""

import copy
import json
import os
import re
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer

import numpy as np
import pytest
import shapely

from boardcam import paths
from boardcam.laser import library, lint, plan, toolpath
from boardcam.library import store
from boardcam.server import make_handler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = library.load(os.path.join(ROOT, "data"))
LIB = store.load(os.path.join(ROOT, "data"))
# lines without a fill: a frame 60 x 40, a round hole and a square hole
PLATE = b"""<svg xmlns="http://www.w3.org/2000/svg" width="64mm" height="44mm" viewBox="0 0 64 44">
<path d="M0 0H64V44H0Z" fill="none"/>
<rect x="2" y="2" width="60" height="40" fill="none" stroke="black" stroke-width="0.1"/>
<circle cx="20" cy="22" r="8" fill="none" stroke="red" stroke-width="0.1"/>
<rect x="40" y="15" width="10" height="10" fill="none" stroke="red" stroke-width="0.1"/></svg>"""
BLOCKS = b"""<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="10mm" viewBox="0 0 50 10">
<rect x="0" y="0" width="10" height="10"/><rect x="40" y="0" width="10" height="10"/></svg>"""
CUT = {"op": "cut", "blank": [200, 150, 6], "preset": "plywood-6-cut", "source": {"kind": "art", "file": "plate.svg"}}
FILL = {"op": "fill", "blank": [200, 150, 6], "mode": "half", "power": 30, "speed": 3000, "fill": {"step": 1.0},
        "source": {"kind": "art", "file": "blocks.svg"}}
GRID = {"op": "grid", "blank": [200, 150, 6], "mode": "half", "grid": {"powers": [60, 20, 40], "speeds": [1000, 3000], "squares": ["fill", "cut"]}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_VAR, str(tmp_path))
    jobs = tmp_path / "jobs"
    from boardcam.jobs.dirs import user_art_dir
    art = user_art_dir(str(jobs))
    os.makedirs(art)
    for name, data in (("plate.svg", PLATE), ("blocks.svg", BLOCKS)):
        with open(os.path.join(art, name), "wb") as f:
            f.write(data)
    return tmp_path, str(jobs), art


@pytest.fixture
def make(home):
    return lambda body, **kw: plan.make(dict(body, **kw), ROOT, LIB, home[2], lang="en")


def program(made, home):
    with open(os.path.join(made.run.dir, "nc", made.answer["filename"]), encoding="utf-8") as f:
        return f.read()


def beam(text):
    """[(x0, y0, x1, y1, S, rapid)] as the controller reads the file."""
    out, x, y, s = [], None, None, 0
    for line in text.split("\n"):
        code = line.partition("(")[0]
        w = dict(re.findall(r"([GXYSF])(-?[\d.]+)", code))
        s = int(w.get("S", s))
        if "X" in w:
            out.append((x, y, float(w["X"]), float(w["Y"]), s, w["G"] == "0"))
            x, y = out[-1][2:4]
    return out


def burnt(moves):
    return [m for m in moves if m[4]]


# ------------------------------------------------------------------- the text ---

def test_order_of_commands(make, home):
    text = program(make(CUT), home)
    code = [c for c in (line.partition("(")[0].strip() for line in text.split("\n")) if c]
    assert code[:6] == ["G21 G17 G90", "G54", "M0", "M3 S0", "S0", code[5]] and code[5].startswith("G0 X")
    assert code[-3:] == ["S0", "M5", "M30"]
    assert all(code[i - 1] == "S0" for i, c in enumerate(code) if c.startswith("G0 "))
    assert not re.search(r"[ZT]-?\d|M6|G4|M4", "\n".join(code))
    assert "PWM LASER" in text and "Full power, 34 W" in text and "1/4 inch gauge" in text


def test_user_text_cannot_become_a_command(make, home):
    made = make(CUT, material="oak\nG0 Z-50\r\nM3 S1000 (x) \u2028T1")
    text = program(made, home)
    assert made.answer["ok"] and [line for line in text.splitlines() if "Z-50" in line] == [line for line in text.splitlines() if "WOOD" in line]


@pytest.mark.parametrize("power, s", [(100, 1000), (30, 300), (33.33, 333), (1, 10)])
def test_power(make, home, power, s):
    made = make(CUT, power=power)
    assert {m[4] for m in burnt(beam(program(made, home)))} == {s} and made.answer["summary"]["s"] == s


# ---------------------------------------------------------------- the geometry ---

def test_kerf_goes_to_the_waste_side_and_holes_go_first(make, home):
    moves = beam(program(make(CUT, kerf=0.4), home))
    rings, last = [], None
    for m in moves:
        if m[5]:
            rings.append([])
        elif m[4]:
            rings[-1].append(m[2:4])
    size = [np.ptp(np.array(r), axis=0) for r in rings]
    assert [tuple(np.round(s, 1)) for s in size[2:]] == [(60.4, 40.4)]                 # the outline is the last
    assert sorted(tuple(np.round(s, 1)) for s in size[:2]) == [(9.6, 9.6), (15.6, 15.6)]
    centre = np.array(rings[2])
    assert (centre.min(axis=0) + centre.max(axis=0)) / 2 == pytest.approx([100, 75], abs=0.01)


def test_part_in_a_hole_of_another_part_is_cut_before_it():
    ring = shapely.box(0, 0, 50, 50).difference(shapely.box(10, 10, 40, 40))
    geom = shapely.union_all([ring, shapely.box(20, 20, 30, 30)])
    parts, lost, close = toolpath.offset_kerf(geom, 0.2)
    widths = [round(float(np.ptp(r[:, 0])), 1) for r in toolpath.in_order([r for p in parts for r in toolpath.rings_of(p)], (0, 0))]
    assert widths == [10.2, 29.8, 50.2] and (lost, close) == (0, False)


def test_lost_holes_and_close_parts():
    holed = shapely.box(0, 0, 20, 20).difference(shapely.box(5, 5, 5.1, 5.1))
    assert toolpath.offset_kerf(holed, 0.2)[1] == 1
    assert toolpath.offset_kerf(shapely.union_all([shapely.box(0, 0, 5, 5), shapely.box(5.1, 0, 10, 5)]), 0.2)[2]


def test_passes_and_bridges():
    b = toolpath.Beam()
    square = toolpath.rings_of(shapely.box(0, 0, 50, 50))
    assert toolpath.contours(b, square, 700, 500, passes=3, bridges=(4, 5.0)) == 0
    length = lambda on: sum(np.hypot(m[2] - m[0], m[3] - m[1]) for m in b.moves if m[5] and bool(m[4]) == on)     # noqa: E731
    assert length(True) == pytest.approx(3 * (200 - 20)) and length(False) == pytest.approx(3 * 20 + toolpath.LEAD_OUT)
    assert sum(m[5] is None for m in b.moves) == 1                       # the passes follow each other without travel
    gaps = {m[:4] for m in b.moves if m[5] and not m[4]}
    assert len(gaps) == 4 + 1                                             # every pass leaves the same bridges
    assert toolpath.contours(toolpath.Beam(), toolpath.rings_of(shapely.box(0, 0, 5, 5)), 700, 500, bridges=(4, 5.0)) == 1


def test_contour_ends_with_the_beam_off():
    b = toolpath.Beam()
    toolpath.contours(b, toolpath.rings_of(shapely.box(0, 0, 0.3, 0.3)), 700, 500)
    lit = [m for m in b.moves if m[4]]
    assert lit[-1][2:4] == lit[0][:2]                                     # closed
    off = b.moves[-3:]
    assert [m[4] for m in off] == [0, 0, 0] and sum(abs(m[2] - m[0]) + abs(m[3] - m[1]) for m in b.moves if m[5] and not m[4]) == pytest.approx(1.0)


@pytest.mark.parametrize("angle", [0, 90])
def test_fill_covers_the_area_and_speeds_up_outside(angle):
    area = shapely.union_all([shapely.box(20, 20, 40, 30), shapely.box(43, 20, 60, 35).difference(shapely.box(50, 25, 52, 28))])
    b = toolpath.Beam()
    over = toolpath.overscan(3000.0, 500.0)
    assert over == pytest.approx(2.5)
    toolpath.fill(b, area, 300, 3000.0, 0.5, angle, over)
    lit = shapely.union_all([shapely.LineString([m[:2], m[2:4]]).buffer(0.25, cap_style="flat") for m in b.moves if m[4]])
    assert lit.symmetric_difference(area).area < 0.02 * area.area
    along = 1 if angle else 0
    way = [np.sign(m[2 + along] - m[along]) for m in b.moves if m[5]]
    assert {1.0, -1.0} == set(way)
    for i, m in enumerate(b.moves):
        if m[5] is None:                                                  # after every G0 the head runs up with the beam off
            up = b.moves[i + 1]
            assert up[4] == 0 and np.hypot(up[2] - up[0], up[3] - up[1]) == pytest.approx(over, abs=2e-3)
            if i:
                down = b.moves[i - 1]
                assert down[4] == 0 and np.hypot(down[2] - down[0], down[3] - down[1]) == pytest.approx(over, abs=2e-3)


def test_wide_gap_is_crossed_by_a_rapid_move(make, home):
    moves = beam(program(make(FILL), home))
    assert sum(m[5] for m in moves) == 20                                 # 10 rows of two pieces 30 mm apart
    near = beam(program(make(FILL, source={"kind": "art", "file": "blocks.svg", "size": 4}), home))
    assert sum(m[5] for m in near) == 4 and make(FILL).answer["summary"]["overscan"] == 2.5


def test_grid(make, home):
    made = make(GRID)
    text = program(made, home)
    layout = toolpath.Grid([20.0, 40.0, 60.0], [1000.0, 3000.0], 10.0, 5.0, True)
    cells = [(p, v) for p, v, _ in layout.cells(0, 0)]
    assert cells == [(20, 3000), (40, 3000), (20, 1000), (60, 3000), (40, 1000), (60, 1000)]     # the weakest first
    assert {m[4] for m in burnt(beam(text))} == {200, 400, 600}
    assert "left to right: 20, 40, 60" in text and "front to back: 1000, 3000" in text
    x0, y0, x1, y1 = made.answer["summary"]["bounds"]
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((100, 75), abs=0.6)
    square = layout.cells(0, 0)[0][2]
    assert (square.bounds[0], square.bounds[1]) == (layout.left, layout.front + 15.0)            # slow row in front

    plain = make(GRID, grid=dict(GRID["grid"], label=False, squares=["cut"]))
    assert len(burnt(beam(program(plain, home)))) == 6 * 4                # squares of the nominal size, no kerf
    assert plain.answer["summary"]["bounds"] == [80.0, 62.5, 120.0, 87.5]


def test_digits_stay_inside_their_place():
    assert set("0123456789.") == set(toolpath._DIGITS)
    pts = np.array([p for line in toolpath.number("1234567890.5", 3.0, 7.0, 4.0) for p in line])
    assert pts.min() >= 3.0 and pts[:, 0].max() <= 3.0 + toolpath.number_width("1234567890.5", 4.0) + 1e-9


def test_text_and_shape_sources(make, home, monkeypatch):
    from boardcam.design.model import Blank, Design, Outline
    from boardcam.geometry.region import Region
    from boardcam.jobs import run as runmod
    ring = Region([(-10, -5), (10, -5), (10, 5), (-10, 5)], [[(-2, -2), (2, -2), (2, 2), (-2, 2)]])
    monkeypatch.setattr("boardcam.scad.text.text_regions", lambda *a, **kw: ([ring], "f"))
    made = make(FILL, source={"kind": "text", "text": "a\nb", "size": 10, "x": 50, "y": 40}, op="line")
    assert made.answer["summary"]["bounds"] == [40, 35, 60, 45] and made.answer["title"] == "Laser lines: a b"
    monkeypatch.setattr(runmod, "build_design", lambda *a, **kw: (Design("leaf", None, Blank(9, 9, 9), 9.0, Outline("circle", dia=30.0)), None))
    made = make(CUT, source={"kind": "shape", "shape": "leaf"}, kerf=0)
    assert made.answer["summary"]["bounds"] == pytest.approx([85, 60, 115, 90], abs=0.05)


# --------------------------------------------------------------- refusals, warnings ---

def codes(items):
    return [i["code"].split(".", 1)[1] for i in items]


def test_errors_block_the_file(make, home):
    made = make(CUT, blank=[60, 150, 6])
    assert (made.answer["ok"], made.answer["refused"], made.answer["saved"], made.run) == (False, True, False, None)
    assert codes(made.answer["errors"]) == ["lint.outside"] and made.answer["preview_svg"].startswith("<svg")
    made = make(FILL, blank=[52, 150, 6])                                 # the drawing fits, the run-up does not
    assert codes(made.answer["errors"]) == ["err.overscan", "lint.outside"]
    made = make(CUT, keepouts=[{"kind": "rect", "x0": 0, "y0": 0, "x1": 20, "y1": 20, "z": 25}])
    assert codes(made.answer["errors"]) == ["lint.keepout"] and made.answer["errors"][0]["params"]["id"] == "zone1"
    assert not (home[0] / "out").exists()


def test_preview_writes_nothing(make, home):
    made = make(CUT, preview=True)
    assert made.answer["ok"] and not made.answer["saved"] and made.run is None and not (home[0] / "out").exists()


def test_warnings(make):
    assert codes(make(CUT).answer["warnings"]) == ["warn.unverified", "warn.kerf", "warn.time"]
    assert codes(make(CUT, kerf=0.2, speed=400).answer["warnings"]) == ["warn.own_values", "warn.thickness", "warn.time"]
    assert codes(make(CUT, kerf=0.2, blank=[200, 150, 12]).answer["warnings"]) == ["warn.unverified", "warn.thickness", "warn.time"]
    assert make(CUT, passes=2).answer["summary"]["preset"] is None and make(CUT).answer["summary"]["preset"] == "plywood-6-cut"
    assert codes(make(FILL).answer["warnings"]) == ["warn.own_values", "warn.time"]
    assert codes(make(GRID).answer["warnings"]) == ["warn.time"]


@pytest.mark.parametrize("base, change, code", [
    (CUT, {"op": "engrave"}, "op"), (CUT, {"pases": 2}, "unknown_key"), (CUT, {"blank": [200, 150]}, "type"),
    (CUT, {"blank": [900, 150, 6]}, "value"), (CUT, {"blank": [200, float("nan"), 6]}, "value"), (CUT, {"power": 101}, "value"),
    (CUT, {"power": "50"}, "value"), (CUT, {"power": True}, "value"), (CUT, {"speed": 0}, "value"), (CUT, {"speed": 99999}, "value"),
    (CUT, {"passes": 1.5}, "value"), (CUT, {"kerf": -1}, "value"), (CUT, {"preset": "oak"}, "preset"), (FILL, {"preset": "plywood-6-cut"}, "preset_op"),
    (CUT, {"mode": "turbo"}, "mode"), (FILL, {"mode": None}, "mode"), (FILL, {"power": None}, "value"), (FILL, {"fill": {"angle": 45}}, "angle"),
    (FILL, {"fill": {"step": 0}}, "value"), (CUT, {"bridges": {"count": 3}}, "value"), (CUT, {"source": {}}, "source"),
    (CUT, {"source": {"kind": "art", "file": "../x.svg"}}, "type"), (CUT, {"source": {"kind": "shape", "shape": "none"}}, "shape"),
    (CUT, {"source": {"kind": "text", "text": " ", "size": 9}}, "type"), (GRID, {"grid": {"powers": [], "speeds": [100]}}, "grid_list"),
    (GRID, {"grid": {"powers": [50, 200], "speeds": [100]}}, "value"), (GRID, {"grid": dict(GRID["grid"], squares=["x"])}, "type"),
    (FILL, {"fill": {"step": 0.05}, "speed": 1000, "blank": [800, 800, 6], "source": {"kind": "art", "file": "blocks.svg", "size": 1500}}, "too_big"),
])
def test_bad_requests(make, base, change, code):
    with pytest.raises(library.LaserError) as e:
        make(base, **change)
    assert e.value.code == "errors.laser." + code and "{" not in str(e.value)


# -------------------------------------------------------------- data/laser.json ---

def test_shipped_presets_have_a_source_and_are_not_called_verified():
    assert DOC["presets"] and all(p["source"] and p["verified"] is False for p in DOC["presets"])


@pytest.mark.parametrize("change", [
    lambda d: d.update(s_max=0), lambda d: d.update(s_max=1000.5), lambda d: d.update(s_aim=2000), lambda d: d.update(modes=[]),
    lambda d: d["modes"][0].update(spot=[0, 1]), lambda d: d["modes"][0].update(kerf="x"), lambda d: d.pop("head_clearance"),
    lambda d: d["presets"][0].update(source=""), lambda d: d["presets"][0].update(power=120), lambda d: d["presets"][0].pop("verified"),
    lambda d: d["presets"].append(d["presets"][0]),
])
def test_bad_data_file(tmp_path, change):
    doc = copy.deepcopy(DOC)
    change(doc)
    (tmp_path / "laser.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(library.LaserError):
        library.load(os.path.join(ROOT, "data"), str(tmp_path))


def test_own_data_file_is_used(make, home):
    doc = copy.deepcopy(DOC)
    doc["s_max"] = 500
    doc["modes"][0]["kerf"] = 0.3
    (home[0] / "data").mkdir()
    (home[0] / "data" / "laser.json").write_text(json.dumps(doc), encoding="utf-8")
    made = make(CUT)
    assert (made.answer["summary"]["s"], made.answer["summary"]["kerf"]) == (500, 0.3)
    assert "warn.kerf" not in codes(made.answer["warnings"])


# --------------------------------------------------------------------- the server ---

@pytest.fixture
def api(home):
    httpd = HTTPServer(("127.0.0.1", 0), make_handler(ROOT, home[1]))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None, raw=False):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (httpd.server_port, path),
                                     json.dumps(body).encode() if body is not None else None, {"Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
        return data.decode("utf-8") if raw else json.loads(data)
    yield call
    httpd.shutdown()
    httpd.server_close()


def test_api(api, home):
    got = api("/api/laser")
    assert [m["id"] for m in got["modes"]] == ["full", "half"] and got["modes"][0]["kerf"] == pytest.approx(0.2)
    assert got["limits"]["blank"] == [800, 800] and got["ops"] == ["cut", "line", "fill", "grid"] and got["s_max"] == 1000

    res = api("/api/laser", CUT)
    assert res["ok"] and res["saved"] and res["verdict"] == "ok"
    run = home[0] / "out" / "laser" / res["run"]["stamp"]
    assert {str(p.relative_to(run)) for p in run.rglob("*") if p.is_file()} == {
        "design.json", "report.txt", "preview.svg", "run.zip", "nc/01_laser_cut.nc"}
    item, = api("/api/runs")
    assert (item["job"], item["kind"], item["shape"], item["ok"]) == ("laser", "laser", "laser", True)
    text = api(res["files"][0]["url"], raw=True)
    assert "run: " + res["run"]["stamp"] in text and lint.check(text, 200, 150, DOC) == []
    meta = api("/api/runs/laser/" + res["run"]["stamp"])
    assert meta["laser"] == CUT and meta["plan"]["tools"]["laser"]["dia"] > 0

    refused = api("/api/laser", dict(CUT, blank=[60, 150, 6]))
    assert refused["ok"] is False and "files" not in refused and len(api("/api/runs")) == 1
    assert api("/api/laser", dict(CUT, power=500)) == (400, {"error": {"code": "errors.laser.value", "params": {"k": "power", "lo": 1.0, "hi": 100.0}}})
    assert api("/api/laser", dict(CUT, source={"kind": "art", "file": "no.svg"}))[1]["error"]["code"] == "errors.art.missing"
    assert api("/api/laser", [1])[0] == 400


def test_strings_are_in_both_languages():
    def strings(lang):
        with open(os.path.join(ROOT, "locales", lang + ".json"), encoding="utf-8") as f:
            return {k: v for k, v in json.load(f)["strings"].items() if "laser." in k}
    en, ru = strings("en"), strings("ru")
    fields = lambda s: sorted(re.findall(r"\{(\w+)", s))                    # noqa: E731
    assert set(en) == set(ru) and len(en) > 50 and all(fields(en[k]) == fields(ru[k]) for k in en)
    used = set()
    for d, _dirs, names in os.walk(os.path.join(ROOT, "boardcam", "laser")):
        for fn in names:
            if fn.endswith(".py"):
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    used |= set(re.findall(r'"((?:errors\.)?laser\.[a-z_]+\.?[a-z_]*[a-z])"', f.read()))
    assert {k for k in used if not k.endswith(".json")} <= set(en)
