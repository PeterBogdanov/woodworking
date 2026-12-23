# -*- coding: utf-8 -*-
"""Every example job that comes with the program must build."""

import glob
import os

import pytest

from boardcam import paths
from boardcam.jobs import jobfile
from boardcam.jobs.run import design_for_job
from boardcam.library import store
from boardcam.scad import runner
from boardcam.selection import rules

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


pytestmark = pytest.mark.skipif(runner.find_openscad() is None, reason="OpenSCAD is not installed")


def _design(name):
    job, lib = jobfile.load_job(os.path.join(ROOT, "jobs", name)), store.load(*paths.library_dirs(ROOT))
    return job, lib, design_for_job(job, ROOT, lib, want_stl=False)[0]


@pytest.mark.parametrize("name", sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "jobs", "*.json"))))
def test_shape_of_an_example_job_has_no_errors(name):
    _, _, design = _design(name)
    assert [m.code for m in design.messages if m.level == "error"] == []


def test_clamp_example_gets_a_plan():
    """The narrow pocket of board_v3 needs a fillet between the 9.5 mm of the bowl bit and its own width."""
    job, lib, design = _design("clamp-test.json")
    plan = rules.plan(design, lib, job["material"], job["tools"], job["options"], lang="en")
    assert plan.ok, [m.text for m in plan.refusals]
    assert [o.kind for o in plan.ops] == ["rough", "finish", "profile"]
