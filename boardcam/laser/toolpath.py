# -*- coding: utf-8 -*-
"""Geometry -> beam moves in blank coordinates (front-left corner = 0, 0), millimetres.

The controller applies S at the start of a G1 move, does not wait for the laser and does not scale the power
with the speed. So the beam is switched only by moves: a fill row speeds up and slows down with the beam off,
a contour ends with a short move with the beam off.
"""

import math

import numpy as np
import shapely
import shapely.affinity

from .library import LaserError

MAX_ROWS = 20000
MAX_MOVES = 300000
LEAD_OUT = 1.0          # move with the beam off after a contour, along the contour, mm
JUMP = 20.0             # a longer gap in a fill row is crossed by G0
MIN_BURN = 0.02         # a shorter piece of a fill row is left out, mm


class Beam(object):
    """Moves of one program: (x0, y0, x1, y1, S, feed); feed None = G0. chains - the same by contour, for the picture."""

    def __init__(self):
        self.pos = (0.0, 0.0)
        self.moves = []
        self.chains = []

    def travel(self, x, y):
        x, y = round(float(x), 3), round(float(y), 3)
        if self.moves and (x, y) == self.pos:
            return
        self._add(x, y, 0, None)

    def line(self, x, y, s, feed):
        x, y = round(float(x), 3), round(float(y), 3)
        if (x, y) != self.pos:
            self._add(x, y, int(s), float(feed))

    def chain(self, kind):
        self.chains.append((kind, len(self.moves)))

    def _add(self, x, y, s, feed):
        if len(self.moves) >= MAX_MOVES:
            raise LaserError("errors.laser.too_big", {"n": MAX_MOVES})
        self.moves.append(self.pos + (x, y, s, feed))
        self.pos = (x, y)

    def array(self):
        """-> Nx6 for motion.durations: x0, y0, z0, x1, y1, z1."""
        a = np.array([m[:4] for m in self.moves], dtype=float).reshape(-1, 4)
        z = np.zeros(len(a))
        return np.column_stack([a[:, 0], a[:, 1], z, a[:, 2], a[:, 3], z])


# -------------------------------------------------------------------- contours ---

def rings_of(geom):
    """Rings of polygons or lines -> [Nx2 without the repeated last point]."""
    out = []
    for p in shapely.get_parts(shapely.get_parts(geom)):
        for r in ([p.exterior] + list(p.interiors)) if p.geom_type == "Polygon" else [p]:
            pts = shapely.get_coordinates(r)
            if len(pts) > 3:
                out.append(pts[:-1])
    return out


def offset_kerf(geom, kerf):
    """Parts of the area with the beam line moved to the waste side -> (polygons, lost holes, parts too close)."""
    parts = [p for p in shapely.get_parts(geom) if p.area > 0]
    if kerf <= 0:
        return parts, 0, False
    moved = [shapely.simplify(p.buffer(kerf / 2.0, quad_segs=8), 0.005) for p in parts]
    lost = sum(len(p.interiors) - len(q.interiors) for p, q in zip(parts, moved))
    close = shapely.union_all(moved).area < sum(q.area for q in moved) - 1e-6
    return moved, lost, close


def in_order(rings, start):
    """Inner contours before outer ones, the nearest next. Yields rings turned to begin at the nearest point."""
    if not rings:
        return
    poly = shapely.polygons([shapely.linearrings(r) for r in rings])
    inner, outer = shapely.STRtree(poly).query(poly, predicate="within")
    depth = np.bincount(inner[inner != outer], minlength=len(rings))
    pos = np.asarray(start, dtype=float)
    for d in sorted(set(depth), reverse=True):
        left = [rings[i] for i in np.flatnonzero(depth == d)]
        while left:
            pts = np.concatenate(left)
            k = int(np.argmin(((pts - pos) ** 2).sum(axis=1)))
            i = 0
            while k >= len(left[i]):
                k -= len(left[i])
                i += 1
            ring = np.roll(left.pop(i), -k, axis=0)
            yield ring
            pos = ring[0]


