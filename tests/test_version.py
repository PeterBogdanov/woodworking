# -*- coding: utf-8 -*-
"""Shown version: clean on a release tag, commit hash between releases."""

import pytest

import boardcam


@pytest.mark.parametrize("describe, build", [
    ("v9.8.7-0-gabc1234", ""),
    ("v9.8.7-0-gabc1234-dirty", "+abc1234.dirty"),
    ("v9.8.7-12-gabc1234", "+abc1234"),
    ("v9.8.6-0-gabc1234", "+abc1234"),
    ("abc1234", "+abc1234"),
    ("abc1234-dirty", "+abc1234.dirty"),
    ("", ""),
])
def test_full_version(monkeypatch, describe, build):
    monkeypatch.setattr(boardcam, "VERSION", "9.8.7")
    monkeypatch.setattr(boardcam, "_describe", lambda: describe)
    assert boardcam.full_version() == "9.8.7" + build
