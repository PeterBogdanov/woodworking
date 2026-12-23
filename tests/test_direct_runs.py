# -*- coding: utf-8 -*-
"""Relief and surfacing are saved as runs: out/relief/<stamp>/ and out/surface/<stamp>/."""

import base64
import io
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile
from http.server import HTTPServer

import numpy as np
import pytest
from PIL import Image

from boardcam import paths, surface
from boardcam.cam import motion
from boardcam.design.model import Blank, Design, Outline
from boardcam.jobs import direct
from boardcam.jobs import run as runmod
from boardcam.library import store
from boardcam.post import redline
from boardcam.server import make_handler

from test_ui_new import _Tree, _read

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
STAMP = "20260102-030405"
ZONE = {"id": "c1", "kind": "rect", "x0": 0, "y0": 20, "x1": 25, "y1": 45, "z": 25}
VIOLATION = {"code": "relief.keepout", "params": {"id": "c1", "x": 1.0, "y": 2.0, "z": -1.0}}


def picture():
    """A dark picture with a bright square in its top left quarter."""
    a = np.zeros((40, 40), np.uint8)
    a[:20, :20] = 255
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


RELIEF = {"image": picture(), "width": 40, "height": 40, "max_depth": 2, "stock_thickness": 20, "blank_width": 100,
          "blank_height": 80, "offset_x": 30, "offset_y": 10,
          "rough": {"tool": "jenny_spiral_14"}, "finish": {"tool": "skinny_jenny_116"}}
SURFACE = {"width": 100, "height": 80, "depth": 1, "step": 0.5, "overlap": 0.4, "tool": "surfacing_35"}


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_VAR, str(tmp_path))
    return tmp_path / "out"


