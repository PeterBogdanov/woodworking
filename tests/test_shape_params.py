# -*- coding: utf-8 -*-
"""Parameters shown in the job editor: every shape must offer the part and the blank size."""

import glob
import os

import pytest

from boardcam import trace
from boardcam.jobs.run import build_design
from boardcam.preview.topview import topview_svg
from boardcam.scad.runner import find_openscad
from boardcam.sweep import customizer_params, shape_params

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
needs_openscad = pytest.mark.skipif(find_openscad() is None, reason="OpenSCAD is not installed")

SKETCH = """// === PARAMETERS ===
blank_x = 260;                 // overall stock X extent
blank_y = 200;
blank_thick = 25;              // overall stock thickness
thick = 20;
style = "round";               // corner style
handle = true;
ratio = blank_x / 2;           // derived, not a parameter
export = "";
$fn = 64;
module outline_region(seg = 0) { square([%s, 100], center = true); }
inside = 5;
echo(boardcam_design = [["schema", 1], ["shape", "sketch"], ["variant", "custom"], ["units", "mm"],
    ["blank", [blank_x, blank_y, blank_thick]], ["origin", "corner"], ["thick", thick],
    ["outline", ["svg", "outline"]], ["features", []], ["derived", []], ["messages", []]]);
if (export == "outline") outline_region(); else linear_extrude(thick) outline_region();
"""


def _write(tmp_path, text, name="s"):
    os.makedirs(str(tmp_path / "shapes"), exist_ok=True)
    p = str(tmp_path / "shapes" / (name + ".scad"))
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


def test_plain_assignments_of_a_sketch_are_parameters(tmp_path):
    p = _write(tmp_path, SKETCH % "ratio")
    got = {d["name"]: d for d in shape_params(p)}
    assert list(got) == ["blank_x", "blank_y", "blank_thick", "thick", "style", "handle"]
    assert got["blank_x"]["default"] == "260" and got["blank_x"]["label"] == "overall stock X extent"
    assert got["style"]["default"] == "round" and got["handle"]["values"] == ["true", "false"]
    assert customizer_params(p) == []                           # the sweep still wants explicit ranges


def test_ranges_and_labels_above_the_line_are_kept():
    p = os.path.join(ROOT, "shapes", "board_v3.scad")
    got = shape_params(p)
    assert [(d["name"], d["default"], d["values"]) for d in got] == customizer_params(p)
    assert got[0]["label"]


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(ROOT, "shapes", "*.scad"))), ids=os.path.basename)
def test_every_shape_offers_the_blank_and_the_thickness(path):
    names = [d["name"] for d in shape_params(path)]
    assert {"blank_x", "blank_y", "blank_thick", "thick"} <= set(names)
    assert not {"export", "floor_style", "seg_2d"} & set(names)


@needs_openscad
def test_override_of_a_plain_parameter_reaches_openscad(tmp_path):
    _write(tmp_path, SKETCH % "ratio")
    design, _ = build_design(str(tmp_path), "s", overrides={"blank_x": 300, "thick": 18}, want_stl=False)
    x0, _, x1, _ = design.outline.bbox()
    assert (design.blank.size_x, design.thick) == (300, 18) and x1 - x0 == pytest.approx(150)
    svg = topview_svg(design, [], [])
    assert 'data-part="150 100 18"' in svg and 'data-blank="300 200 25"' in svg


@needs_openscad
def test_size_of_a_traced_shape_stretches_the_part(tmp_path):
    res = trace.TraceResult()
    res.outline_pts = [[-100.0, -60.0], [100.0, -60.0], [100.0, 60.0], [-100.0, 60.0]]
    res.pocket_pts = [[-80.0, -40.0], [80.0, -40.0], [80.0, 40.0], [-80.0, 40.0]]
    res.metrics = {"outline_width_mm": 200.0, "outline_height_mm": 120.0, "measured_min_wall_mm": 20.0}
    _write(tmp_path, trace.generate_scad(res, trace.SketchSpec()))
    design, _ = build_design(str(tmp_path), "s", overrides={"size_x": 150, "blank_y": 200}, want_stl=False)
    x0, y0, x1, y1 = design.outline.bbox()
    assert (x1 - x0, y1 - y0) == (pytest.approx(150, abs=0.05), pytest.approx(120, abs=0.05))
    px0, _, px1, _ = design.pockets[0].regions[0].bbox()
    assert px1 - px0 == pytest.approx(120, abs=0.05)
