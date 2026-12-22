# -*- coding: utf-8 -*-
"""V-carve text: medial axis, toolpath inside the letters, planning, job run."""

import json
import math
import os

import pytest

from boardcam.cam import vcarve
from boardcam.cam.gcode import GCode
from boardcam.cam.settings import CamSettings
from boardcam.design.model import Blank, Design, Engraving, Hole, Outline, Pocket
from boardcam.geometry.region import Region
from boardcam.jobs.jobfile import JobError, load_job, validate_job
from boardcam.jobs.run import build_engravings, generate
from boardcam.library import store
from boardcam.scad.runner import find_openscad
from boardcam.selection import rules
from boardcam.verify.heightmap import tool_profile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TOOL = {"angle": 60, "doc": 1.5, "plunge": 200, "feed": 1200, "dia": 9.525, "loc": 7.62}
T30 = math.tan(math.radians(30))
needs_openscad = pytest.mark.skipif(find_openscad() is None, reason="OpenSCAD is not installed")


def _rect(w, h, x=0.0, y=0.0):
    return Region([(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y + h / 2), (x - w / 2, y + h / 2)])


def _ring(r, n=64):
    return [(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n)) for k in range(n)]


CROSS = Region([(-2, -10), (2, -10), (2, -2), (10, -2), (10, 2), (2, 2), (2, 10), (-2, 10), (-2, 2), (-10, 2),
                (-10, -2), (-2, -2)])
SHAPES = {"bar": _rect(30, 4), "square": _rect(6, 6), "cross": CROSS, "dot": Region(_ring(2.0)),
          "o": Region(_ring(8.0), [_ring(5.0)])}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_cut_fills_the_shape_and_stays_inside(name):
    region = SHAPES[name]
    g = GCode()
    chains = vcarve.medial_axis(region)
    vcarve.cut_region(g, chains, 0.0, TOOL, CamSettings({}))
    over, left = vcarve.check([region], 0.0, g.moves, TOOL)
    assert over < 0.03 and left < 0.01


def test_depth_follows_the_stroke_width_and_corners_are_reached():
    chains = vcarve.medial_axis(SHAPES["bar"])
    assert vcarve.max_radius(chains) == pytest.approx(2.0, abs=0.01)
    ends = {(round(p[0], 2), round(p[1], 2)) for c in chains for p in (c[0], c[-1]) if p[2] < 1e-6}
    assert ends == {(-15, -2), (15, -2), (15, 2), (-15, 2)}


def test_passes_respect_doc_and_travel_is_above_the_surface():
    g = GCode()
    vcarve.cut_region(g, vcarve.medial_axis(CROSS), 5.0, TOOL, CamSettings({}))
    depth = vcarve.max_radius(vcarve.medial_axis(CROSS)) / T30
    cuts = [m for m in g.moves if m[6]]
    assert min(m[5] for m in cuts) == pytest.approx(-5.0 - depth, abs=0.01)
    first = next(i for i, m in enumerate(cuts) if m[5] < -5.0 - TOOL["doc"] - 1e-6)
    assert first > 5                                                      # a shallow pass goes first
    for x0, y0, z0, x1, y1, z1, cutting in g.moves:
        if not cutting and (x0, y0) != (x1, y1):
            assert min(z0, z1) >= 3.0


def test_check_notices_a_gouge_and_a_missing_stroke():
    bar = SHAPES["bar"]
    deep = [(-13, 0, -4.0, 13, 0, -4.0, True)]
    assert vcarve.check([bar], 0.0, deep, TOOL)[0] == pytest.approx(4.0 * T30 - 2.0, abs=0.01)
    half = [(-13, 0, -2.0 / T30, 0, 0, -2.0 / T30, True)]
    assert vcarve.check([bar], 0.0, half, TOOL)[1] > 0.3
    assert vcarve.check([bar], 0.0, [], TOOL)[1] == 1.0


CLAMP = {"id": "c", "kind": "rect", "x0": 140, "y0": 140, "x1": 160, "y1": 180, "z": 9}


def _design(regions, pockets=(), holes=()):
    outline = Outline("polygon", region=_rect(200, 120))
    return Design("probe", "cut", Blank(300.0, 200.0, 20.0, origin="corner"), 20.0, outline, pockets, holes,
                  engravings=[Engraving("text%d" % i, "T%d" % i, [r]) for i, r in enumerate(regions)])


def _plan(design, **options):
    lib = store.load(os.path.join(ROOT, "data"))
    return rules.plan(design, lib, None, {}, options), lib