def _split(ring, count, length):
    """Closed ring with bridges -> ([points], [beam on for the move to the next point])."""
    pts = np.vstack([ring, ring[:1]])
    at = np.r_[0.0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
    total = at[-1]
    if not count:
        return pts, np.ones(len(pts) - 1, dtype=bool)
    mid = (np.arange(count) + 0.5) * total / count
    ends = np.sort(np.r_[mid - length / 2.0, mid + length / 2.0])
    d = np.union1d(at, ends)
    pts = np.column_stack([np.interp(d, at, pts[:, 0]), np.interp(d, at, pts[:, 1])])
    half = (d[:-1] + d[1:]) / 2.0
    on = np.abs(half[:, None] - mid[None, :]).min(axis=1) > length / 2.0
    return pts, on


def contours(beam, rings, s, feed, passes=1, bridges=None, kind="cut"):
    """Closed contours, every one `passes` times in a row. bridges = (count, length). -> contours left without bridges."""
    without = 0
    for ring in in_order(rings, beam.pos):
        count, length = bridges or (0, 0.0)
        if count:
            total = float(np.hypot(*(np.roll(ring, -1, axis=0) - ring).T).sum())
            if count * length > total / 2.0:
                count, without = 0, without + 1
        pts, on = _split(ring, count, length)
        beam.chain(kind)
        beam.travel(*pts[0])
        for _ in range(passes):
            for p, burn in zip(pts[1:], on):
                beam.line(p[0], p[1], s if burn else 0, feed)
        _lead_out(beam, pts, feed)
    return without


def _lead_out(beam, pts, feed):
    """The controller may obey a separate S0 early, so the contour ends by a move that has S0 itself."""
    left = LEAD_OUT
    for a, b in zip(pts, pts[1:]):
        step = math.hypot(b[0] - a[0], b[1] - a[1])
        if step >= left:
            beam.line(a[0] + (b[0] - a[0]) * left / step, a[1] + (b[1] - a[1]) * left / step, 0, feed)
            return
        beam.line(b[0], b[1], 0, feed)
        left -= step


def strokes(beam, lines, s, feed, kind="label"):
    """Open lines; the beam goes off on the way back along the last segment."""
    for pts in lines:
        beam.chain(kind)
        beam.travel(*pts[0])
        for x, y in pts[1:]:
            beam.line(x, y, s, feed)
        (ax, ay), (bx, by) = pts[-2], pts[-1]
        k = min(1.0, LEAD_OUT / max(math.hypot(ax - bx, ay - by), 1e-9))
        beam.line(bx + (ax - bx) * k, by + (ay - by) * k, 0, feed)


# ------------------------------------------------------------------------ fill ---

def overscan(feed, accel):
    """Distance to reach the speed from a stop, mm: v^2 / 2a. feed in mm/min, accel in mm/s2."""
    return (feed / 60.0) ** 2 / (2.0 * accel)


def fill(beam, geom, s, feed, step, angle, over):
    """Hatch, there and back. The beam is off for `over` mm before and after every row."""
    swap = angle == 90
    if swap:
        geom = shapely.transform(geom, lambda c: c[:, ::-1])
    x0, y0, x1, y1 = geom.bounds
    n = int(math.ceil((y1 - y0) / step - 1e-9))
    if n > MAX_ROWS:
        raise LaserError("errors.laser.too_big", {"n": MAX_ROWS})
    ys = y0 + (np.arange(n) + 0.5) * (y1 - y0) / max(n, 1)
    rows = shapely.linestrings([[(x0 - 1.0, y), (x1 + 1.0, y)] for y in ys])
    shapely.prepare(geom)
    back = False
    for y, cut in zip(ys, shapely.intersection(rows, geom)):
        spans = sorted((g.bounds[0], g.bounds[2]) for g in shapely.get_parts(cut) if g.length >= MIN_BURN)
        if not spans:
            continue
        groups = [[spans[0]]]
        for a in spans[1:]:
            if a[0] - groups[-1][-1][1] > 2 * over + JUMP:
                groups.append([a])
            else:
                groups[-1].append(a)
        if back:
            groups = [[(b, a) for a, b in reversed(g)] for g in reversed(groups)]
        sign = -1.0 if back else 1.0
        for g in groups:
            beam.chain("fill")
            stops = [(g[0][0] - sign * over, None)]
            for a, b in g:
                stops += [(a, 0), (b, s)]
            stops.append((g[-1][1] + sign * over, 0))
            for x, power in stops:
                p = (y, x) if swap else (x, y)
                if power is None:
                    beam.travel(*p)
                else:
                    beam.line(p[0], p[1], power, feed)
        back = not back


# ------------------------------------------------------------------- test grid ---

# digits of strokes in a box 0.5 x 1: a seven-segment digit as open lines
_DIGITS = {
    "0": [[(0, 0), (.5, 0), (.5, 1), (0, 1), (0, 0)]],
    "1": [[(.25, 0), (.25, 1)]],
    "2": [[(0, 1), (.5, 1), (.5, .5), (0, .5), (0, 0), (.5, 0)]],
    "3": [[(0, 1), (.5, 1), (.5, 0), (0, 0)], [(0, .5), (.5, .5)]],
    "4": [[(0, 1), (0, .5), (.5, .5)], [(.5, 1), (.5, 0)]],
    "5": [[(.5, 1), (0, 1), (0, .5), (.5, .5), (.5, 0), (0, 0)]],
    "6": [[(.5, 1), (0, 1), (0, 0), (.5, 0), (.5, .5), (0, .5)]],
    "7": [[(0, 1), (.5, 1), (.5, 0)]],
    "8": [[(0, .5), (0, 1), (.5, 1), (.5, 0), (0, 0), (0, .5), (.5, .5)]],
    "9": [[(0, 0), (.5, 0), (.5, 1), (0, 1), (0, .5), (.5, .5)]],
    ".": [[(.2, 0), (.2, .15)]],
}
_PITCH = 0.8            # step of the digits in heights


def number_width(text, h):
    return ((len(text) - 1) * _PITCH + 0.5) * h


def number(text, x, y, h):
    """Number with its front-left corner in (x, y) -> open lines."""
    return [[(x + (i * _PITCH + a) * h, y + b * h) for a, b in line]
            for i, c in enumerate(text) for line in _DIGITS[c]]


class Grid(object):
    """Columns = power (grows to the right), rows = speed (grows away from the operator)."""

    def __init__(self, powers, speeds, cell, gap, labels):
        self.powers, self.speeds, self.cell = powers, speeds, cell
        self.pitch = cell + gap
        names = [["%g" % v for v in vs] for vs in (powers, speeds)]
        longest = max(number_width(n, 1.0) for n in names[0])
        self.h = min(4.0, (self.pitch - 1.0) / longest) if labels else 0.0
        self.left = max(number_width(n, self.h) for n in names[1]) + 2.0 if labels else 0.0
        self.front = self.h + 2.0 if labels else 0.0
        self.names = names
        self.width = self.left + len(powers) * self.pitch - gap
        self.height = self.front + len(speeds) * self.pitch - gap

    def corner(self, col, row, ox, oy):
        return ox + self.left + col * self.pitch, oy + self.front + row * self.pitch

    def label_lines(self, ox, oy):
        out = []
        for i, n in enumerate(self.names[0]):
            x, _ = self.corner(i, 0, ox, oy)
            out += number(n, x + (self.cell - number_width(n, self.h)) / 2.0, oy, self.h)
        for j, n in enumerate(self.names[1]):
            _, y = self.corner(0, j, ox, oy)
            out += number(n, ox + self.left - 2.0 - number_width(n, self.h), y + (self.cell - self.h) / 2.0, self.h)
        return out

    def cells(self, ox, oy):
        """[(power, speed, square)] from the weakest burn to the strongest."""
        out = [(p, v, shapely.box(x, y, x + self.cell, y + self.cell))
               for j, v in enumerate(self.speeds) for i, p in enumerate(self.powers)
               for x, y in [self.corner(i, j, ox, oy)]]
        return sorted(out, key=lambda c: c[0] / c[1])
