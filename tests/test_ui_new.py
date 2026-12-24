# -*- coding: utf-8 -*-
"""The new look (ui/new.js, ui/new.css): the page scripts run in node on a stand-in DOM (ui_dom.js)."""

import json
import os
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
node_only = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _read(name):
    with open(os.path.join(ROOT, "ui", name), encoding="utf-8") as f:
        return f.read()


class _Tree(HTMLParser):
    VOID = {"input", "link", "meta", "br", "hr", "img"}

    def __init__(self, text):
        super().__init__()
        self.root = ["#root", {}, []]
        self.open = [self.root]
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        node = [tag, {k: v or "" for k, v in attrs}, []]
        self.open[-1][2].append(node)
        if tag not in self.VOID:
            self.open.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i][0] == tag:
                del self.open[i:]
                return

    def handle_data(self, data):
        if data.strip():
            self.open[-1][2].append(data)


def _page(tmp_path, look, scene=""):
    tree = tmp_path / "tree.json"
    tree.write_text(json.dumps(_Tree(_read("index.html")).root), encoding="utf-8")
    p = subprocess.run([NODE, os.path.join(ROOT, "tests", "ui_dom.js"), ROOT, str(tree), look, scene],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout.splitlines()[-1])
    assert out["errors"] == []
    # a picture next to every job, shape, bit, clamp and run; a job that does not build says why
    assert out["thumbs"] == {"jobs": ["data:image/svg+xml,%3Csvg%2F%3E"], "failed": [None, out["thumbs"]["failed"][1]],
                             "most": 1, "bits": True, "clamps": 2, "shape": 1, "runs": ["/runs/j1/s/preview.svg"]}
    assert "no shape" in out["thumbs"]["failed"][1]
    return out


@node_only
def test_new_look(tmp_path):
    out = _page(tmp_path, "new")
    assert out["rail"]
    # every field of the job has a place in the steps; these two buttons are replaced by the main button
    assert out["leftBehind"] == ["job-plan", "job-generate"]
    assert out["blank"] == ["blank_x", "blank_y", "blank_thick"]
    # so have the fields of surfacing and relief; a sketch is a way to begin a job, not a tab
    assert out["leftOut"] == [[], [], []]
    assert out["theme"] == ["light", "light", True, 2]
    assert out["ways"] == [False, True, False]
    assert out["sketch"] == [True, False, True, "Hand-drawn sketch"] and out["returned"]
    assert (out["bits"], out["plans"]) == (2, 1)             # planned once by itself, not in a loop
    assert out["checked"][3:] == ["ok", "ok"]
    assert len(out["links"]) == 3 and all(out["links"])
    assert out["viewer"] and out["viewerInRuns"]
    # the router is set by hand: one setting for all programs is shown once, different ones next to each program
    assert out["settings"] == [0, 3]
    assert out["twoSettings"] == [["2.6", "16000"], ["3.2", "18000"]]
    # an edit takes the verdict and the programs off the screen
    assert out["edited"] == {"steps": ["", "", "", "stale", ""], "links": [None], "note": True, "tag": True}
    # a run with problems gives no programs to take to the machine
    assert out["bad"]["steps"][3:] == ["bad", "bad"]
    assert out["bad"]["links"] == [None, None, None]
    assert out["bad"]["banner"] == "banner bad"
    # a refusal leads to the step where it is fixed; programs are made only by the button
    assert out["refused"] == {"steps": ["", "", "", "refused", ""], "generated": 2}
    assert out["fixOn"] == 1
    # switching the look takes the unsaved job along
    assert (out["draft"], out["saved"]) == (4, "classic")


@node_only
def test_classic_look_is_untouched(tmp_path):
    out = _page(tmp_path, "classic")
    assert not out["rail"] and out["editor"]
    assert out["asked"] == 0                                 # no section and no clamp list here
    assert (out["draft"], out["saved"]) == (1, "new")


@node_only
def test_a_clamp_is_free_only_after_the_answer_for_these_parameters(tmp_path):
    out = _page(tmp_path, "new", "clamps")
    known, unknown = "free,part", "unknown,unknown"
    assert out["waiting"] == unknown                         # asked, no answer yet
    assert out["answered"] == known and out["icons"] == ["n-state ok", "n-state bad"]
    assert out["edited"] == unknown                          # at once, not after the next answer
    assert out["late"] == unknown                            # an answer for the parameters before the last edit
    assert out["again"] == known
    assert out["invalid"] == [unknown, 0]                    # an empty field: nothing to ask about
    # coordinates are folded, the height of every clamp is not; a wrong number unfolds its clamp
    assert out["folds"] == [[False, False], [1, 1], [True, False]]
    assert out["fixed"] == known
    assert out["typing"] == out["count"] == unknown and out["counted"] == known
    assert out["library"] == unknown and out["rechecked"] == known
    assert out["failed"][0] == unknown and "no connection" in out["failed"][1]
    assert out["retried"] == known
    # answers that say nothing about these clamps
    assert out["empty"] == out["strange"] == out["others"] == unknown
    # programs that failed the check take "free" back, a refusal stays
    assert (out["before"], out["badRun"]) == (known, "unknown,part")


