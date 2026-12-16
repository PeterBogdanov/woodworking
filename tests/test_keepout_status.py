# -*- coding: utf-8 -*-
"""Тесты статусов keep-out зон."""

import os

from boardcam.design.model import Blank, Design, Outline
from boardcam.geometry.region import Region
from boardcam.library import store
from boardcam.selection import rules

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _design():
    outline = Outline("polygon", region=Region([(-50, -50), (50, -50), (50, 50), (-50, 50)]))
    return Design("probe", "cut", Blank(300.0, 200.0, 20.0, origin="corner"), 20.0, outline)


def test_clear_zone_is_ok():
    lib = store.load(os.path.join(ROOT, "data"))
    design = _design()
    plan = rules.plan(design, lib, None, {}, {"keepouts": [{"id": "fl", "kind": "rect", "x0": 0, "y0": 0, "x1": 20, "y1": 15, "z": 10}]})
    assert plan.ok is True
    assert plan.keepouts[0]["status"] == "ok"
    assert plan.keepout_clearance is not None
    d = plan.to_dict()
    assert d["keepouts"] == [{"id": "fl", "z": 10.0, "status": "ok", "ring_m": [[0, 0], [20, 0], [20, 15], [0, 15]]}]


def test_zone_over_part():
    lib = store.load(os.path.join(ROOT, "data"))
    design = _design()
    plan = rules.plan(design, lib, None, {}, {"keepouts": [{"id": "mid", "kind": "circle", "cx": 150, "cy": 100, "r": 10, "z": 8}]})
    assert plan.ok is False
    assert plan.keepouts[0]["status"] == "over_part"
    codes = [m.code for m in plan.refusals]
    assert "selection.keepout_over_part" in codes
    d = plan.to_dict()
    assert d["keepouts"][0]["status"] == "over_part"


def test_zone_over_profile():
    lib = store.load(os.path.join(ROOT, "data"))
    design = _design()
    plan = rules.plan(design, lib, None, {}, {"keepouts": [{"id": "edge", "kind": "rect", "x0": 202, "y0": 90, "x1": 215, "y1": 110, "z": 8}]})
    assert plan.keepouts[0]["status"] == "over_profile"
    codes = [m.code for m in plan.refusals]
    assert "selection.keepout_over_profile" in codes


def test_no_keepouts():
    lib = store.load(os.path.join(ROOT, "data"))
    design = _design()
    plan = rules.plan(design, lib, None, {}, {})
    assert plan.keepouts == []
    assert plan.keepout_clearance is None
    d = plan.to_dict()
    assert d["keepouts"] == []
