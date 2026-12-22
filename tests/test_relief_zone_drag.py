# -*- coding: utf-8 -*-
"""Geometry helpers of ui/relief_layout.js used to drag/resize keep-out zones (run in node).

Draft: qwen3-coder:30b via dispatcher; expectations and harness fixed by lead.
"""

import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")

SCRIPT = r"""
global.window = {};
require(process.argv[1]);
const L = window.BoardcamReliefLayout;
const rect = {id: 'a', kind: 'rect', x0: 0, y0: 0, x1: 30, y1: 30, z: 10};
const circ = {id: 'c', kind: 'circle', cx: 10, cy: 10, r: 5, z: 5};
const poly = {id: 'p', kind: 'polygon', points: [[0, 0], [30, 0], [30, 30]], z: 5};
const before = JSON.stringify([rect, circ, poly]);
const out = {
  moveRect: L.moveZone(rect, 5.3, -2.7),
  moveCirc: L.moveZone(circ, 5.3, -2.7),
  movePoly: L.moveZone(poly, 5.3, -2.7),
  resizeGrow: L.resizeRect(rect, 'x1y1', 50, 40),
  resizeFlip: L.resizeRect(rect, 'x0y0', 40, 35),
  resizeMin: L.resizeRect(rect, 'x1y1', 0, 0),
  radius: L.resizeCircle(circ, 13, 14),
  radiusMin: L.resizeCircle(circ, 10, 10),
  drawn: L.drawnRect({x: 40.2, y: 5}, {x: 10, y: 25.6}),
  click: L.drawnRect({x: 40, y: 5}, {x: 41, y: 30}),
};
out.unchanged = JSON.stringify([rect, circ, poly]) === before;
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def res():
    if NODE is None:
        pytest.skip("node is not installed")
    p = subprocess.run(
        [NODE, "-e", SCRIPT, os.path.join(ROOT, "ui", "relief_layout.js")],
        capture_output=True, text=True, timeout=60,
    )
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def box(z):
    return [z["x0"], z["y0"], z["x1"], z["y1"]]


def test_move_rect_snaps_and_keeps_fields(res):
    z = res["moveRect"]
    assert box(z) == [5.5, -2.5, 35.5, 27.5]
    assert z["id"] == "a" and z["z"] == 10 and z["kind"] == "rect"


def test_move_circle_and_polygon(res):
    assert (res["moveCirc"]["cx"], res["moveCirc"]["cy"], res["moveCirc"]["r"]) == (15.5, 7.5, 5)
    assert res["movePoly"]["points"] == [[5.5, -2.5], [35.5, -2.5], [35.5, 27.5]]


def test_inputs_not_mutated(res):
    assert res["unchanged"] is True


def test_resize_rect(res):
    assert box(res["resizeGrow"]) == [0, 0, 50, 40]
    assert box(res["resizeFlip"]) == [30, 30, 40, 35]
    assert box(res["resizeMin"]) == [0, 0, 0.5, 0.5]


def test_resize_circle(res):
    assert res["radius"]["r"] == 5
    assert res["radiusMin"]["r"] == 0.5


def test_drawn_rect_is_normalized_and_ignores_clicks(res):
    assert box(res["drawn"]) == [10, 5, 40, 25.5]
    assert res["click"] is None
