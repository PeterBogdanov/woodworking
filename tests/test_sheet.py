# -*- coding: utf-8 -*-
"""Different saved jobs on one blank: placement, programs, checks, API."""

import copy
import json
import math
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer

import numpy as np
import pytest
import shapely
from shapely import affinity

from boardcam import i18n
from boardcam.cam import sheet_nest
from boardcam.design import transform
from boardcam.design.model import Blank, Design, Engraving, Groove, Hole, Outline, Pocket
from boardcam.geometry.region import Region
from boardcam.jobs import jobfile
from boardcam.jobs import run as runmod
from boardcam.jobs import sheet as sheetmod
from boardcam.library import store
from boardcam.scad.stl import load_stl, save_stl
from boardcam.verify import sheet as sheet_check
from boardcam.verify.heightmap import HeightMap, stamp_moves

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NODE = shutil.which("node")
THICK = 12.0


def _box(w, h, cx=0.0, cy=0.0):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


# not symmetric in any way, so that a wrong turn or a mirrored part is visible
ELL = [(-50, -35), (50, -35), (50, -5), (-10, -5), (-10, 35), (-50, 35)]


def _design(outline, thick=THICK, pocket=None, **kw):
    pockets = [Pocket("p1", [Region(pocket)], 5.0, 0.0)] if pocket else []
    return Design("probe", "x", Blank(300.0, 300.0, thick), thick, Outline("polygon", region=Region(outline)), pockets, **kw)


DESIGNS = {
    "ell": _design(ELL, pocket=_box(20, 50, -30, 0)),
    "plate": _design(_box(80, 40), pocket=_box(40, 20)),
    "letter": _design(_box(60, 60), engravings=[Engraving("t", "I", [Region(_box(3, 20, 8, 0))])]),
    "round": Design("probe", "x", Blank(300.0, 300.0, THICK), THICK, Outline("circle", dia=50.0)),
    "thick": _design(_box(60, 60), thick=15.0),
    "flip": _design(_box(60, 60), thick=30.0),
    "inlaid": _design(_box(60, 60), engravings=[Engraving("t", "I", [Region(_box(20, 20))], depth=3.0, inlay=True)]),
    "long": _design(_box(260, 40)),
}


class Jobs(object):
    """The part of dirs.JobDirs the sheet uses; the shape of a job is its name in DESIGNS."""

    def __init__(self, **changes):
        self.changes = changes

    def load(self, name):
        if name.partition("-")[0] not in DESIGNS:
            raise jobfile.JobError("errors.job.not_found", {"name": name})
        return jobfile.validate_job(dict({"name": name, "shape": name.partition("-")[0]}, **copy.deepcopy(self.changes.get(name, {}))))


@pytest.fixture(autouse=True)
def designs(monkeypatch):
    monkeypatch.setattr(runmod, "design_for_job", lambda job, *a, **kw: (DESIGNS[job["shape"]], None))


@pytest.fixture(scope="module")
def lib():
    return store.load(os.path.join(ROOT, "data"))


def _request(parts, blank=(300, 200, THICK), **kw):
    return sheetmod.validate(dict({"name": "s", "parts": [{"job": j, "count": n} for j, n in parts], "blank": list(blank)}, **kw))


def _run(tmp_path, lib, parts, jobs=None, **kw):
    jobs = jobs or Jobs()
    sheet, res = sheetmod.run_sheet(_request(parts, **kw), jobs, ROOT, lib, out_root=str(tmp_path), stamp="S", lang="en")
    assert res is not None, sheet.left
    return sheet, res


def _files(res):
    return {f["name"]: open(os.path.join(res.dir, "nc", f["name"]), encoding="utf-8").read() for f in res.files}


# ------------------------------------------------------------------ placement ---

L_SHAPE = shapely.Polygon([(0, 0), (90, 0), (90, 30), (30, 30), (30, 90), (0, 90)])


