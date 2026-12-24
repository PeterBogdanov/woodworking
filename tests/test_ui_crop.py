# -*- coding: utf-8 -*-
"""ui/crop.js: arithmetic of the crop frame, run in node."""

import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")


def js(expr):
    out = subprocess.run([NODE, "-e", "const C=require('./ui/crop.js');console.log(JSON.stringify(%s))" % expr],
                         cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_crop_frame():
    r = js("""{
      out: C.dragged({x0:.2,y0:.2,x1:.6,y1:.6}, 'move', 9, -9),
      corner: C.dragged({x0:.25,y0:.25,x1:.75,y1:.75}, 'nw', -.25, .125),
      crossed: C.dragged({x0:.2,y0:.2,x1:.6,y1:.6}, 'se', -9, -9),
      back: C.drawn({x:.75,y:.5}, {x:.25,y:-3}), tap: C.drawn({x:.5,y:.5}, {x:.51,y:.9}),
      px: C.pixels({x0:.25,y0:.5,x1:.75,y1:1}, 400, 200), whole: C.pixels(C.full(), 401, 203),
      big: C.fit(4000, 3000, 1600), small: C.fit(300, 200, 1600), full: C.isFull(C.full())}""")
    assert r["out"] == pytest.approx({"x0": .6, "y0": 0, "x1": 1, "y1": .4})          # stays inside the photo
    assert r["corner"] == {"x0": 0, "y0": .375, "x1": .75, "y1": .75}
    assert r["crossed"] == pytest.approx({"x0": .2, "y0": .2, "x1": .25, "y1": .25})   # never turns inside out
    assert r["back"] == {"x0": .25, "y0": 0, "x1": .75, "y1": .5} and r["tap"] is None
    assert r["px"] == {"x": 100, "y": 100, "w": 200, "h": 100}
    assert r["whole"] == {"x": 0, "y": 0, "w": 401, "h": 203}
    assert r["big"] == {"w": 1600, "h": 1200} and r["small"] == {"w": 300, "h": 200} and r["full"]