@node_only
def test_names_unsaved_work_and_outdated_results(tmp_path):
    out = _page(tmp_path, "new", "save")
    with open(os.path.join(ROOT, "locales", "en.json"), encoding="utf-8") as f:
        text = json.load(f)["strings"]
    # a click on the open job goes back to it, it is not read again over the changes
    assert out["back"] == ["x", 0, True]
    # the changes of the open job are dropped only after an answer
    assert out["leave"] == text["jobs.confirmLeave"].format(name="j1") and out["kept"] == "j1"
    assert out["stayed"] == [None, "j1"]
    assert out["fresh"] == ""
    # a name that cannot be saved leads to its field
    assert out["noName"] == [text["jobs.needName"], 0, "job-name", 0]
    assert out["badName"] == [text["jobs.badName"], 0, 0]
    assert out["anyName"] == ["\u0417\u0432\u0435\u0437\u0434\u0430_2", 2, "", 3]
    # the material is asked for before anything is calculated
    ask = text["jobs.needMaterial"]
    assert out["material"][0] == 2 and out["material"][1].startswith(ask)
    assert out["material"][2:8] == [1, ask, "job-material", 1, 0, 0]
    assert out["material"][8:] == ["", 2, 1]
    # another job is replaced only after an answer, the job itself without a question
    assert out["replace"] == [text["jobs.confirmReplace"].format(name="j1"), 0] and out["cancelled"] == [None, 0]
    assert out["replaced"] == [None, 1] and out["own"] == [None, 2]
    # closing the page asks only about changes, a change of the look takes the job along and does not ask
    assert out["closing"] == [True, False, True] and out["moving"] is False
    # surfacing: shown, gone after an edit, not shown when the numbers changed during the calculation
    assert out["surface"] == [True, False, False]
    # one main button: calculate, then download; a program that failed the check is not offered
    make = "surf-generate "
    assert out["main"] == [make, "surf-download /runs/surface/s/nc/01.nc", make, make]
    assert out["shown"] == [True, False]                     # the drawing changes to the path of the bit
    wrong = "surf-depth: " + text["form.numberFrom"].format(min="0.1")
    assert out["empty"] == [wrong, "surf-depth", 2, wrong, ""]      # two good requests, none for a wrong number


@node_only
def test_a_traced_sketch_is_checked_before_the_shape_is_made(tmp_path):
    out = _page(tmp_path, "new", "sketch")
    with open(os.path.join(ROOT, "locales", "en.json"), encoding="utf-8") as f:
        text = json.load(f)["strings"]
    assert out["before"] == [False, False]
    # the sizes that were read, the side that was not is taken from the drawing, a guess is marked
    assert out["read"] == ["150", "", "18", "12"] and out["holder"] == "100.0" and out["guessed"] == ["sketch-depth"]
    assert out["sent"] == {"image": "cut", "cropped": False, "rotate": 90, "pocket": True, "outer": False, "size": [150, None],
                           "thickness": 18, "pocket_depth": 12}
    assert out["turned"] == "turned 90" and out["path"] == "M1 2L3 4L5 6Z" and out["ready"]
    assert out["notes"][:2] == ["msg warn w", "msg warn " + text["sketch.skipped"].format(what="hole")]
    # both sides empty: nothing is sent; an edit locks the button until its own answer
    wrong = text["sketch.badNumber"].format(what=text["sketch.width"], min=20, max=800)
    assert out["noSize"] == [True, wrong, 1]
    assert out["waiting"] is True and out["edited"] == [[160, None], False]
    assert out["refused"] == [True, "msg bad thin"]
    assert out["turn"] == [180, [80, 160]]
    # a shape of this name exists
    assert out["ask"] == [text["errors.sketch.exists"].format(name="old"), False]
    assert out["made"] == [True, True, "CODE"]
    # another photo: the outline of the first one is gone
    assert out["after"] == [False, True]
    # no answer from the model: the outline is there, the sizes are typed
    assert out["unread"][0] and "busy" in out["unread"][1] and out["unread"][2:] == [4, False]
    assert out["byHand"] == [0, True, ""]


