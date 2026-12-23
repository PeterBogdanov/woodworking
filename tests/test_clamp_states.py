# -*- coding: utf-8 -*-
"""States of the clamp list (boardcam/selection/clamps.py) and its request POST /api/clamps."""

import http.server
import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from boardcam.design.model import Blank, Design, Engraving, Hole, Outline, Pocket
from boardcam.geometry.region import Region
from boardcam.jobs import run as runmod
from boardcam.library import store
from boardcam.scad import runner
from boardcam.selection import clamps, rules
from boardcam.server import make_handler

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LIB = store.load(os.path.join(ROOT, "data"))
# the part is 100 x 100 in the middle of a 300 x 200 blank: machine X 100..200, Y 50..150
FREE = {"id": "free", "kind": "rect", "x0": 0, "y0": 0, "x1": 40, "y1": 30, "z": 10}
EDGE = {"id": "edge", "kind": "rect", "x0": 202, "y0": 90, "x1": 215, "y1": 110, "z": 25}
ON_PART = {"id": "top", "kind": "circle", "cx": 150, "cy": 135, "r": 10, "z": 8}


def _rect(w, h, x=0.0, y=0.0):
    return Region([(x - w / 2.0, y - h / 2.0), (x + w / 2.0, y - h / 2.0), (x + w / 2.0, y + h / 2.0), (x - w / 2.0, y + h / 2.0)])


def _design(pocket=False, text=None, thick=20.0, **kw):
    return Design("probe", "cut", Blank(300.0, 200.0, 20.0), thick, Outline("polygon", region=_rect(100, 100)),
                  [Pocket("p", [_rect(60, 40)], 8, 0.0)] if pocket else (),
                  engravings=[Engraving("text1", "T", [text])] if text else (), **kw)


def _states(zones, design=None, tools=None, **options):
    res = clamps.check(design or _design(), LIB, None, tools, dict(options, keepouts=zones))
    return [c["state"] for c in res["clamps"]], [m["code"] for m in res["refusals"]], res


def test_states_follow_the_plan():
    states, refusals, res = _states([FREE, EDGE, ON_PART])
    assert states == ["free", "edge", "part"]
    assert refusals == ["selection.keepout_over_profile", "selection.keepout_over_part"]
    assert [(c["id"], c["z"]) for c in res["clamps"]] == [("free", 10.0), ("edge", 25.0), ("top", 8.0)]
    assert [m["code"] for m in res["notes"]] == ["selection.note.keepout_z"]
    assert _states([FREE, EDGE], keepout_profile="bridge")[:2] == (["free", "bridge"], [])
    assert _states([])[0] == []


@pytest.mark.parametrize("options", [{}, {"keepout_profile": "bridge"}, {"roundover": "outer"}, {"profile_mode": "flip"}, {"count": 2}])
@pytest.mark.parametrize("design", [_design(pocket=True), _design(holes=[Hole("h", (0, 40), 6, True)])], ids=["pocket", "hole"])
def test_the_short_plan_gives_the_statuses_of_the_full_one(design, options):
    """The list leaves out the bits for pockets; for the clamps it must be the same check."""
    zones = [dict(FREE, id="z%d" % i, x0=x, y0=y, x1=x + 25, y1=y + 25)
             for i, (x, y) in enumerate((x, y) for x in range(-20, 301, 40) for y in range(0, 200, 35))]
    options = dict(options, keepouts=zones)
    full = rules.plan(design, LIB, None, {}, options)
    short = rules.plan(design, LIB, None, {}, options, pocket_bits=False)
    assert [k["status"] for k in short.keepouts] == [k["status"] for k in full.keepouts]
    assert len({k["status"] for k in full.keepouts}) > 1 and len(full.keepouts) == len(zones)
    assert not short.ops and "rough" not in short.tools
    free = {c["id"] for c in clamps.check(design, LIB, None, {}, options)["clamps"] if c["state"] == "free"}
    assert free <= {k["id"] for k in full.keepouts if k["status"] == "ok"}


