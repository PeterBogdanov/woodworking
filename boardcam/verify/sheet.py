# -*- coding: utf-8 -*-
"""Check of a sheet with several parts: reads the finished .nc files, not the placement.

Every move of a program belongs to the part named by the last part mark in the text. For
each part, in machine coordinates:
  * the swept area of its moves (axis of the bit widened by its radius) must keep a clearance
    to the finished outline of every other part;
  * its through cut must run one radius away from its own outline and go around it, so the
    program and the drawing of the layout mean the same place and the same turn."""

import math
import re

import numpy as np
import shapely

OWN_MIN, OWN_MAX = -0.05, 0.10      # from the through cut to its own outline beyond one radius, mm

_MARK = re.compile(r"^\( #(\d+) ")
_WORD = re.compile(r"([XYZ])(-?\d*\.?\d+)")
_MOVE = re.compile(r"G0*([0123])\b")
_TOOL = re.compile(r"T(\d+)$")


def part_mark(n, text):
    """Comment that starts the moves of part n in a program."""
    return "( #%d %s )" % (n, text)


def read_moves(path, radius, radii=None):
    """Moves below the top of the blank: {part number or None: [(x0, y0, z0, x1, y1, z1, radius)]}.

    radii = {tool number: radius} for a program with tool changes."""
    out, part = {}, None
    x = y = 0.0
    z = math.inf
    with open(path, encoding="utf-8") as f:
        for raw in f:
            mark = _MARK.match(raw)
            if mark:
                part = int(mark.group(1))
            line = raw.partition("(")[0].strip()
            tool = _TOOL.match(line) if radii else None
            if tool:
                radius = radii[int(tool.group(1))]
            if line.startswith("G53"):
                z = math.inf
                continue
            m = _MOVE.match(line)
            if not m:
                continue
            if m.group(1) in "23":
                raise ValueError("arc in %s: the check reads only straight moves" % path)
            to = {"X": x, "Y": y, "Z": z}
            to.update((axis, float(v)) for axis, v in _WORD.findall(line))
            if min(z, to["Z"]) < 0.0:
                out.setdefault(part, []).append((x, y, z, to["X"], to["Y"], to["Z"], radius))
            x, y, z = to["X"], to["Y"], to["Z"]
    return out


class PartCheck(object):
    """clearance - from the swept moves to the nearest other part (inf - no other parts), other - its number,
    own - from the through cut to the own outline (nan - no through cut), around - the cut goes around the part."""

    def __init__(self, n):
        self.n, self.clearance, self.other = n, math.inf, None
        self.own, self.around = math.nan, False

    def ok(self, need):
        return self.clearance >= need and self.around and OWN_MIN <= self.own <= OWN_MAX


def _nearest(rows, polygons):
    """Distance from the swept moves to each polygon; negative - the bit cuts into it."""
    worst = np.full(len(polygons), np.inf)
    for r in np.unique(rows[:, 6]):
        a = rows[rows[:, 6] == r]
        axis = shapely.linestrings(np.stack([a[:, :2], a[:, 3:5]], axis=1))
        idx, dist = shapely.STRtree(axis).query_nearest(polygons, return_distance=True, all_matches=False)
        worst[idx[0]] = np.minimum(worst[idx[0]], dist - r)
    return worst


def check(programs, outlines, thick):
    """programs = [(path, radius, radii)], outlines = {part number: polygon in machine coordinates}.

    -> ([PartCheck], [part numbers in the programs that are not on the sheet; None - cuts before any mark])"""
    moves = {}
    for path, radius, radii in programs:
        for n, rows in read_moves(path, radius, radii).items():
            moves.setdefault(n, []).extend(rows)
    out = []
    for n, own in outlines.items():
        res = PartCheck(n)
        out.append(res)
        if n not in moves:
            continue
        rows = np.array(moves[n])
        others = [k for k in outlines if k != n]
        if others:
            dist = _nearest(rows, np.array([outlines[k] for k in others]))
            k = int(np.argmin(dist))
            res.clearance, res.other = float(dist[k]), others[k]
        through = rows[np.minimum(rows[:, 2], rows[:, 5]) < -thick]
        if len(through):
            res.own = float(_nearest(through, np.array([own]))[0])
            res.around = bool(shapely.covers(shapely.convex_hull(shapely.multipoints(rows[:, 3:5])), own))
    return out, [n for n in moves if n not in outlines]