@pytest.fixture
def server(out, tmp_path):
    httpd = HTTPServer(("127.0.0.1", 0), make_handler(ROOT, str(tmp_path / "jobs")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None):
        """-> (content type, bytes)."""
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (httpd.server_port, path),
                                     json.dumps(body).encode() if body is not None else None, {"Accept-Language": "en"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.headers["Content-Type"], r.read()
    yield call
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def api(server):
    return lambda path, body=None: json.loads(server(path, body)[1])


@pytest.fixture
def one_second(monkeypatch):
    """The clock of the stamps stands still."""
    real = time.strftime
    monkeypatch.setattr(runmod.time, "strftime", lambda f, *a: STAMP if f == "%Y%m%d-%H%M%S" and not a else real(f, *a))


def tree(d):
    return {str(p.relative_to(d)): p.read_bytes() for p in d.rglob("*") if p.is_file()}


@pytest.mark.parametrize("kind, body, programs, pic, magic, extra", [
    ("relief", RELIEF, ["01_rough_jenny_spiral_14.nc", "02_finish_skinny_jenny_116.nc"], "preview.png", b"\x89PNG", ["model.stl"]),
    ("surface", dict(SURFACE, keepouts=[ZONE]), ["01_surface_surfacing_35.nc"], "preview.svg", b"<svg", []),
])
def test_saved_as_a_run(server, api, out, kind, body, programs, pic, magic, extra):
    res = api("/api/" + kind, body)
    assert res["ok"] and res["safe"] and res["verdict"] == "ok"
    stamp = res["run"]["stamp"]
    run = out / kind / stamp
    assert os.listdir(str(out)) == [kind] and os.listdir(str(run.parent)) == [stamp]
    inside = {"design.json", "report.txt", pic} | set(extra) | {"nc/" + fn for fn in programs}
    assert set(tree(run)) == inside | {"run.zip"}
    assert set(zipfile.ZipFile(str(run / "run.zip")).namelist()) == inside

    item, = api("/api/runs")
    assert (item["job"], item["stamp"], item["kind"], item["shape"]) == (kind, stamp, kind, kind)
    assert (item["ok"], item["verdict"], item["has_stl"]) == (True, "ok", bool(extra)) and item["seconds"] >= 0
    assert [f["name"] for f in item["files"]] == programs == [f["name"] for f in res["files"]]
    for f in res["files"]:
        ctype, text = server(f["url"])
        assert len(text) == f["size"] and f["minutes"] >= 0 and ("run: " + stamp).encode() in text
    assert item["preview"] == item["url"] + pic
    ctype, data = server(item["preview"])
    assert ctype == ("image/png" if pic.endswith("png") else "image/svg+xml") and data.startswith(magic)
    report = (run / "report.txt").read_text(encoding="utf-8")
    assert report == res["report"] and report.count("  ** ") == len(res["warnings"]) > 0 and "  !! " not in report

    # what the 3D view and the playback read
    d = api("/api/runs/%s/%s" % (kind, stamp))
    assert d["design"]["blank"]["origin"] == "corner"
    assert (d["design"]["blank"]["size_x"], d["design"]["blank"]["size_y"]) == (100.0, 80.0)
    assert [op["filename"] for op in d["plan"]["ops"]] == programs
    assert all(d["plan"]["tools"][op["role"]]["dia"] > 0 for op in d["plan"]["ops"])


def test_links_of_the_tabs(server, api):
    res = api("/api/relief", RELIEF)
    assert server(res["download"]["stl"])[1][80:84] != b"\0\0\0\0"
    assert b"ROUGH" in server(res["download"]["rough_nc"])[1] and b"FINISH" in server(res["download"]["finish_nc"])[1]
    assert res["summary"]["est_time_min"] == pytest.approx(sum(f["minutes"] for f in res["files"]), abs=1.1)
    res = api("/api/surface", SURFACE)
    assert res["download_url"].endswith("/nc/" + res["filename"]) and len(server(res["download_url"])[1]) == res["size_bytes"]


def test_surfacing_program_is_what_the_postprocessor_wrote(server, api):
    """Saving adds nothing to the program: the text is the toolpath of surface.py after redline.py."""
    res = api("/api/surface", dict(SURFACE, keepouts=[ZONE]))
    lib = store.load(os.path.join(ROOT, "data"))
    tool = lib.tool("surfacing_35")
    g, z_safe = surface.generate(100.0, 80.0, 1.0, 0.5, 0.4, tool, lib.machine, lang="en", keepouts=[ZONE])
    body = [redline.dialect_line(line) for line in g.L]
    text = server(res["download_url"])[1].decode("utf-8").splitlines()
    assert text[-len(body):] == body and "G0 Z%g" % z_safe in text[:-len(body)]


def test_model_lies_where_the_relief_is_cut(server, api, out):
    """The bright quarter at the top left of the picture stays high at the far left, in the model and in the program."""
    res = api("/api/relief", RELIEF)
    raw = server(res["download"]["stl"])[1]
    v = np.frombuffer(raw[84:], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))["v"].reshape(-1, 3)
    assert v.min(0) == pytest.approx([30 - 50, 10 - 40, -20], abs=1e-3)      # part coordinates: centre of the blank, Z0 = its top
    assert v.max(0) == pytest.approx([70 - 50, 50 - 40, 0], abs=1e-3)
    high = v[v[:, 2] > -0.01]
    assert high[:, 0].max() < 0.6 and high[:, 1].min() > -10.6
    deep = [m for m in (line.split() for line in server(res["download"]["rough_nc"])[1].decode().splitlines())
            if m and m[0] == "G1" and len(m) == 5 and float(m[3][1:]) < -1.0]
    assert deep and not [m for m in deep if float(m[1][1:]) < 50 and float(m[2][1:]) > 30]


@pytest.mark.parametrize("kind, body", [("relief", RELIEF), ("surface", SURFACE)])
def test_problems_make_a_bad_run(api, out, monkeypatch, kind, body):
    monkeypatch.setattr("boardcam.relief.keepout.check", lambda *a, **kw: [dict(VIOLATION)] * 30)
    res = api("/api/" + kind, body)
    assert (res["ok"], res["safe"], res["verdict"]) == (True, False, "bad")
    item, = api("/api/runs")
    assert (item["ok"], item["verdict"]) == (False, "bad")
    n = len(res["errors"])
    report = (out / kind / item["stamp"] / "report.txt").read_text(encoding="utf-8")
    assert report.count("  !! ") == direct.MAX_LISTED + 1 and "and %d more" % (n - direct.MAX_LISTED) in report


def test_two_runs_in_one_second(api, out, one_second):
    first = api("/api/surface", SURFACE)["run"]
    before = tree(out / "surface" / first["stamp"])
    second = api("/api/surface", dict(SURFACE, depth=2))["run"]
    assert (first["stamp"], second["stamp"]) == (STAMP, STAMP + "-2")
    assert tree(out / "surface" / first["stamp"]) == before
    assert [r["stamp"] for r in api("/api/runs")] == [STAMP + "-2", STAMP]        # the new one first


@pytest.mark.parametrize("kind, body", [("relief", RELIEF), ("surface", SURFACE)])
def test_job_of_the_same_name(api, out, one_second, monkeypatch, kind, body):
    """Its runs share the folder, never a run directory, and are told apart by `kind`."""
    monkeypatch.setattr(runmod, "design_for_job", lambda job, *a, **kw: (
        Design("round", None, Blank(100.0, 100.0, 12.0), 12.0, Outline("circle", dia=50.0)), None))
    job = {"schema": 1, "name": kind, "shape": "round", "material": "maple"}
    runs = [api("/api/generate", job)["run"], api("/api/" + kind, body)["run"], api("/api/generate", job)["run"]]
    assert [r["stamp"] for r in runs] == [STAMP, STAMP + "-2", STAMP + "-3"]
    assert [(r["kind"], r["shape"]) for r in api("/api/runs")] == [(None, "round"), (kind, kind), (None, "round")]
    assert (out / kind / STAMP / "job_sheet.md").is_file() and not (out / kind / (STAMP + "-2") / "job_sheet.md").exists()

    api("/api/runs/delete", {"runs": [{"job": kind, "stamp": STAMP + "-2"}]})
    assert sorted(os.listdir(str(out / kind))) == [STAMP, STAMP + "-3"]


def test_old_files_are_left_alone(api, out):
    old = {"relief.20260101-000000.rough.nc": b"r", "relief.20260101-000000.finish.nc": b"f", "relief.20260101-000000.stl": b"s",
           "surface.nc": b"n", "surface.preview.svg": b"p"}
    out.mkdir()
    for fn, data in old.items():
        (out / fn).write_bytes(data)
    runs = [api("/api/relief", RELIEF)["run"], api("/api/surface", SURFACE)["run"]]
    assert len(api("/api/runs")) == 2
    api("/api/runs/delete", {"runs": runs})
    assert tree(out) == old


def test_any_bit_id_gives_a_file_name(tmp_path):
    lib = store.load(os.path.join(ROOT, "data"))
    tool = dict(lib.tool("surfacing_35"), id="../1/4 wide")
    g, _ = surface.generate(50.0, 40.0, 1.0, 1.0, 0.4, tool, lib.machine, lang="en")
    res = direct.save("surface", str(tmp_path), STAMP, surface._Blank(50.0, 40.0, 1.0), [], [direct.Program("surface", tool, "t", g, "M30\n")],
                      "<svg/>", lib.machine, [], [], time.time(), lang="en")
    assert os.listdir(os.path.join(res.dir, "nc")) == ["01_surface_.._1_4_wide.nc"] == [f["name"] for f in res.files]


def test_program_time_counts_the_moves_and_the_spin_up():
    lib = store.load(os.path.join(ROOT, "data"))
    g, _ = surface.generate(50.0, 40.0, 1.0, 1.0, 0.4, lib.tool("surfacing_35"), lib.machine, lang="en")
    axes = motion.Machine(lib.machine)
    minutes, air = runmod.program_time(g, axes)
    assert minutes * 60.0 == pytest.approx(motion.total(g.moves, g.feeds, axes) + redline.SPINUP_SEC)
    assert 0.0 < air < minutes


# ------------------------------------------------------------------ the Runs tab ---

SCENARIO = r"""
const RUNS = %s, usual = answer;
answer = (m, url, body) => url === '/api/runs' ? RUNS : usual(m, url, body);
const $ = s => doc.querySelector(s), $$ = s => doc.querySelectorAll(s), wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  doc.dispatchEvent(new Ev('DOMContentLoaded')); await wait(100);
  $$('.tab').find(b => b.dataset.tab === 'runs').click(); await wait(60);
  const out = { thumbs: $$('#runs-body tr').map(r => r.querySelectorAll('img').map(i => i.getAttribute('src'))), rows: $$('#runs-body tr').map(r => r.children[4].textContent), runs: [], errors };
  for (const row of $$('#runs-body tr')) {
    row.click(); await wait(60);
    out.runs.push({ banner: $('#run-body .banner').className, text: $('#run-body .banner').textContent, error: $('#run-error').textContent,
      links: $$('#run-body a').map(a => [a.textContent, a.getAttribute('href')]), img: $$('#run-body img').map(i => i.getAttribute('src')) });
  }
  console.log(JSON.stringify(out));
})().catch(e => { console.error(e.stack); process.exit(1); });
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("look", ["new", "classic"])
def test_runs_tab_opens_them(tmp_path, look):
    def item(job, ok, **kw):
        return dict({"job": job, "stamp": "s", "ok": ok, "verdict": "ok" if ok else "bad", "seconds": 1, "shape": job, "preset": None, "kind": None,
                     "files": [{"name": "01.nc", "size": 9, "minutes": 1}], "url": "/runs/%s/s/" % job, "preview": "/runs/%s/s/preview.%s" % (job, "png" if kw.get("kind") == "relief" else "svg"), "has_stl": False, "has_heightmap": False}, **kw)
    runs = [item("relief", True, kind="relief"), item("relief", False, kind="relief"), item("surface", True, kind="surface"),
            item("relief", True, shape="tray", preset="small"), item("tray", False, preview=None)]
    page, script = tmp_path / "tree.json", tmp_path / "scenario.js"
    page.write_text(json.dumps(_Tree(_read("index.html")).root), encoding="utf-8")
    with open(os.path.join(ROOT, "tests", "ui_dom.js"), encoding="utf-8") as f:
        script.write_text(f.read().split("/* ---------- the scenario")[0] + SCENARIO % json.dumps(runs), encoding="utf-8")
    p = subprocess.run([NODE, str(script), ROOT, str(page), look], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    seen = json.loads(p.stdout.splitlines()[-1])
    assert seen["errors"] == [] and [r["error"] for r in seen["runs"]] == [""] * 5
    assert seen["rows"][3:] == ["tray / small", "tray"] and seen["rows"][0] == seen["rows"][1] != seen["rows"][2]
    assert not {"relief", "surface", "nav.relief"} & set(seen["rows"])

    for run, got in zip(runs, seen["runs"]):
        assert got["banner"] == "banner " + ("ok" if run["ok"] else "bad")
        links = dict(got["links"])
        # a bad verdict leaves the report and takes away everything that goes to the machine
        assert links["01.nc"] == (run["url"] + "nc/01.nc" if run["ok"] else None)
        assert links["run.zip"] == (run["url"] + "run.zip" if run["ok"] else None)
        assert links["report.txt"] and ("job_sheet.md" in links) == (run["kind"] is None)
        assert got["img"] == ([run["preview"]] if run["preview"] else [])
    assert seen["thumbs"] == [r["img"] for r in seen["runs"]]
