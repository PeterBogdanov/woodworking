# -*- coding: utf-8 -*-
"""Playback of a program: the browser parser must see the same moves the generator wrote."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from boardcam.design.model import Blank, Design, Engraving, Outline
from boardcam.geometry.region import Region
from boardcam.jobs.run import generate
from boardcam.library import store
from boardcam.selection import rules

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _node(script, *args):
    p = subprocess.run([NODE, "-e", script, ROOT] + list(args), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def _box(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """One file with tool changes: end mill, V-bit, profile."""
    lib = store.load(os.path.join(ROOT, "data"))
    design = Design("probe", "cut", Blank(160.0, 120.0, 12.0, origin="corner"), 12.0,
                    Outline("polygon", region=Region(_box(100, 70))),
                    engravings=[Engraving("t0", "T0", [Region(_box(40, 24))], depth=2.0)])
    plan = rules.plan(design, lib, None, {}, {"programs": "single"})
    assert plan.ok, [m.text for m in plan.refusals]
    res = generate(design, plan, lib, str(tmp_path_factory.mktemp("play") / "run"))
    return os.path.join(res.dir, "nc", res.files[0]["name"]), plan


PARSE = """
var P = require(process.argv[1] + '/ui/playback.js'), fs = require('fs');
var p = P.parse(fs.readFileSync(process.argv[2], 'utf8')), tl = P.timeline(p, {});
var mid = P.at(p, tl, tl.total / 2);
console.log(JSON.stringify({ moves: Array.from(p.moves), kind: Array.from(p.kind), tool: Array.from(p.tool),
  tools: p.tools, stops: tl.stops, total: tl.total, cut: tl.cut, mid: mid, line: Array.from(p.line) }));
"""


def test_parser_agrees_with_the_program_text(run):
    path, plan = run
    got = _node(PARSE, path)
    moves = np.array(got["moves"]).reshape(-1, 6)
    assert np.allclose(moves[1:, :3], moves[:-1, 3:])                   # one unbroken path
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    kind = np.array(got["kind"])
    for k in range(0, len(kind), 7):                                    # every move points at its own line
        words = lines[got["line"][k]].split("(")[0].split()
        assert words[0] == ("G1" if kind[k] else "G0") or words[0] == "G53"
        for axis, v in zip("XYZ", moves[k, 3:]):
            said = [w for w in words if w[0] == axis]
            if said and words[0] != "G53":
                assert float(said[0][1:]) == pytest.approx(v, abs=1e-3)
    assert [t["num"] for t in got["tools"] if t["num"]] == \
        list(dict.fromkeys(plan.tools[r]["num"] for r in ("clear", "engrave", "profile")))
    assert len(set(got["tool"])) == 2 and got["stops"] >= 3
    lowest = moves[kind == 1][:, 5].min()
    assert lowest == pytest.approx(-plan.profile["need"], abs=1e-3)
    assert 0 < got["cut"] < got["total"]


VIEW = """
function El(tag) { this.tag = tag; this.childNodes = []; this.on = {}; this.attrs = {}; this._t = ''; this.value = ''; }
El.prototype = {
  appendChild: function (c) { this.childNodes.push(c); return c; },
  removeChild: function (c) { this.childNodes.splice(this.childNodes.indexOf(c), 1); return c; },
  setAttribute: function (k, v) { this.attrs[k] = v; },
  addEventListener: function (k, f) { this.on[k] = f; },
  get firstChild() { return this.childNodes[0] || null; },
  get textContent() { return this._t + this.childNodes.map(function (c) { return c.nodeValue !== undefined ? c.nodeValue : c.textContent; }).join(''); },
  set textContent(v) { this._t = v; this.childNodes = []; }
};
global.document = { createElement: function (t) { return new El(t); }, createTextNode: function (v) { return { nodeValue: v }; } };
global.BoardcamPlayback = require(process.argv[1] + '/ui/playback.js');
global.requestAnimationFrame = function () { return 1; }; global.cancelAnimationFrame = function () {};
var make = require(process.argv[1] + '/ui/playback_view.js');
make = make.BoardcamPlaybackView || make;
var fs = require('fs'), log = [], path = null, root = new El('div'); root.ownerDocument = document;
var text = fs.readFileSync(process.argv[2], 'utf8');
var view = make({ root: root, files: [{ name: 'a.nc', minutes: 10 }], offset: [80, 60], tools: {}, toolOf: function () { return null; },
  t: function (k, p) { return k + (p ? JSON.stringify(p) : ''); }, load: function () { return Promise.resolve(text); },
  viewer: { setPath: function (p, c, k) { path = p; }, setRapidsVisible: function () {}, setPathProgress: function (m, f, p) { log.push([m, f, p]); } } });
function find(n, f) { if (n.tag && f(n)) return n; var kids = n.childNodes || []; for (var i = 0; i < kids.length; i++) { var r = find(kids[i], f); if (r) return r; } return null; }
setTimeout(function () {
  var play = find(root, function (n) { return n.tag === 'button'; }), out = { total: view._state().total, halts: [], xmax: 0 };
  for (var i = 0; i < path.length; i += 3) out.xmax = Math.max(out.xmax, Math.abs(path[i]));
  play.on.click(); view._step(0.1); out.step = view._state().time; out.playing = view._state().playing;
  for (var guard = 0; guard < 20000 && view._state().time < out.total; guard++) {
    if (!view._state().playing) { out.halts.push(view._state().time); play.on.click(); }
    view._step(0.25);
  }
  out.end = view._state(); out.last = log[log.length - 1]; out.text = root.textContent;
  view.dispose(); out.left = root.childNodes.length; out.empty = path.length;
  console.log(JSON.stringify(out));
}, 20);
"""


def test_panel_plays_stops_for_the_operator_and_reaches_the_end(run):
    out = _node(VIEW, run[0])
    assert out["total"] == 600                                          # scaled to the estimate of the run
    assert out["step"] == pytest.approx(2.0) and out["playing"]         # 0.1 s at 20x, the stop at 0 is passed
    assert len(out["halts"]) == 2                                       # the two later tool checks
    assert out["end"]["time"] == 600 and not out["end"]["playing"]
    assert out["xmax"] <= 81                                            # part coordinates, not the blank corner
    assert "playback.tool" in out["text"] and "playback.time" in out["text"]
    assert out["left"] == 0 and out["empty"] == 0


def test_the_check_before_the_first_start_does_not_halt_playback(tmp_path):
    f = tmp_path / "p.nc"
    f.write_text("G21 G17 G90\nM5\nM0 (CHECK)\nS16000 M3\nG0 X1 Y1\nG1 Z-1 F100\nM0 (LOOK)\nG1 X5\nM5\nM30\n", encoding="utf-8")
    assert _node(PARSE, str(f))["stops"] == 1