def _placed(parts, placed):
    shape = dict(parts)
    return [affinity.translate(affinity.rotate(shape[k], a, origin=(0, 0)), x, y) for k, a, x, y in placed]


def test_placement_keeps_gap_border_and_clamps():
    parts = [("l", L_SHAPE)] * 4 + [("c", shapely.Point(5, 5).buffer(25))] * 5 + [("b", shapely.box(0, 0, 70, 20))] * 4
    zones = [(shapely.box(-150, -120, -110, -90), 7.45), (shapely.Point(100, 60).buffer(12), 7.45)]
    placed, left = sheet_nest.place(parts, 300.0, 240.0, 7.35, 6.35, blocked=zones)
    assert not left and [k for k, *_ in placed] == [k for k, _ in parts]
    assert {a for _, a, _, _ in placed} <= {0, 90}
    there = _placed(parts, placed)
    for i, p in enumerate(there):
        x0, y0, x1, y1 = p.bounds
        assert min(x0 + 150, y0 + 120, 150 - x1, 120 - y1) >= 6.35 - 1e-5
        assert all(p.distance(q) >= 7.35 - 1e-5 for q in there[:i])
        assert all(p.distance(z) >= d - 1e-5 for z, d in zones)


def test_exact_fit_is_not_lost_to_the_raster():
    square = shapely.box(-50, -50, 50, 50)
    placed, left = sheet_nest.place([("a", square)] * 4, 200 + 7.35 + 12.7, 200 + 7.35 + 12.7, 7.35, 6.35)
    assert len(placed) == 4 and not left
    placed, left = sheet_nest.place([("a", square)] * 4, 200 + 7.35 + 12.6, 200 + 7.35 + 12.7, 7.35, 6.35)
    assert len(placed) == 2 and left == ["a", "a"]


def test_turn_is_used_only_when_allowed():
    bar = [("bar", shapely.box(-100, -10, 100, 10))]
    placed, left = sheet_nest.place(bar, 60.0, 230.0, 8.0, 6.35)
    assert not left and placed[0][1] == 90
    assert sheet_nest.place(bar, 60.0, 230.0, 8.0, 6.35, rotate=False) == ([], ["bar"])


def test_a_large_clamp_does_not_hide_the_free_place():
    placed, left = sheet_nest.place([("a", shapely.box(0, 0, 60, 60))], 700.0, 700.0, 7.35, 6.35,
                                    blocked=[(shapely.box(-350, -350, 350, 260), 7.45)])
    assert not left and placed[0][3] >= 260 + 7.45 - 1e-5


def test_wrong_sizes_are_an_error():
    for bad in ((0, 100, 5, 5), (100, 100, 0, 5), (100, 100, 5, -1), (float("nan"), 100, 5, 5)):
        with pytest.raises(ValueError):
            sheet_nest.place([("a", L_SHAPE)], *bad)
    with pytest.raises(ValueError):
        sheet_nest.place([("a", shapely.Polygon())], 100, 100, 5, 5)


# ------------------------------------------------------------------ geometry ---

def test_turned_design_is_the_same_part():
    d = _design(ELL, pocket=_box(20, 50, -30, 0), holes=[Hole("h", (40, -20), 6.0, True)],
                grooves=[Groove("g", "polygon", path=_box(80, 20, 0, -20), depth=2.0, tool_corner_r=3.0)],
                engravings=[Engraving("t", "I", [Region(_box(3, 20, 8, -18))], depth=2.0, inlay=True)])
    t = transform.on_blank(d, Blank(500, 400, THICK, "corner"), 90)

    def shapes(x):
        return ([shapely.Polygon(x.outline.region.outer), shapely.Polygon(x.pockets[0].regions[0].outer),
                 shapely.Point(x.holes[0].center), shapely.Polygon(x.grooves[0].path), shapely.Polygon(x.engravings[0].regions[0].outer)])
    for a, b in zip(shapes(d), shapes(t)):
        assert affinity.rotate(a, 90, origin=(0, 0)).hausdorff_distance(b) < 1e-9
    assert t.blank.size_x == 500 and t.engravings[0].inlay and t.engravings[0].depth == 2.0
    assert d.blank.size_x == 300                                    # the source is not changed
    with pytest.raises(ValueError):
        transform.on_blank(d, d.blank, 45)


