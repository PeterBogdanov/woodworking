# -*- coding: utf-8 -*-
"""Clamp presets: validation, saving next to the rest of the library."""

import json
import os
import shutil

import pytest

from boardcam.library import store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECT = {"id": "r", "title": "R", "kind": "rect", "size": [30.0, 20.0], "z": 25.0}
CIRCLE = {"id": "c", "title": "C", "kind": "circle", "r": 10.0, "z": 8.0}


@pytest.fixture
def data(tmp_path):
    out = tmp_path / "data"
    shutil.copytree(os.path.join(ROOT, "data"), str(out))
    return out


def test_shipped_presets_are_valid():
    lib = store.load(os.path.join(ROOT, "data"))
    assert lib.clamps and lib.validate() == []


@pytest.mark.parametrize("rec, change, code", [
    (RECT, {}, None), (CIRCLE, {}, None),
    (RECT, {"size": [30.0]}, "clamp_size"), (RECT, {"size": [30.0, 0]}, "clamp_size"),
    (RECT, {"size": [None, 5]}, "clamp_size"), (CIRCLE, {"r": -1}, "clamp_size"),
    (RECT, {"kind": "blob"}, "clamp_size"), (RECT, {"z": -1}, "clamp_z"),
    (RECT, {"z": None}, "missing_field"), (RECT, {"title": ""}, "missing_field"),
])
def test_validation(rec, change, code):
    codes = [e["code"] for e in store.validate_clamp(dict(rec, **change))]
    assert codes == ([] if code is None else ["errors.library." + code])


def test_add_replace_remove_keep_the_note(data):
    lib = store.load(str(data))
    n = len(lib.clamps)
    assert store.upsert(lib, "clamps", dict(CIRCLE)) == []
    assert store.upsert(lib, "clamps", dict(CIRCLE, z=12.0)) == []
    store.save(lib)
    lib = store.load(str(data))
    assert len(lib.clamps) == n + 1 and lib.clamps[-1]["z"] == 12.0
    assert store.remove(lib, "clamps", "c") == []
    store.save(lib)
    doc = json.loads((data / "clamps.json").read_text(encoding="utf-8"))
    assert len(doc["clamps"]) == n and doc["note"] and doc["schema"] == 1


def test_library_works_without_the_file(data):
    (data / "clamps.json").unlink()
    lib = store.load(str(data))
    assert lib.clamps == []
    store.save(lib)
    assert not (data / "clamps.json").exists()
