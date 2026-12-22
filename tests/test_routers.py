# -*- coding: utf-8 -*-
"""Router list in machine.json: active router, dial scale, program header."""

import copy
import json
import os
import types

import pytest

from boardcam.library.store import active_router, dial_for, validate_machine
from boardcam.post.redline import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def machine():
    with open(os.path.join(ROOT, "data", "machine.json"), encoding="utf-8") as f:
        return json.load(f)


def test_shipped_machine_has_both_routers(machine):
    assert validate_machine(machine) == []
    assert {"makita_rt0701c", "bauer_23121eb"} <= {r["id"] for r in machine["routers"]}


@pytest.mark.parametrize("rpm, dial", [
    (8000, 1.0), (10000, 1.0), (13000, 2.0), (16000, 2.6), (18000, 3.0),
    (22000, 4.0), (27000, 5.0), (30000, 6.0), (40000, 6.0),
])
def test_bauer_dial_follows_manual_table(machine, rpm, dial):
    machine["router"] = "bauer_23121eb"
    assert dial_for(machine, rpm) == pytest.approx(dial)


def test_makita_dial_and_legacy_format(machine):
    machine["router"] = "makita_rt0701c"
    assert dial_for(machine, 16000) == pytest.approx(2.8)
    legacy = {"router": "Makita RT0701C", "dial": {"k": 5000.0, "b": 2000.0}}
    assert active_router(legacy)["name"] == "Makita RT0701C"
    assert dial_for(legacy, 16000) == pytest.approx(2.8)


def test_validation_rejects_bad_routers(machine):
    def codes(change):
        m = copy.deepcopy(machine)
        change(m)
        return [e["code"] for e in validate_machine(m)]

    assert codes(lambda m: m.update(router="nope")) == ["errors.library.router_unknown"]
    assert codes(lambda m: m.update(routers={})) == ["errors.library.routers_list"]
    assert "errors.library.routers_list" in codes(lambda m: m["routers"].append(m["routers"][0]))
    for dial in ({}, {"k": 0, "b": 1}, {"points": [[1, 10000]]}, {"points": [[1, 13000], [2, 10000]]}):
        assert codes(lambda m: m["routers"][0].update(dial=dial)) == ["errors.library.router_record"]


@pytest.mark.parametrize("router, expected", [
    ("bauer_23121eb", "Bauer 23121E-B DIAL ~1.7"),
    ("makita_rt0701c", "Makita RT0701C DIAL ~2.0"),
])
def test_header_names_active_router_without_tool_dial(machine, router, expected):
    machine["router"] = router
    blank = types.SimpleNamespace(size_x=100.0, size_y=100.0, thick=20.0, origin="corner")
    tool = {"name": "surfacing", "dia": 34.9, "rpm": 12000, "feed": 1000, "plunge": 200, "ramp": 500}
    ctx = {"zero": "-", "blank": blank, "z_safe": 9.0, "machine": machine}
    text = render("t", tool, ctx, types.SimpleNamespace(L=["M5", "M30"]), lang="en")
    assert expected in text
