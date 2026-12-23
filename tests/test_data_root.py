# -*- coding: utf-8 -*-
"""BOARDCAM_DATA_DIR: an installed copy writes nothing next to the application files."""

import json
import os
import shutil
import threading
import urllib.request
from http.server import HTTPServer

import pytest

import boardcam
from boardcam import paths
from boardcam.jobs import dirs
from boardcam.library import store
from boardcam.server import make_handler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAMP = {"id": "new-clamp", "title": "New", "kind": "circle", "r": 10.0, "z": 20.0}


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """-> (application directory, data directory) of a fresh installation."""
    app = tmp_path / "app"
    for d in ("ui", "shapes", "data", "jobs"):
        shutil.copytree(os.path.join(ROOT, d), str(app / d))
    monkeypatch.setenv(paths.ENV_VAR, str(tmp_path / "user"))
    monkeypatch.delenv(dirs.ENV_VAR, raising=False)
    return app, tmp_path / "user"


@pytest.fixture
def call(installed):
    httpd = HTTPServer(("127.0.0.1", 0), make_handler(str(installed[0])))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def request(path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (httpd.server_port, path), data) as r:
            return json.loads(r.read().decode("utf-8"))
    yield request
    httpd.shutdown()
    httpd.server_close()


def snapshot(d):
    return {str(p.relative_to(d)): p.read_bytes() for p in d.rglob("*") if p.is_file()}


def test_checkout_keeps_everything_in_place(monkeypatch):
    monkeypatch.delenv(paths.ENV_VAR, raising=False)
    assert paths.out_dir(ROOT) == os.path.join(ROOT, "out")
    assert paths.shapes_dir(ROOT) == os.path.join(ROOT, "shapes")
    assert paths.library_dirs(ROOT) == (os.path.join(ROOT, "data"), None)
    assert paths.shape_file(ROOT, "tray") == paths.editable_shape(ROOT, "tray") == os.path.join(ROOT, "shapes", "tray.scad")


@pytest.mark.parametrize("env, expected", [
    ({"BOARDCAM_DATA_DIR": "/data"}, "/data/jobs"),
    ({"BOARDCAM_DATA_DIR": "/data", "BOARDCAM_JOBS_DIR": "/jobs"}, "/jobs"),
    ({}, os.path.expanduser("~/boardcam-data/jobs")),
])
def test_jobs_follow_the_data_root(env, expected):
    assert dirs.user_jobs_dir(env) == os.path.abspath(expected)


def test_server_leaves_the_application_directory_alone(installed, call, monkeypatch):
    app, user = installed
    monkeypatch.setattr("boardcam.sketch.open_in_openscad", lambda path: path)
    before = snapshot(app)

    assert call("/api/library/clamps", CLAMP)["ok"]
    assert call("/api/surface", {"width": 100, "height": 80})["ok"]
    opened = call("/api/sketch/open", {"name": "tray"})["opened"]
    call("/api/jobs", {"schema": 1, "name": "mine", "shape": "tray"})

    assert snapshot(app) == before
    assert opened == str(user / "shapes" / "tray.scad")
    assert (user / "shapes" / "tray.json").read_bytes() == (app / "shapes" / "tray.json").read_bytes()
    assert [p.suffix for p in (user / "out" / "surface").glob("*/nc/*")] == [".nc"]
    assert (user / "jobs" / "mine.json").is_file()


def test_user_shape_replaces_the_shipped_one(installed, call):
    app, user = installed
    shipped = {s["name"] for s in call("/api/shapes")}
    (user / "shapes").mkdir(parents=True)
    (user / "shapes" / "tray.scad").write_text("// edited\n", encoding="utf-8")
    (user / "shapes" / "own.scad").write_text("// new\n", encoding="utf-8")
    assert {s["name"] for s in call("/api/shapes")} == shipped | {"own"}
    assert set(call("/api/shapes/mtime")["shapes"]) == shipped | {"own"}
    assert call("/api/shapes/mtime?name=tray&code=1")["code"] == "// edited\n"
    assert paths.shape_file(str(app), "leaf") == str(app / "shapes" / "leaf.scad")


def test_library_copies_only_the_edited_file(installed):
    app, user = installed
    load = lambda: store.load(*paths.library_dirs(str(app)))        # noqa: E731
    lib = load()
    assert store.upsert(lib, "clamps", dict(CLAMP)) == []
    store.save(lib)
    assert [p.name for p in (user / "data").iterdir()] == ["clamps.json"]

    # an update of the application brings a new material; the edited clamps stay
    materials = json.loads((app / "data" / "materials.json").read_text(encoding="utf-8"))
    materials.append(dict(materials[0], id="from-update", reference=False))
    (app / "data" / "materials.json").write_text(json.dumps(materials), encoding="utf-8")
    lib = load()
    assert lib.material("from-update") and CLAMP in lib.clamps


def test_all_clamps_can_be_removed(installed):
    app, _user = installed
    lib = store.load(*paths.library_dirs(str(app)))
    lib.clamps[:] = []
    store.save(lib)
    assert store.load(*paths.library_dirs(str(app))).clamps == []


@pytest.mark.parametrize("content, version", [("\n", "9.8.7"), ("abc1234\n", "9.8.7+abc1234")])
def test_package_shows_the_version_it_was_built_from(tmp_path, monkeypatch, content, version):
    (tmp_path / "BUILD_ID").write_text(content, encoding="utf-8")
    monkeypatch.setattr(boardcam, "BUILD_FILE", str(tmp_path / "BUILD_ID"))
    monkeypatch.setattr(boardcam, "VERSION", "9.8.7")
    monkeypatch.setattr(boardcam, "_describe", lambda: "fedcba9-dirty")
    assert boardcam.full_version() == version
