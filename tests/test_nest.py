# -*- coding: utf-8 -*-
"""Раскладка копий на заготовке: сколько влезает и когда план отказывает."""

import os

from boardcam.cam import nest
from boardcam.design.model import Blank, Design, Outline
from boardcam.geometry.region import Region
from boardcam.library import store
from boardcam.selection import rules

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _design(w=100.0, h=100.0, blank=(300.0, 200.0, 20.0)):
    outline = Outline("polygon", region=Region([(0, 0), (w, 0), (w, h), (0, h)]))
    return Design("probe", "cut", Blank(*blank, origin="corner"), blank[2], outline)


def test_geometry_counts():
    assert nest.capacity(100.0, 100.0, 300.0, 200.0, 10.0) == (2, 1)
    assert nest.capacity(100.0, 100.0, 300.0, 300.0, 10.0) == (2, 2)
    # деталь шире поля (заготовка минус запас на фрезу) - ноль
    assert nest.capacity(300.0, 100.0, 300.0, 300.0, 10.0) == (0, 2)


def test_offsets_centered():
    offs = nest.offsets(100.0, 100.0, 10.0, 2, 2)
    assert offs == [(-55.0, 0.0), (55.0, 0.0)]


def test_compute_single_keeps_place():
    lay = nest.compute(_design(), 1, Blank(300, 200, 20), 6.35)
    assert lay["count"] == 1 and lay["offsets"] == [(0.0, 0.0)]
    assert lay["max"] == 2


def test_compute_recenters_block():
    lay = nest.compute(_design(), 2, Blank(300, 200, 20), 6.35)
    xs = sorted(dx for dx, dy in lay["offsets"])
    assert abs(xs[0] + 103.175) < 1e-6
    assert abs(xs[1] - 3.175) < 1e-6
    assert all(abs(dy + 50.0) < 1e-6 for dx, dy in lay["offsets"])


def test_plan_refuses_too_many_parts():
    lib = store.load(os.path.join(ROOT, "data"))
    design = _design()
    plan = rules.plan(design, lib, None, {}, {"count": 3})
    assert not plan.ok
    codes = [m.code for m in plan.refusals]
    assert "selection.count_fit" in codes
    msg = [m for m in plan.refusals if m.code == "selection.count_fit"][0]
    assert msg.params["max"] == 2 and msg.params["count"] == 3


def test_plan_accepts_what_fits():
    lib = store.load(os.path.join(ROOT, "data"))
    plan = rules.plan(_design(), lib, None, {}, {"count": 2})
    assert plan.ok, [m.code for m in plan.refusals]
    assert plan.layout["max"] == 2
    assert len(plan.layout["offsets"]) == 2


def test_job_count_validation():
    from boardcam.jobs.jobfile import JobError, validate_job
    base = {"schema": 1, "name": "j", "shape": "tray", "options": {"count": 3}}
    assert validate_job(dict(base))["options"]["count"] == 3
    assert validate_job({"schema": 1, "name": "j", "shape": "tray", "options": {"count": 3.0}})["options"]["count"] == 3
    for bad in (0, -1, 100, "3", True):
        try:
            validate_job({"schema": 1, "name": "j", "shape": "tray", "options": {"count": bad}})
        except JobError:
            continue
        raise AssertionError("count %r accepted" % (bad,))