def test_stl_goes_through_the_same_turn(tmp_path):
    tri = [((11.0, 20.0, 5.0), (12.0, 20.0, 5.0), (11.0, 23.0, 1.0))]
    path = str(tmp_path / "a.stl")
    save_stl(path, transform.triangles(tri, 90, 100.0, 200.0, shift=(10.0, 20.0, 5.0)))
    assert np.allclose(load_stl(path), [((100, 201, 0), (100, 202, 0), (97, 201, -4))])


# ------------------------------------------------------------------ programs ---

@pytest.fixture(scope="module")
def mixed(tmp_path_factory, lib):
    """Three jobs on a blank where one of them fits only turned."""
    mp = pytest.MonkeyPatch()
    mp.setattr(runmod, "design_for_job", lambda job, *a, **kw: (DESIGNS[job["shape"]], None))
    try:
        jobs = Jobs(letter={"options": {"roundover": "outer"}})
        return _run(tmp_path_factory.mktemp("sheet"), lib, [("ell", 2), ("letter", 1), ("plate", 1)], jobs, blank=(110, 340, THICK))
    finally:
        mp.undo()


def test_run_is_complete_and_ok(mixed):
    sheet, res = mixed
    assert res.ok, res.report
    assert sorted(os.listdir(res.dir)) == ["design.json", "job_sheet.md", "nc", "preview.svg", "report.txt", "run.zip"]
    meta = json.load(open(os.path.join(res.dir, "design.json"), encoding="utf-8"))
    assert meta["ok"] and meta["job"] == "s" and meta["design"]["shape"] == "sheet"
    assert {op["role"] for op in meta["plan"]["ops"]} <= set(meta["plan"]["tools"])
    assert {op["filename"] for op in meta["plan"]["ops"]} == {f["name"] for f in res.files}
    assert [p["job"] for p in meta["sheet"]["parts"]] == ["ell", "ell", "letter", "plate"]
    for p in sheet.pieces:
        assert "#%d %s" % (p.n, p.job) in res.report
        assert "#%d **%s**" % (p.n, p.job) in open(os.path.join(res.dir, "job_sheet.md"), encoding="utf-8").read()


def test_outlines_are_cut_last(mixed):
    _, res = mixed
    names = [f["name"] for f in res.files]
    assert names == sorted(names)
    kinds = [n.split("_")[1] for n in names]
    assert kinds[-1] == "profile" and kinds.count("profile") == 1
    assert kinds == sorted(kinds, key=sheetmod.KINDS.index)
    for name, text in _files(res).items():
        assert text.rstrip().endswith("M30") and text.count("M30") == 1
        through = min(float(z) for z in re.findall(r"Z(-?[\d.]+)", text)) < -THICK
        assert through == name.startswith("08_profile")


def test_bit_goes_up_between_parts(mixed):
    _, res = mixed
    for text in _files(res).values():
        before = re.split(r"^\( #\d+ .*\n", text, flags=re.M)
        assert len(before) > 1
        for chunk in before[1:-1]:                 # the end of every part except the last
            z = [float(v) for v in re.findall(r"^G[01] .*?Z(-?[\d.]+)", chunk, re.M)]
            assert z[-1] >= 9.0


def _depths(res, sheet, lib, programs):
    """What the written programs leave of the blank: height map in machine coordinates."""
    dia = {t["id"]: t for t in lib.tools}
    hm = HeightMap(0.0, 0.0, int(sheet.blank.size_x), int(sheet.blank.size_y), 1.0, 0.0)
    for name, text in programs.items():
        tool = dia[re.match(r"\d+_[a-z]+_(.+)\.nc", name).group(1)]
        path = os.path.join(res.dir, "nc", name)
        moves = [m[:6] + (True,) for rows in sheet_check.read_moves(path, 0.0).values() for m in rows]
        stamp_moves(hm, [m for m in moves if math.isfinite(m[2])], tool)
    return hm