@pytest.mark.parametrize("regions, options, holes, code", [
    ([_rect(30, 4)], {}, [], None),
    ([_rect(30, 4, 95)], {}, [], "selection.engrave_place"),                       # over the edge
    ([_rect(30, 4)], {}, [Hole("h", (10, 0), 8, True)], "selection.engrave_place"),
    ([_rect(30, 12)], {}, [], "selection.engrave_depth"),                          # 10.4 mm deep
    ([_rect(30, 4), _rect(4, 30)], {}, [], "selection.engrave_overlap"),
    # a clamp the profile lifts over: 3 mm from the text, then 13 mm
    ([_rect(30, 4, 0, 35)], {"keepout_profile": "bridge", "keepouts": [CLAMP]}, [], "selection.engrave_keepout"),
    ([_rect(30, 4, 0, 25)], {"keepout_profile": "bridge", "keepouts": [CLAMP]}, [], None),
])
def test_placement_rules(regions, options, holes, code):
    plan, _ = _plan(_design(regions, holes=holes), **options)
    codes = [m.code for m in plan.refusals]
    if code is None:
        assert not codes and [op.kind for op in plan.ops] == ["engrave", "profile"]
    else:
        assert code in codes


def test_text_on_a_pocket_floor(tmp_path):
    pocket = Pocket("p", [_rect(120, 60)], 8.0, 6.35)
    plan, lib = _plan(_design([_rect(30, 4)], pockets=[pocket]))
    assert plan.ok, [m.text for m in plan.refusals]
    assert plan.engravings[0][1] == 8.0
    near_wall, _ = _plan(_design([_rect(30, 4, 0, 24)], pockets=[pocket]))
    assert [m.code for m in near_wall.refusals] == ["selection.engrave_place"]


def test_run_checks_the_text_and_writes_the_program(tmp_path):
    design = _design([_rect(30, 4)])
    plan, lib = _plan(design, programs="single", count=1)
    res = generate(design, plan, lib, str(tmp_path / "run"))
    assert res.ok, res.report
    assert "ENGRAVING CHECK" in res.report
    text = (tmp_path / "run" / "nc" / "01_all_tools.nc").read_text(encoding="utf-8")
    assert "\nT9\nM6\n" in text and "Engraving: T0" in text
    assert 'class="engrave"' in (tmp_path / "run" / "preview.svg").read_text(encoding="utf-8")


def test_library_role_and_vee_profile():
    lib = store.load(os.path.join(ROOT, "data"))
    vee = lib.tools_for("engrave", "vee")[0]
    assert tool_profile(vee)[0](1.0) == pytest.approx(1.0 / T30)
    assert store.validate_tool(dict(vee, type="flat"))
    assert store.validate_tool(dict(vee, corner_r=0.5))


@pytest.mark.parametrize("item", [{"text": " ", "size": 20}, {"text": "a"}, {"text": "a", "size": 2}, "a",
                                  {"text": "a", "size": True}, {"text": "a", "size": 20, "x": float("nan")},
                                  {"text": "a", "size": 20, "font": 5}])
def test_bad_items_are_rejected(item):
    with pytest.raises(JobError):
        validate_job({"name": "a", "shape": "tray", "options": {"engrave": [item]}})


@needs_openscad
def test_text_regions_quotes_fonts_and_position(tmp_path):
    items = [{"text": 'Ж"\\', "size": 20, "x": 30, "y": -5, "font": "No Such Font"}]
    e = build_engravings(items, str(tmp_path))[0]
    assert len(e.regions) == 4                      # Ж, two marks of the quote, the backslash
    assert e.family and e.family != "No Such Font"
    xs = [p[0] for r in e.regions for p in r.outer]
    assert (min(xs) + max(xs)) / 2 == pytest.approx(30, abs=1.5)
    two = build_engravings([{"text": "I\nI", "size": 10}], str(tmp_path))[0]
    assert len(two.regions) == 2
    assert build_engravings([{"text": "\u00a0", "size": 10}], str(tmp_path))[0].regions == []


@needs_openscad
def test_example_job_with_text(tmp_path):
    from boardcam.jobs.run import run_job
    job = load_job(os.path.join(ROOT, "jobs", "tray-1-1.json"))
    job["options"].update(engrave=[{"text": "Oak", "size": 12}], keepouts=[])
    lib = store.load(os.path.join(ROOT, "data"))
    _, plan, res = run_job(job, ROOT, lib, out_root=str(tmp_path))
    assert plan.ok, [m.text for m in plan.refusals]
    assert res.ok, res.report
    meta = json.load(open(os.path.join(res.dir, "design.json"), encoding="utf-8"))
    assert meta["plan"]["engravings"][0]["base"] > 0
