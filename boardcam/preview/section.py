# -*- coding: utf-8 -*-
"""Vertical cut through the blank along X at a given Y, computed from the design.

It shows what the part is meant to be, not what the programs leave: no width of the profile cut, no tabs, no
rounded edges, no engraving. Material of the blank outside the part is included: it stays on the table.

Coordinates of the answer are those of the clamps: X and Y from the front left corner of the blank, Z = 0 at the
top of the finished part, down is negative."""

import math

import numpy as np

from ..geometry.polyline import _dp

STEP = 0.25          # mm between the points of a curved floor
TOL = 0.002          # mm, points closer than this to a straight line are dropped
EPS = 1e-6


def spans(rings, y):
    """Intervals of X inside the rings (even-odd) on the line Y = y."""
    xs = []
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    xs.sort()
    return [(a, b) for a, b in zip(xs[::2], xs[1::2]) if b - a > EPS]


def _chord(center, r, y):
    """Interval of X inside a circle on the line Y = y, or None."""
    d = r * r - (y - center[1]) ** 2
    return (center[0] - math.sqrt(d), center[0] + math.sqrt(d)) if d > EPS else None


def _merged(parts):
    """Union of intervals."""
    out = []
    for a, b in sorted(parts):
        if out and a <= out[-1][1] + EPS:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _distance(rings, y):
    """Function: X values -> distances of the points (X, y) to the closed rings."""
    import shapely
    lines = shapely.multilinestrings([shapely.linestrings(list(r) + [r[0]]) for r in rings])
    return lambda xs: shapely.distance(shapely.points(xs, np.full(len(xs), y)), lines)


def _pocket_cuts(pocket, y):
    """The bowl bit leaves a quarter circle of the radius r between the wall and the floor."""
    r, depth = pocket.floor_fillet_r, pocket.depth
    for region in pocket.regions:
        found = spans(region.rings(), y)
        if not found:
            continue
        if r <= 0:
            fn = None
        else:
            dist = _distance(region.rings(), y)

            def fn(xs, dist=dist):
                gap = np.clip(r - dist(xs), 0.0, r)
                return depth - r + np.sqrt(r * r - gap * gap)
        for a, b in found:
            yield a, b, depth, fn, r