def test_programs_cut_the_turned_parts_in_their_places(mixed, lib):
    sheet, res = mixed
    assert {(p.job, p.angle) for p in sheet.pieces} == {("ell", 90), ("letter", 0), ("plate", 0)}
    hm = _depths(res, sheet, lib, _files(res))

    def depth(x, y):
        i, j = hm.cell_of(x, y)
        return hm.z[j * hm.nx + i]
    for p in sheet.pieces:
        d = DESIGNS[p.job]

        def at(x, y):
            x, y = transform.turn((x, y), p.angle)
            return depth(x + p.dx + sheet.blank.size_x / 2, y + p.dy + sheet.blank.size_y / 2)
        for pk in d.pockets:
            cx, cy = shapely.Polygon(pk.regions[0].outer).centroid.coords[0]
            assert at(cx, cy) == pytest.approx(-5.0, abs=0.01)
        whole = shapely.Polygon(d.outline.region.outer).buffer(-6.0)
        for pk in d.pockets + d.engravings:
            whole = whole.difference(shapely.Polygon(pk.regions[0].outer).buffer(2.0))
        x0, y0, x1, y1 = whole.bounds
        inside = [(x, y) for x in np.arange(x0, x1, 4.0) for y in np.arange(y0, y1, 4.0) if whole.covers(shapely.Point(x, y))]
        assert len(inside) > 30 and all(at(x, y) == 0.0 for x, y in inside)
        ring = shapely.Polygon(d.outline.region.outer).buffer(3.2, join_style="mitre").exterior
        deep = [at(*ring.interpolate(s).coords[0]) for s in np.arange(0.0, ring.length, 3.0)]
        assert np.mean(np.array(deep) < -THICK) > 0.25             # cut through everywhere except the tabs and their ramps
        assert max(deep) <= -THICK + 4.0 + 1e-6                    # and nowhere shallower than a tab


def test_one_program_with_tool_changes(tmp_path, lib):
    jobs = Jobs(plate={"tools": {"rough": "jenny_125dj"}} if "rough" in lib.tool("jenny_125dj")["roles"] else {})
    sheet, res = _run(tmp_path, lib, [("ell", 1), ("plate", 1), ("letter", 1)], jobs, programs="single")
    assert res.ok, res.report
    assert [f["name"] for f in res.files] == ["01_all_tools.nc"]
    text = _files(res)["01_all_tools.nc"]
    assert text.count("M30") == 1 and text.count("\nM6") >= 3
    titles = re.findall(r"^\( ---- (\d\d)", text, re.M)
    assert titles == sorted(titles) and titles[-1] == "08"


def test_different_bits_get_their_own_files(tmp_path, lib):
    jobs = Jobs(plate={"tools": {"profile": "mini_molly_125"}})
    sheet, res = _run(tmp_path, lib, [("round", 1), ("plate", 1)], jobs)
    assert res.ok, res.report
    assert [f["name"] for f in res.files if "profile" in f["name"]] == ["08_profile_jenny_spiral_14.nc", "08_profile_mini_molly_125.nc"]
    assert sheet.gap == pytest.approx(7.35)                         # the larger bit sets the distance


def test_tabs_are_counted_for_every_part(tmp_path, lib):
    sheet, res = _run(tmp_path, lib, [("round", 1), ("long", 1)])
    assert res.ok, res.report
    tabs = [p["tabs"] for p in json.load(open(os.path.join(res.dir, "design.json"), encoding="utf-8"))["sheet"]["parts"]]
    assert tabs[0] < tabs[1] == 5
    # the depth of the outline and of the tabs is checked for every piece
    assert res.report.count("not reached along 0 mm") == 2


