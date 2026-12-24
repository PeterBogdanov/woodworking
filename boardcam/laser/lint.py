# -*- coding: utf-8 -*-
"""Check of a finished laser program. Every line has to be one of the few allowed forms.

An error of any kind blocks the file. One message per rule (per clamp for clamps): the first line and the count.
"""

import re

import numpy as np
import shapely

_NUM = r"-?\d+(?:\.\d+)?"
_MOVE = re.compile(r"G([01])(?: X(%s))?(?: Y(%s))?(?: S(\S+))?(?: F(%s))?\Z" % (_NUM, _NUM, _NUM))
_COMMENT = re.compile(r"\([^()]*\)\Z")
_ROUTER = re.compile(r"[ZT]\s*-?\d|\bM0*6\b")
_PREAMBLE = ("G21 G17 G90", "G54")
EDGE = 0.02                 # tolerance at the edge of the blank, as in verify.lint
LOW_CLAMP_GAP = 1.0         # the beam keeps this far from a clamp the head passes over, mm


def zone_shape(zone):
    kind = zone.get("kind") or "rect"
    if kind == "circle":
        return shapely.Point(zone["cx"], zone["cy"]).buffer(zone["r"], quad_segs=64)
    if kind == "polygon":
        return shapely.make_valid(shapely.Polygon(zone["points"]))
    return shapely.box(zone["x0"], zone["y0"], zone["x1"], zone["y1"])


def zone_gap(zone, module):
    """How far the beam has to stay from a clamp: the head hangs `focus_gap` above the wood and does not lift.

    A clamp without a height counts as a tall one."""
    z = float(zone.get("z") or 0.0)
    low = 0.0 < z <= module["focus_gap"] - module["min_gap"]
    return LOW_CLAMP_GAP if low else float(module["head_clearance"])


def check(text, width, height, module, zones=()):
    """-> [{"code", "params"}], empty = the program may be saved. module - data/laser.json, zones - with id."""
    found = {}

    def bad(rule, ln, **params):
        item = found.setdefault((rule, params.get("id")), {"code": "laser.lint." + rule, "params": dict(params, ln=ln, n=0)})
        item["params"]["n"] += 1

    s_max = module["s_max"]
    commands, moves = [], []
    x = y = None
    power, on, paused, feed, burning = 0, False, False, False, False
    for ln, raw in enumerate(text.rstrip("\n").split("\n"), 1):
        code, paren, comment = raw.partition("(")
        code = code.strip()
        if paren and not _COMMENT.match(paren + comment.rstrip()):
            bad("comment", ln)
        if not code:
            continue
        commands.append(code)
        s_word = None
        move = _MOVE.match(code)
        if _ROUTER.search(code):
            bad("router", ln, line=code[:40])
        elif move:
            s_word = move.group(4)
        elif code.startswith("S"):
            s_word = code[1:]
        elif re.match(r"M3\b", code):
            if code != "M3 S0" or on:
                bad("m3", ln, line=code[:40])
            if not paused:
                bad("m0", ln)
            on = True
        elif code == "M0":
            if on:
                bad("m0", ln)
            paused = True
        elif code not in _PREAMBLE and code not in ("M5", "M30"):
            bad("unknown", ln, line=code[:40])
        if s_word is not None:
            if re.match(r"\d+\Z", s_word):
                power = int(s_word)
                if power > s_max:
                    bad("s_max", ln, s=power, max=s_max)
            else:
                bad("s_format", ln, line=code[:40])
                power = s_max                    # unreadable power is the worst one for the checks below
        if not move:
            if power > 0:
                bad("still", ln)
            continue

        if tuple(commands[:2]) != _PREAMBLE:
            bad("preamble", ln)
        rapid = move.group(1) == "0"
        nx = x if move.group(2) is None else float(move.group(2))
        ny = y if move.group(3) is None else float(move.group(3))
        if move.group(5) is not None:
            feed = float(move.group(5)) > 0
        if nx is None or ny is None or (x is None and not rapid):
            bad("start", ln)                     # the place the head starts from is not known
            nx, ny = nx or 0.0, ny or 0.0
        same = x is not None and abs(nx - x) < 1e-9 and abs(ny - y) < 1e-9
        if rapid and power > 0:
            bad("g0_beam", ln)
        if not rapid and power > 0 and same:
            bad("still", ln)
        if not rapid and not feed:
            bad("feed", ln)
        moves.append((nx if x is None else x, ny if y is None else y, nx, ny, ln))
        x, y = nx, ny

    if commands[-3:] != ["S0", "M5", "M30"] or commands.count("M5") != 1 or commands.count("M30") != 1:
        bad("end", len(text.rstrip("\n").split("\n")))
    if moves:
        _check_places(np.array(moves, dtype=float), width, height, module, zones, bad)
    return list(found.values())


def _check_places(a, width, height, module, zones, bad):
    lo, hi = np.array([-EDGE, -EDGE]), np.array([width + EDGE, height + EDGE])
    out = ((a[:, 2:4] < lo) | (a[:, 2:4] > hi)).any(axis=1)
    if out.any():
        first = a[int(np.argmax(out))]
        bad("outside", int(first[4]), x=float(first[2]), y=float(first[3]))
        for _ in range(int(out.sum()) - 1):
            bad("outside", 0)
    if not zones:
        return
    lines = shapely.linestrings(a[:, :4].reshape(-1, 2, 2))
    still = (a[:, :2] == a[:, 2:4]).all(axis=1)      # a line of zero length has no distance to anything
    lines[still] = shapely.points(a[still, 2:4])
    for zone in zones:
        gap = zone_gap(zone, module)
        near = shapely.distance(lines, zone_shape(zone)) < gap - 1e-6
        if near.any():
            first = a[int(np.argmax(near))]
            bad("keepout", int(first[4]), id=zone["id"], gap=gap, x=float(first[2]), y=float(first[3]))
            for _ in range(int(near.sum()) - 1):
                bad("keepout", 0, id=zone["id"])


def selftest(module):
    """The linter has to catch a plainly bad program before it is trusted with a new one."""
    text = "G21 G17 G90\nG54\nM3 S0\nG0 X1 Y1\nG1 X5 Y1 S%d F100\nG0 X9 Y999\nM30\n" % (module["s_max"] + 1)
    codes = {e["code"].rsplit(".", 1)[1] for e in check(text, 10.0, 10.0, module)}
    assert {"m0", "s_max", "g0_beam", "outside", "end"} <= codes, codes