def _groove_cuts(groove, y):
    """A ball of the radius R runs along the centre line with its tip at the depth of the groove."""
    R, depth = groove.tool_corner_r, groove.depth
    if R <= 0 or depth <= 0:
        return
    half = math.sqrt(R * R - (R - depth) ** 2) if depth < R else R         # half width at the top
    if groove.kind == "circle":
        mid = groove.dia / 2.0
        outer, inner = _chord((0.0, 0.0), mid + half, y), _chord((0.0, 0.0), mid - half, y) if mid > half else None
        found = [] if not outer else [(outer[0], inner[0]), (inner[1], outer[1])] if inner else [outer]

        def dist(xs):
            return np.abs(np.hypot(xs, y) - mid)
    else:
        path = groove.centerline(0.05)
        found = []
        for (x1, y1), (x2, y2) in zip(path, path[1:] + path[:1]):
            ends = [c for c in (_chord((x1, y1), half, y), _chord((x2, y2), half, y)) if c]
            length = math.hypot(x2 - x1, y2 - y1)
            if length > EPS:
                nx, ny = (y1 - y2) / length * half, (x2 - x1) / length * half
                ends += spans([[(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]], y)
            if ends:
                found.append((min(e[0] for e in ends), max(e[1] for e in ends)))
        found = _merged(found)
        dist = _distance([path], y)

    def fn(xs):
        return np.clip(depth - R + np.sqrt(np.clip(R * R - dist(xs) ** 2, 0.0, None)), 0.0, None)
    for a, b in found:
        yield a, b, depth, fn, R


def _cuts(design, y):
    """(a, b, depth, function X -> depth or None for a flat floor, radius) for every feature on the line."""
    for p in design.pockets:
        for cut in _pocket_cuts(p, y):
            yield cut
    for h in design.holes:
        c = _chord(h.center, h.dia / 2.0, y)
        if c:
            yield c[0], c[1], (design.thick if h.through or h.depth is None else h.depth), None, 0.0
    for g in design.grooves:
        for cut in _groove_cuts(g, y):
            yield cut


def _samples(a, b, r):
    """Points between a and b: even ones, and denser ones at the walls, where the curve is steep."""
    arc = r * (1.0 - np.cos(np.linspace(0.0, math.pi / 2.0, 17)))
    xs = np.concatenate([np.arange(a, b, STEP), a + arc, b - arc])
    return xs[(xs > a) & (xs < b)]


def _material(a, b, cuts, thick):
    """Part between a and b with the cuts taken out: closed polygons [(x, z)] and the depths of the floors."""
    inside = [(max(a, c[0]), min(b, c[1])) + tuple(c[2:]) for c in cuts if min(b, c[1]) - max(a, c[0]) > EPS]
    marks = [np.array([a, b])] + [np.array(c[:2]) for c in inside]
    exact = np.unique(np.concatenate(marks))
    soft = [_samples(c[0], c[1], c[4]) for c in inside if c[3]]
    xs = np.unique(np.concatenate([exact] + soft))
    keep = np.ones(len(xs), bool)                                          # an exact edge wins over a sample next to it
    for e in exact:
        keep &= (np.abs(xs - e) > EPS) | (xs == e)
    xs = xs[keep]
    left, right = np.zeros(len(xs) - 1), np.zeros(len(xs) - 1)             # depth at both ends of every cell
    own = []
    for x0, x1, depth, fn, _ in inside:
        i, j = np.searchsorted(xs, x0 - EPS), np.searchsorted(xs, x1 - EPS)
        z = np.full(j - i + 1, float(depth)) if fn is None else fn(xs[i:j + 1])
        z = np.clip(z, 0.0, thick)
        left[i:j], right[i:j] = np.maximum(left[i:j], z[:-1]), np.maximum(right[i:j], z[1:])
        own.append((i, j, z))
    levels = []
    for i, j, z in own:                                                    # deepest place not taken by a deeper cut
        seen = np.concatenate([z[:-1][z[:-1] >= left[i:j] - EPS], z[1:][z[1:] >= right[i:j] - EPS]])
        if len(seen):
            levels.append(float(seen.max()))
    solids, top = [], []

    def close():
        if top:
            solids.append(_dp(top, TOL) + [(top[-1][0], -thick), (top[0][0], -thick)])
            del top[:]
    for k in range(len(xs) - 1):
        if min(left[k], right[k]) >= thick - EPS:                          # open to the bottom
            close()
            continue
        for p in ((float(xs[k]), -float(left[k])), (float(xs[k + 1]), -float(right[k]))):
            if not top or math.hypot(p[0] - top[-1][0], p[1] - top[-1][1]) > EPS:
                top.append(p)
    close()
    return solids, levels


def section(design, y=None):
    """Cut at y mm from the front edge of the blank (the middle by default, values outside are clamped).

    -> {"y", "size": [x, y] of the blank, "thick": of the part, "top": Z of the raw blank surface,
        "part": [[[x, z], ...]] closed polygons, "blank": [[x0, x1]] material outside the part from the bottom to
        "top", "levels": depths of the floors on this line}."""
    blank, thick = design.blank, design.thick
    y = blank.size_y / 2.0 if y is None else min(max(float(y), 0.0), blank.size_y)
    dx, line = blank.size_x / 2.0, y - blank.size_y / 2.0
    if design.outline.kind == "circle":
        chord = _chord((0.0, 0.0), design.outline.dia / 2.0, line)
        part = [chord] if chord else []
    else:
        part = spans(design.outline.region.rings(), line)
    cuts = list(_cuts(design, line)) if part else []
    solids, levels = [], []
    for a, b in part:
        polygons, depths = _material(a, b, cuts, thick)
        solids += polygons
        levels += depths
    rest, x = [], -dx
    for a, b in part:
        if a - x > EPS:
            rest.append((x, min(a, dx)))
        x = max(x, b)
    if dx - x > EPS:
        rest.append((x, dx))
    return {"y": round(y, 3), "size": [blank.size_x, blank.size_y], "thick": thick, "top": round(blank.thick - thick, 3),
            "part": [[[round(px + dx, 3), round(z, 3) + 0.0] for px, z in p] for p in solids],
            "blank": [[round(a + dx, 3), round(b + dx, 3)] for a, b in rest],
            "levels": sorted({round(d, 2) for d in levels if EPS < d < thick - EPS})}