# ------------------------------------------------------------------ distances, clamps ---

def test_small_gap_is_raised(lib):
    sheet = sheetmod.prepare(_request([("plate", 2)], gap=1.0), Jobs(), ROOT, lib)
    assert (sheet.gap, sheet.border) == (pytest.approx(7.35), pytest.approx(6.35))
    assert sheetmod.prepare(_request([("plate", 2)], gap=20.0), Jobs(), ROOT, lib).gap == 20.0


def test_wide_bit_on_the_edge_widens_the_gap(lib):
    jobs = Jobs(plate={"tools": {"profile": "mini_molly_125", "roundover": "roundover_14"}, "options": {"roundover": "outer"}})
    sheet = sheetmod.prepare(_request([("plate", 2)]), jobs, ROOT, lib)
    assert sheet.gap == pytest.approx(lib.tool("roundover_14")["dia"] / 2 + 1.0)


def test_clamps_are_avoided_and_reach_the_linter(tmp_path, lib):
    clamp = {"id": "c1", "kind": "rect", "x0": 0, "y0": 0, "x1": 60, "y1": 45, "z": 18}
    sheet, res = _run(tmp_path, lib, [("ell", 1), ("plate", 1)], keepouts=[clamp])
    assert res.ok, res.report
    zone = shapely.box(0, 0, 60, 45)
    assert all(sheet.outline(p).distance(zone) >= 6.35 + 1.0 for p in sheet.pieces)
    assert "G0 Z20" in _files(res)["08_profile_jenny_spiral_14.nc"]            # travels above the clamp
    # the same places with a clamp in the way: planning refuses, whatever the placement said
    p = sheet.pieces[0]
    x0, y0, x1, y1 = sheet.outline(p).bounds
    sheet.request["keepouts"] = [dict(clamp, x0=x1 - 5, x1=x1 + 5, y0=y0, y1=y0 + 10)]
    with pytest.raises(sheetmod.SheetError) as e:
        sheetmod.generate(sheet, lib, str(tmp_path / "bad"), "S", "en")
    assert e.value.code == "errors.sheet.plan" and "c1" in str(e.value)


@pytest.mark.parametrize("shift, ok", [(0.0, True), (-0.05, True), (-0.5, False), (-20.0, False)])
def test_overlap_is_caught_after_a_wrong_placement(tmp_path, lib, shift, ok):
    sheet = sheetmod.prepare(_request([("plate", 2)]), Jobs(), ROOT, lib)
    sheet.pieces = [sheetmod.Piece(1, "plate", 0, -60.0, 0.0), sheetmod.Piece(2, "plate", 0, -60.0 + 80.0 + sheet.gap + shift, 0.0)]
    res = sheetmod.generate(sheet, lib, str(tmp_path / "r"), "S", "en")
    assert res.ok is ok, res.report
    if not ok:
        line = [x for x in res.report.splitlines() if "bits stay" in x][0]
        assert i18n.t("report.status.violation", "en") in line
        assert "%.2f mm away" % max(0.99 + shift, -6.35 / 2) in line           # an axis inside the part: minus one radius
        assert not json.load(open(os.path.join(res.dir, "design.json"), encoding="utf-8"))["ok"]


def test_program_moved_away_from_its_place_is_caught(mixed, tmp_path):
    sheet, res = mixed
    radius = 6.35 / 2
    path = os.path.join(res.dir, "nc", "08_profile_jenny_spiral_14.nc")
    outlines = {p.n: sheet.outline(p) for p in sheet.pieces}

    def verdicts(text, shapes=outlines):
        other = tmp_path / "x.nc"
        other.write_text(text, encoding="utf-8")
        result, strangers = sheet_check.check([(str(other), radius, None)], shapes, THICK)
        return [r.ok(0.9) for r in result], strangers
    text = open(path, encoding="utf-8").read()
    assert verdicts(text) == ([True] * 4, [])
    moved = re.sub(r"X(-?[\d.]+)", lambda m: "X%.3f" % (float(m.group(1)) + 0.3), text)
    assert not any(verdicts(moved)[0])
    assert verdicts(text.replace("( #2 ", "( #1 "))[0][1] is False              # part 2 has no cut of its own
    assert verdicts(re.sub(r"^\( #\d+ .*\n", "", text, flags=re.M))[1] == [None]
    turned = dict(outlines)
    turned[1] = affinity.rotate(outlines[1], 180, origin="center")               # same box, other side
    assert verdicts(text, turned)[0][0] is False


