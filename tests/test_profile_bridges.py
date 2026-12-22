# -*- coding: utf-8 -*-
"""Clamps on the profile line: the tool lifts over them and leaves the material."""

import math
import os

import pytest

from boardcam.cam.ops import densify, free_runs
from boardcam.design.model import Blank, Design, Hole, Outline
from boardcam.geometry.polyline import dist_to_poly, point_inside
from boardcam.geometry.region import Region
from boardcam.jobs.jobfile import JobError, validate_job
from boardcam.jobs.run import generate
from boardcam.library import store
from boardcam.selection import rules
from boardcam.verify import lint

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# the part is 100 x 100 in the middle of a 300 x 200 blank: machine X 100..200, Y 50..150
EDGE = {"id": "edge", "kind": "rect", "x0": 202, "y0": 90, "x1": 215, "y1": 110, "z": 25}
ON_PART = {"id": "top", "kind": "rect", "x0": 140, "y0": 135, "x1": 160, "y1": 180, "z": 25}


def _design(holes=(), thick=20.0):
    outline = Outline("polygon", region=Region([(-50, -50), (50, -50), (50, 50), (-50, 50)]))
    return Design("probe", "cut", Blank(300.0, 200.0, thick, origin="corner"), thick, outline, holes=holes)


def _plan(zones, design=None, **options):
    lib = store.load(os.path.join(ROOT, "data"))
    return rules.plan(design or _design(), lib, None, {}, dict({"keepouts": zones}, **options)), lib


def _codes(plan):
    return [m.code for m in plan.refusals]


def test_default_still_refuses():
    assert "selection.keepout_over_profile" in _codes(_plan([EDGE])[0])
    assert "selection.keepout_over_part" in _codes(_plan([ON_PART])[0])


def test_bridge_status_and_note():
    plan, _ = _plan([EDGE, ON_PART], keepout_profile="bridge")
    assert plan.ok, _codes(plan)
    assert [k["status"] for k in plan.keepouts] == ["bridge", "bridge"]
    notes = [m for m in plan.notes if m.code == "selection.note.keepout_bridge"]
    assert len(notes) == 2 and notes[0].params["out"] > 25 + 20
    assert 15 < notes[0].params["mm"] < 25      # 20 mm clamp


@pytest.mark.parametrize("zone, options, design", [
    ({"id": "m", "kind": "circle", "cx": 150, "cy": 100, "r": 10, "z": 8}, {}, None),       # not on the profile
    (ON_PART, {"roundover": "outer"}, None),
    (ON_PART, {"profile_mode": "flip"}, None),
    (ON_PART, {}, _design(holes=[Hole("h", (0, 40), 6, True)])),                             # hole under the clamp
    ({"id": "all", "kind": "rect", "x0": 80, "y0": 30, "x1": 220, "y1": 170, "z": 8}, {}, None),
])
def test_bridge_is_refused_where_it_is_not_safe(zone, options, design):
    plan, _ = _plan([zone], design=design, keepout_profile="bridge", **options)
    assert "selection.keepout_over_part" in _codes(plan)


def _check_program(path, zones, radius):
    """Every cutting move stays away from the clamps, travel over them is above their top."""
    x = y = 0.0
    z = 100.0
    lowest = 0.0
    for line in path.read_text(encoding="utf-8").splitlines():
        words = {w[0]: float(w[1:]) for w in line.split("(")[0].split() if w[0] in "XYZ"}
        nx, ny, nz = words.get("X", x), words.get("Y", y), words.get("Z", z)
        n = max(1, int(math.hypot(nx - x, ny - y) * 2))
        for k in range(n + 1):
            p = (x + (nx - x) * k / n, y + (ny - y) * k / n)
            for zone in zones:
                ring = [(zone["x0"], zone["y0"]), (zone["x1"], zone["y0"]), (zone["x1"], zone["y1"]), (zone["x0"], zone["y1"])]
                if words and (point_inside(p, ring) or dist_to_poly(p, ring) < radius):
                    assert min(z, nz) >= zone["z"] + 2.0 - 1e-6, line
        x, y, z = nx, ny, nz
        lowest = min(lowest, z)
    return lowest


@pytest.mark.parametrize("count", [1, 2])
def test_program_lifts_over_clamps_and_cuts_the_rest(tmp_path, count):
    zones = [EDGE, ON_PART] if count == 1 else [dict(EDGE, x0=145, x1=158, y0=80, y1=90)]
    plan, lib = _plan(zones, keepout_profile="bridge", count=count)
    assert plan.ok, _codes(plan)
    out = tmp_path / "run"
    res = generate(_design(), plan, lib, str(out))
    assert res.ok, res.report
    path = next((out / "nc").glob("03_*.nc"))
    radius = plan.tools["profile"]["dia"] / 2.0
    assert _check_program(path, zones, radius) == pytest.approx(-21.2, abs=0.01)
    assert "CLAMPS ON THE PROFILE" in path.read_text(encoding="utf-8")


def test_free_runs_cover_the_path_outside_the_zones():
    path = densify([(0, 0), (100, 0), (100, 100), (0, 100)])
    ring = [(40, -5), (60, -5), (60, 5), (40, 5)]
    runs = free_runs(path, [ring], 4.0)
    assert len(runs) == 1
    cut = [path[i] for i in runs[0]]
    assert cut[0][0] >= 64.0 and cut[-1][0] <= 36.0 and len(cut) >= 400 - 31
    assert free_runs(path, [[(40, 40), (60, 40), (60, 60), (40, 60)]], 4.0) is None


def test_lint_sees_a_clamp_between_the_ends_of_a_move(tmp_path):
    zone = {"id": "k", "z": 25.0, "ring_m": [(40, 40), (60, 40), (60, 60), (40, 60)]}

    def problems(z):
        p = tmp_path / "a.nc"
        p.write_text("G21 G90\nG0 Z%g\nG0 X10 Y50\nG0 X90 Y50\n" % z, encoding="utf-8")
        return lint.check_nc(str(p), Blank(300, 200, 20), 20.0, 1.2, 30.0, lang="en", keepouts=[zone], tool_radius=3.0)

    assert len(problems(3)) == 1 and "keep-out" in problems(3)[0]
    assert problems(27) == []


def test_job_option_is_validated():
    job = {"schema": 1, "name": "t", "shape": "tray", "options": {"keepout_profile": "bridge"}}
    assert validate_job(job)["options"]["keepout_profile"] == "bridge"
    with pytest.raises(JobError):
        validate_job(dict(job, options={"keepout_profile": "jump"}))