@pytest.mark.parametrize("tools, thick", [({"rough": "no-such-bit"}, 20.0), (None, 25.0)], ids=["bit", "thin blank"])
def test_not_free_when_the_job_is_refused_for_another_reason(tools, thick):
    states, refusals, _ = _states([FREE], _design(thick=thick), tools)
    assert states == ["unknown"]
    assert len(refusals) == 1 and "keepout" not in refusals[0]             # the reason goes along


def test_a_refused_clamp_stays_refused_whatever_else_is_wrong():
    states, refusals, _ = _states([FREE, ON_PART], _design(thick=25.0))
    assert states == ["unknown", "part"]
    assert refusals == ["selection.blank_thin", "selection.keepout_over_part"]


def test_engravings_are_compared_with_the_clamps_only_when_no_clamp_is_refused():
    design = _design(text=_rect(1.5, 20, 46))                              # 3 mm from the right edge of the part
    assert _states([FREE], design)[0] == ["free"]
    states, refusals, _ = _states([FREE, ON_PART], design)
    assert states == ["unknown", "part"] and refusals == ["selection.keepout_over_part"]
    states, refusals, _ = _states([FREE, EDGE], design, keepout_profile="bridge")
    assert states == ["free", "engrave"] and refusals == ["selection.engrave_keepout"]


def test_a_clamp_the_plan_does_not_know_is_unknown():
    plan = rules.plan(_design(), LIB, None, {}, {"keepouts": [FREE]}, pocket_bits=False)
    assert [c["state"] for c in clamps.states(plan, [FREE, dict(FREE, id="new")])["clamps"]] == ["free", "unknown"]
    plan.keepouts[0]["status"] = "something"
    assert clamps.states(plan, [FREE])["clamps"][0]["state"] == "unknown"


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("BOARDCAM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(runner, "OpenScad", lambda *a, **k: None)
    monkeypatch.setattr(runmod, "build_design", lambda *a, **k: (_design(pocket=True), runner.BuildResult()))
    httpd = http.server.HTTPServer(("127.0.0.1", 0), make_handler(ROOT, str(tmp_path / "jobs")))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def _ask(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def test_requests(server):
    job = {"schema": 1, "name": "job", "shape": "tray", "options": {"keepouts": [FREE, ON_PART]}}
    code, res = _ask(server + "/api/clamps", job)
    assert code == 200 and [c["state"] for c in res["clamps"]] == ["free", "part"]
    code, res = _ask(server + "/api/clamps", dict(job, options={"keepouts": [dict(FREE, x1=-5)]}))
    assert code == 400 and res["error"]["code"] == "errors.job.keepout"

    code, res = _ask(server + "/api/section?shape=tray&section_y=100")
    assert code == 200 and res["levels"] == [8.0] and res["blank"] == [[0.0, 100.0], [200.0, 300.0]]
    assert _ask(server + "/api/section?shape=tray")[1]["y"] == 100.0       # the middle
    for bad in ("nan", "x", "inf"):
        assert _ask(server + "/api/section?shape=tray&section_y=" + bad)[1]["error"]["code"] == "drawing.badY"
    assert _ask(server + "/api/section")[0] == 400


def test_the_page_learns_that_the_server_is_older_than_the_program(server, monkeypatch):
    from boardcam import server as module
    assert _ask(server + "/api/doctor")[1]["restart"] is False
    monkeypatch.setattr(module, "_code_state", lambda: [("boardcam/cli.py", 1, 1)])
    assert _ask(server + "/api/doctor")[1]["restart"] is True


def test_a_pocket_too_narrow_says_how_wide_it_is():
    """The number tells what to change: the pocket is 5 mm wide, the bits need more."""
    slot = Design("probe", "cut", Blank(300.0, 200.0, 20.0), 20.0, Outline("polygon", region=_rect(100, 100)),
                  [Pocket("p", [_rect(60, 5)], 8, 0.0)])
    said = {m.code: m.params for m in rules.plan(slot, LIB, None, {"finish": "whiteside_1372"}, lang="en").refusals}
    assert set(said) == {"selection.finish_fits", "selection.rough_fits"}
    assert all(abs(p["wide"] - 5.0) < 0.1 for p in said.values())
    assert said["selection.finish_fits"]["dia"] > 5.0 and said["selection.rough_fits"]["need"] > 5.0