# ------------------------------------------------------------------ refusals ---

@pytest.mark.parametrize("parts, blank, code", [
    ([("plate", 1), ("thick", 1)], (300, 200, 12), "errors.sheet.thick"),
    ([("plate", 1)], (300, 200, 14), "errors.sheet.blank_thick"),
    ([("flip", 1)], (300, 200, 30), "errors.sheet.flip"),
    ([("inlaid", 1)], (300, 200, 12), "errors.sheet.inlay"),
    ([("plate-walnut", 1), ("plate", 1)], (300, 200, 12), "errors.sheet.material"),
    ([("plate-badbit", 1)], (300, 200, 12), "errors.sheet.plan"),
    ([("plate", 1)], (900, 200, 12), "selection.blank_field"),
    ([("nothing", 1)], (300, 200, 12), "errors.job.not_found"),
])
def test_refusals(lib, parts, blank, code):
    walnut = next(m["id"] for m in lib.materials if m["id"] != lib.reference_material()["id"])
    jobs = Jobs(**{"plate-walnut": {"material": walnut}, "plate-badbit": {"tools": {"profile": "whiteside_1372"}}})
    with pytest.raises((sheetmod.SheetError, jobfile.JobError)) as e:
        sheetmod.prepare(_request(parts, blank), jobs, ROOT, lib, "en")
    assert e.value.code == code


@pytest.mark.parametrize("change, code", [
    ({"parts": []}, "errors.sheet.empty"),
    ({"parts": [{"job": "a", "count": 0}]}, "errors.sheet.bad"),
    ({"parts": [{"job": "a", "count": 1.5}]}, "errors.sheet.bad"),
    ({"parts": [{"job": "a", "count": 60}, {"job": "b", "count": 60}]}, "errors.sheet.bad"),
    ({"parts": ["a"]}, "errors.sheet.bad"),
    ({"name": "../x"}, "errors.sheet.bad"),
    ({"name": ".."}, "errors.sheet.bad"),
    ({"name": "a\n"}, "errors.sheet.bad"),
    ({"blank": [100, 100]}, "errors.sheet.bad"),
    ({"blank": [100, float("nan"), 12]}, "errors.sheet.bad"),
    ({"gap": -1}, "errors.sheet.bad"),
    ({"gap": float("inf")}, "errors.sheet.bad"),
    ({"rotate": 1}, "errors.sheet.bad"),
    ({"programs": "x"}, "errors.sheet.bad"),
    ({"keepouts": [{"kind": "rect"}]}, "errors.job.keepout"),
])
def test_bad_request(change, code):
    body = dict({"name": "s", "parts": [{"job": "a", "count": 1}], "blank": [100, 100, 12]}, **change)
    with pytest.raises((sheetmod.SheetError, jobfile.JobError)) as e:
        sheetmod.validate(body)
    assert e.value.code == code


def test_what_does_not_fit_is_named(tmp_path, lib):
    sheet, res = sheetmod.run_sheet(_request([("plate", 9), ("round", 1)], (120, 120, THICK)), Jobs(), ROOT, lib, out_root=str(tmp_path))
    assert res is None and not os.listdir(str(tmp_path))
    assert set(sheet.left) == {"plate", "round"} or set(sheet.left) == {"plate"}
    assert len(sheet.left) + len(sheet.pieces) == 10
    assert sheetmod.listed(["a", "b", "a"]) == "a x 2, b"


