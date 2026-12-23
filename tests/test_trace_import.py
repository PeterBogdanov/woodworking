# -*- coding: utf-8 -*-
"""Импорт формы из рисунка: обводка контура и .scad по контракту boardcam."""

import os

from PIL import Image, ImageDraw

from boardcam import trace_import


def _sketch(path):
    """Синтетический рисунок: контур «листа» толстой линией на белом."""
    img = Image.new("RGB", (900, 700), "white")
    d = ImageDraw.Draw(img)
    pts = [(450, 120), (520, 200), (610, 215), (575, 290), (660, 340), (570, 380),
           (590, 470), (500, 440), (450, 520), (400, 440), (310, 470), (330, 380),
           (240, 340), (325, 290), (290, 215), (380, 200)]
    d.line(pts + [pts[0]], fill="black", width=10, joint="curve")
    img.save(path)


def test_parse_size():
    assert trace_import.parse_size("200x260") == [200.0, 260.0]
    assert trace_import.parse_size("150х150") == [150.0, 150.0]      # русская «х»
    assert trace_import.parse_size("180") == [180.0, 180.0]
    assert trace_import.parse_size("") is None
    assert trace_import.parse_size(None) is None


def test_build_shape_from_sketch(tmp_path):
    img = str(tmp_path / "leaf.png")
    _sketch(img)
    code, spec, res, notes = trace_import.build(
        img, "oak_leaf", size="200x260", thickness=18,
        out_dir=str(tmp_path / "trace"))

    assert len(res.outline_pts) > 10
    assert res.pocket_pts == []
    assert '["shape", "oak_leaf"]' in code
    assert '["schema", 1]' in code
    assert '["features", []]' in code
    assert "boardcam_design" in code
    assert notes == []
    assert spec.thickness_mm == 18.0


def test_size_that_is_not_given_is_reported_and_the_photo_stays_here(tmp_path, monkeypatch):
    img = str(tmp_path / "leaf.png")
    _sketch(img)

    def no_network(*a, **kw):
        raise AssertionError("the import must not send the photo anywhere")

    monkeypatch.setattr("socket.socket.connect", no_network)
    _, spec, _, notes = trace_import.build(img, "s", thickness=20, out_dir=str(tmp_path / "trace"))
    assert notes == [("import.defaultSize", {"w": spec.size_mm[0], "h": spec.size_mm[1]})]