@node_only
def test_laser_tab(tmp_path):
    out = _page(tmp_path, "new", "laser")
    with open(os.path.join(ROOT, "locales", "en.json"), encoding="utf-8") as f:
        text = json.load(f)["strings"]
    # the page does not suggest power and speed, and nothing is sent without them or without a drawing
    assert out["empty"] == ["", "", "half"]
    assert out["noPower"] == [0, "laser-power"] and out["noText"] == [0, text["laser.ui.needText"]]
    source = {"kind": "text", "text": "Ok", "size": 20, "angle": 0}
    assert out["fill"] == {"op": "fill", "blank": [200, 200, 6], "mode": "half", "passes": 1, "keepouts": [], "material": "",
                           "source": source, "power": 30, "speed": 3000, "fill": {"angle": 0}}
    # an edit takes the program away, a program that failed the check is not offered and the reason is shown
    make = "laser-generate "
    assert out["main"] == ["laser-download /runs/laser/s/nc/01.nc", make, False, make]
    assert text["laser.lint.g0_beam"].format(ln=7, n=1) in out["reason"]
    # settings bring their numbers; the width of the cut is sent only when it is typed
    cut = out["cut"]
    assert (cut["preset"], cut["mode"], cut["power"], cut["speed"], cut["blank"][2]) == ("plywood-6-cut", "full", 100, 508, 6.35)
    assert not {"kerf", "bridges", "fill"} & set(cut)
    assert out["hidden"] == [False, False, True]
    assert out["grid"]["grid"] == {"powers": [10, 20, 30, 40, 50], "speeds": [1000, 2000, 3000, 4000], "cell": 10, "gap": 5,
                                   "squares": ["fill"]} and "power" not in out["grid"]


@node_only
def test_dimensions_and_section(tmp_path):
    out = _page(tmp_path, "new", "clamps")
    assert out["dims"] == ["X 400 mm", "Y 300 mm"]
    # one step up from the middle; a value outside is brought back to the edge of the blank
    assert out["cut"] == ["151", "151", "300"]
    assert out["levels"] == ["0", "\u221212", "\u221222"]


@node_only
@pytest.mark.parametrize("saved, query, look, theme", [
    ({}, "", "new", "dark"),
    ({"boardcam.ui": "classic", "boardcam.theme": "light"}, "", "classic", "light"),
    ({"boardcam.ui": "classic"}, "?ui=new", "new", "dark"),
    ({}, "?ui=classic", "classic", "dark"),
    (None, "", "new", "dark"),                              # the storage is switched off
])
def test_look_and_theme_at_start(saved, query, look, theme):
    script = re.search(r"<script>(.*?)</script>", _read("index.html"), re.S).group(1)
    code = """const saved = %s, document = { documentElement: { dataset: {} } }, location = { search: %s };
const localStorage = { getItem: k => { if (!saved) throw new Error('off'); return k in saved ? saved[k] : null; } };
%s
console.log(JSON.stringify(document.documentElement.dataset));""" % (json.dumps(saved), json.dumps(query), script)
    p = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == {"ui": look, "theme": theme}


def test_icons_exist():
    drawn = set(re.findall(r'<symbol id="([\w-]+)"', _read("icons.svg")))
    code = _read("new.js") + _read("drawing.js")
    used = set(re.findall(r"'(i-[a-z]+)'", code))
    assert used and used <= drawn
    kinds = set(re.findall(r"role\.(\w+)", " ".join(json.load(open(os.path.join(ROOT, "locales", "en.json"), encoding="utf-8")))))
    kinds.discard("plug")
    assert {"o-" + k for k in kinds} <= drawn
    for theme in ("dark", "light"):
        block = re.search(r'\[data-theme="%s"\] \{(.*?)\n\}' % theme, _read("new.css"), re.S).group(1)
        assert kinds <= set(re.findall(r"--op-(\w+)", block)), theme


def test_styles_do_not_reach_the_classic_look():
    css = re.sub(r"/\*.*?\*/", "", _read("new.css"), flags=re.S)
    css = re.sub(r"@media[^{]*\{", "", css)
    allowed = re.compile(r'^(:root)?\[data-ui="(new|classic)"\]|^\.(n-|ic\b|ui-mode\b)|^button\.n-')
    for head in re.findall(r"([^{}]+)\{", css):
        for selector in re.split(r",(?![^()]*\))", head):
            if selector.strip():
                assert allowed.match(selector.strip()), selector
