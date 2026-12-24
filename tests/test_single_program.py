# -*- coding: utf-8 -*-
"""One program with tool changes: grouping, RTS-2 tool change format, lint per tool."""

import os
import re

import pytest

from boardcam.design.model import Blank, Design, Outline
from boardcam.geometry.region import Region
from boardcam.jobs.jobfile import JobError, load_job, validate_job
from boardcam.jobs.run import generate
from boardcam.library import store
from boardcam.post import redline
from boardcam.selection import rules
from boardcam.verify import lint

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CLAMP = {"id": "c", "kind": "rect", "x0": 5, "y0": 80, "x1": 30, "y1": 120, "z": 25}


def _design():
    outline = Outline("polygon", region=Region([(-50, -50), (50, -50), (50, 50), (-50, 50)]))
    return Design("probe", "cut", Blank(300.0, 200.0, 20.0, origin="corner"), 20.0, outline)


def _run(tmp_path, lang="en", lib=None, **options):
    lib = lib or store.load(os.path.join(ROOT, "data"))
    options = dict({"programs": "single", "roundover": "outer", "keepouts": [CLAMP]}, **options)
    plan = rules.plan(_design(), lib, None, {}, options, lang=lang)
    if not plan.ok:
        return plan, None
    return plan, generate(_design(), plan, lib, str(tmp_path / "run"), lang=lang)


def _code(path):
    return [line.partition("(")[0].strip() for line in path.read_text(encoding="utf-8").splitlines()]


def test_option_is_validated():
    job = {"name": "a", "shape": "tray", "options": {"programs": "single"}}
    assert validate_job(job)["options"]["programs"] == "single"
    with pytest.raises(JobError):
        validate_job({"name": "a", "shape": "tray", "options": {"programs": "both"}})


def test_default_keeps_separate_files_without_tool_change(tmp_path):
    plan, res = _run(tmp_path, programs="separate")
    assert [f["name"] for f in res.files] == [op.filename for op in plan.ops]
    assert len(res.files) == 2
    for f in res.files:
        code = _code(tmp_path / "run" / "nc" / f["name"])
        assert "M6" not in code and not any(re.match(r"T\d", c) for c in code)


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_single_program_changes_tools_the_rts2_way(tmp_path, lang):
    plan, res = _run(tmp_path, lang=lang)
    assert res.ok, res.report
    assert [f["name"] for f in res.files] == ["01_all_tools.nc"]
    code = _code(tmp_path / "run" / "nc" / "01_all_tools.nc")
    nums = [plan.tools[op.role]["num"] for op in plan.ops]
    changes = [i for i, c in enumerate(code) if c == "M6"]
    assert [code[i - 1] for i in changes] == ["T%d" % n for n in nums]      # T and M6 on separate lines
    assert code.count("M30") == 1 and code[-1] == "M30"
    for i in changes:
        assert code[i - 3:i - 1] == ["M5", "G53 G0 Z0"]     # stopped and at the top before the change
        assert code[i + 1] == "M0"                          # the operator checks the bit
        assert code[i + 2:i + 5] == ["G21 G17 G90", "G54", "G53 G0 Z0"]
        assert re.match(r"G0 X\S+ Y\S+$", code[i + 5])      # travel at the top, clamps are below
        assert re.match(r"S\d+ M3$", code[i + 6]) and code[i + 7] == "G4 P5.0"
        assert re.match(r"G0 Z\S+$", code[i + 8])
    assert not any("M6" in c and c != "M6" for c in code)
    with open(str(tmp_path / "run" / "nc" / "01_all_tools.nc"), encoding="utf-8") as f:
        stops = [line for line in f.read().split("\n") if line.startswith("M0")]
    assert ["PWM" in line for line in stops] == [True] + [False] * (len(changes) - 1)   # the laser check once, before the first start


def test_cutting_moves_are_the_same_as_in_separate_files(tmp_path):
    _, one = _run(tmp_path / "a")
    _, many = _run(tmp_path / "b", programs="separate")
    cuts = lambda run, files: [c for f in files for c in _code(run / "run" / "nc" / f["name"]) if c.startswith("G1")]
    assert cuts(tmp_path / "a", one.files) == cuts(tmp_path / "b", many.files)


def test_surfacing_and_the_flipped_side_stay_separate(tmp_path):
    lib = store.load(os.path.join(ROOT, "data"))
    d = _design()
    d.blank.thick = 22.0
    plan = rules.plan(d, lib, None, {}, {"programs": "single", "flatten": "on", "profile_mode": "flip",
                                         "roundover": "outer"})
    assert plan.ok, [m.code for m in plan.refusals]
    assert [op.filename for op in plan.ops] == ["00_flatten_top.nc", "01_all_tools.nc", "01_all_tools.nc",
                                                "03b_profile_bottom_FLIP.nc"]


@pytest.mark.parametrize("num, code", [(None, "selection.tool_num_missing"), (5, "selection.tool_num_duplicate")])
def test_tool_numbers_must_be_present_and_unique(tmp_path, num, code):
    lib = store.load(os.path.join(ROOT, "data"))
    for t in lib.tools["tools"] if isinstance(lib.tools, dict) else lib.tools:
        if "roundover" in t["roles"]:
            t["num"] = num
    plan, res = _run(tmp_path, lib=lib)
    assert res is None and code in [m.code for m in plan.refusals]
    assert _run(tmp_path, lib=lib, programs="separate")[1].ok


def test_lint_uses_the_radius_of_the_active_tool(tmp_path):
    f = tmp_path / "p.nc"
    text = "G53 G0 Z0\nT%d\nM6\nG53 G0 Z0\nG0 X40 Y100\nG0 Z9\nG1 Z-1 F100\n"
    ko = {"id": "c", "z": 5.0, "ring_nc": [(5, 80), (30, 80), (30, 120), (5, 120)]}
    check = lambda n: lint.check_nc(str(f), _design().blank, 20.0, 1.2, 9.0, keepouts=[ko],
                                    tool_radii={1: 3.0, 2: 17.0})
    f.write_text(text % 1)
    assert check(1) == []
    f.write_text(text % 2)
    assert len(check(2)) == 1


def test_same_tool_in_a_row_is_not_changed():
    class G:
        L = ["G0 X1 Y2", "G1 Z-1 F100", "M05", "M30"]
    tool = {"name": "Bit", "num": 3, "dia": 6.0, "rpm": 16000, "dial": 2.8}
    ctx = {"zero": "z", "blank": _design().blank, "z_safe": 9.0, "machine": {}}
    text = redline.render_multi("t", [("a", tool, G), ("b", tool, G)], ctx)
    assert text.count("\nM6\n") == 1 and text.count(" M3\n") == 2 and text.count("M30") == 1


def test_example_job_in_one_program(tmp_path):
    from boardcam.jobs.run import run_job
    from boardcam.scad import runner
    try:
        runner.OpenScad()
    except runner.OpenScadError:
        pytest.skip("OpenSCAD is not installed")
    job = load_job(os.path.join(ROOT, "jobs", "leaf-maple-300-walnut.json"))
    job["options"].update(programs="single", keepouts=[])
    _, plan, res = run_job(job, ROOT, store.load(os.path.join(ROOT, "data")), out_root=str(tmp_path), heightmap=False)
    assert res.ok, res.report
    assert [f["name"] for f in res.files][-1] == "01_all_tools.nc"
    assert len({plan.tools[op.role]["num"] for op in plan.ops}) >= 3
