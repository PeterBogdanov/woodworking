# -*- coding: utf-8 -*-
"""Redline RTS-2 dialect: comments, M codes and header of generated programs."""

import re
import types

import pytest

from boardcam.post.redline import dialect_line, render


@pytest.mark.parametrize("source, expected", [
    ("( open header", "( open header)"),
    ("( closed )", "( closed)"),
    ("( open with (nested)", "( open with [nested])"),
    ("(   2 pts skipped (too narrow) )", "(   2 pts skipped [too narrow])"),
    ("( 400 \u00d7 300 \u2014 top", "( 400 x 300 - top)"),
    ("(====)", "(====)"),
    ("S16000 M03", "S16000 M3"),
    ("M05", "M5"),
    ("M30", "M30"),
    ("G0 X0.05 Y-3", "G0 X0.05 Y-3"),
    ("G4 P3.0 (PAUSE)", "G4 P3.0 (PAUSE)"),
    ("", ""),
])
def test_dialect_line(source, expected):
    assert dialect_line(source) == expected


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_program_matches_controller_dialect(lang):
    blank = types.SimpleNamespace(size_x=400.0, size_y=300.0, thick=20.0, origin="corner")
    tool = {"name": 'Bit (1/4")', "dia": 6.35, "rpm": 16000, "dial": 2.8,
            "feed": 1000, "plunge": 200, "ramp": 500}
    ctx = {"zero": "corner (NEW top)", "blank": blank, "z_safe": 9.0,
           "machine": {"name": "Onefinity", "controller": "Redline RTS-2", "field": [812, 812]}}
    body = types.SimpleNamespace(L=["( body (nested) )", "G1 X1 F1000", "M05", "M30"])
    lines = render("Title (x)", tool, ctx, body, lang=lang).splitlines()

    for line in lines:
        assert line.count("(") == line.count(")") <= 1, line
        if "(" in line:
            assert line.endswith(")"), line
    code = "\n".join(line.partition("(")[0] for line in lines)
    assert "G94" not in code
    assert not re.search(r"\b[GM]0\d", code)
    assert code.index("M0 \n") < code.index("S16000 M3") < code.index("G4 P5.0") < code.index("G1 X1")
    # the stop before the first start: an S of a router program fires a laser at full power if the HMI is still set to PWM
    stop = [line for line in lines if line.startswith("M0")]
    assert len(stop) == 1 and "PWM" in stop[0] and "Bit" in stop[0] and "2.8" in stop[0]
    assert lines[-2:] == ["M5", "M30"]