# ------------------------------------------------------------------ API, page ---

@pytest.fixture
def server(tmp_path, monkeypatch):
    from boardcam.server import make_handler
    monkeypatch.setenv("BOARDCAM_DATA_DIR", str(tmp_path / "data"))
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    for name in ("ell", "plate"):
        (jobs / (name + ".json")).write_text(json.dumps({"name": name, "shape": name}), encoding="utf-8")
    httpd = HTTPServer(("127.0.0.1", 0), make_handler(ROOT, str(jobs)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None):
        url = "http://127.0.0.1:%d%s" % (httpd.server_port, path)
        req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, {"Accept-Language": "en"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    yield call
    httpd.shutdown()
    httpd.server_close()


def test_api_round_trip(server):
    body = {"name": "api", "parts": [{"job": "ell", "count": 1}, {"job": "plate", "count": 2}], "blank": [300, 200, 12], "gap": 0}
    status, raw = server("/api/sheet/layout", body)
    plan = json.loads(raw)
    assert status == 200 and [p["job"] for p in plan["placed"]] == ["ell", "plate", "plate"] and not plan["left"]
    places = [shapely.Polygon(p["outline"]) for p in plan["placed"]]
    assert all(shapely.box(6.3, 6.3, 293.7, 193.7).covers(p) for p in places)
    assert places[0].area == pytest.approx(shapely.Polygon(ELL).area, rel=1e-3) and len(plan["placed"][0]["pockets"]) == 1

    status, raw = server("/api/sheet/generate", body)
    res = json.loads(raw)
    assert status == 200 and res["ok"] and res["placed"] == plan["placed"]
    for f in res["files"]:
        status, text = server(f["url"])
        assert status == 200 and len(text) == f["size"]
    status, raw = server("/api/runs")
    assert [(r["job"], r["ok"]) for r in json.loads(raw)] == [("api", True)]
    status, raw = server("/api/runs/api/" + res["run"]["stamp"])
    assert status == 200 and json.loads(raw)["sheet"]["request"]["parts"] == body["parts"]


def test_api_refusals(server):
    def code(body):
        status, raw = server("/api/sheet/generate", body)
        return status, json.loads(raw)
    ok = {"name": "api", "parts": [{"job": "ell", "count": 1}], "blank": [300, 200, 12]}
    assert code(dict(ok, blank=[300, 200, 20]))[1]["error"]["code"] == "errors.sheet.blank_thick"
    assert code(dict(ok, parts=[{"job": "none", "count": 1}]))[0] == 400
    status, res = code(dict(ok, parts=[{"job": "ell", "count": 9}], blank=[150, 150, 12]))
    assert status == 200 and res["refused"] and not res["ok"] and res["plan"]["refusals"][0]["code"] == "errors.sheet.fit"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_page_restores_the_form_and_draws_the_parts():
    script = """
    var S = require(process.argv[1] + '/ui/sheet.js').BoardcamSheet;
    var damaged = S.restore('{"name": "x", "blank": [1, 2], "gap": "a", "parts": [{"job": 3}, {"job": "a", "count": 2}], "programs": "single"}');
    console.log(JSON.stringify([damaged, S.restore('nonsense').parts, S.request(S.restore('')).parts,
      S.ringsPath([[[0, 0], [10, 0], [10, 5]]], 100), S.listed(['a', 'b', 'a'])]));
    """
    p = subprocess.run([NODE, "-e", script, ROOT], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    damaged, broken, empty, path, names = json.loads(p.stdout)
    assert damaged["name"] == "x" and damaged["blank"] == [600, 400, 20] and damaged["gap"] == 0
    assert damaged["parts"] == [{"job": "a", "count": 2}] and damaged["programs"] == "single"
    assert broken == [{"job": "", "count": 1}] and empty == []
    assert path == "M0 100L10 100L10 95Z" and names == "a × 2, b"
