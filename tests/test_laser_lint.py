# -*- coding: utf-8 -*-
"""Every rule of the laser linter catches its own mistake put into a good program."""

import os

import pytest

from boardcam.laser import library, lint

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = library.load(os.path.join(ROOT, "data"))
GOOD = """( TOOL     : laser)
G21 G17 G90
G54
M0 (CHECK)
M3 S0
S0
G0 X20 Y20
G1 X40 Y20 S500 F1000
G1 X40 Y40
G1 X39 Y40 S0
S0
G0 X60 Y60
G1 X70 Y60 S1000
S0
M5
M30
"""


def rules(text, doc=DOC, size=100.0):
    return {e["code"].rsplit(".", 1)[1]: e["params"] for e in lint.check(text, size, size, doc)}


def test_good_program_is_clean():
    assert rules(GOOD) == {}
    lint.selftest(DOC)


@pytest.mark.parametrize("old, new, rule", [
    ("S0\nG0 X60 Y60", "S500\nG0 X60 Y60", "g0_beam"),
    ("G1 X39 Y40 S0\nS0\nG0 X60", "G0 X60", "g0_beam"),                  # the beam was never switched off
    ("S1000", "S1001", "s_max"),
    ("S1000", "S18000", "s_max"),
    ("S500", "S500.5", "s_format"),
    ("S500", "S-500", "s_format"),
    ("S500", "S5e2", "s_format"),
    ("M0 (CHECK)\nM3 S0", "M3 S0\nM0 (CHECK)", "m0"),
    ("M0 (CHECK)\n", "", "m0"),
    ("M3 S0", "M3 S500", "m3"),
    ("M3 S0", "M3", "m3"),
    ("M3 S0", "M3 S0\nM3 S0", "m3"),
    ("M3 S0", "M4 S0", "unknown"),
    ("G0 X20 Y20", "G0 X20 Y20 Z5", "router"),
    ("G0 X20 Y20", "G0 Z5\nG0 X20 Y20", "router"),
    ("M3 S0", "T1\nM3 S0", "router"),
    ("M3 S0", "M6\nM3 S0", "router"),
    ("M3 S0", "M3 S0\nG4 P5", "unknown"),
    ("G1 X40 Y40", "G2 X40 Y40 I5 J5", "unknown"),
    ("G1 X40 Y40", "X40 Y40", "unknown"),
    ("S0\nM5\nM30", "M5\nM30", "end"),
    ("S0\nM5\nM30", "S0\nM30", "end"),
    ("M30\n", "M30\nG0 X1 Y1\n", "end"),
    ("G0 X20 Y20", "G0 X20 Y101", "outside"),
    ("G1 X39 Y40 S0", "G1 X-3 Y40 S0", "outside"),                      # the beam is off, the head still moves there
    ("G1 X40 Y40", "G1 X40 Y20", "still"),
    ("S0\nG0 X60 Y60", "S300\nS0\nG0 X60 Y60", "still"),
    ("G1 X70 Y60 S1000\nS0\nM5", "G1 X70 Y60 S1000\nM5", "still"),
    (" F1000", "", "feed"),
    ("G54\n", "", "preamble"),
    ("G21 G17 G90", "G20 G17 G90", "preamble"),
    ("G0 X20 Y20\n", "", "start"),
    ("G0 X20 Y20", "G0 X20", "start"),
    ("( TOOL     : laser)", "( TOOL     : laser", "comment"),
])
def test_mutation_is_caught(old, new, rule):
    assert GOOD.count(old) >= 1
    assert rule in rules(GOOD.replace(old, new, 1))


def test_every_message_has_a_text():
    from boardcam import i18n
    text = GOOD.replace("S1000", "S1000.5").replace("M0 (CHECK)\n", "T1\nG4 P1\nM3\n").replace("X40 Y40", "X400 Y40").replace("M5\n", "")
    for lang in ("en", "ru"):
        for e in lint.check(text, 100.0, 100.0, DOC):
            line = i18n.t(e["code"], lang, **e["params"])
            assert line != e["code"] and "{" not in line
