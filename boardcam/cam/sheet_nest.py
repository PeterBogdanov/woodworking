# -*- coding: utf-8 -*-
"""Placement of different flat parts on one rectangular blank.

Bottom-left fill: the largest part first, every part goes to the free place with the lowest
top edge, then the leftmost one. Free places come from two sources: a raster of the blank
(any shapes, also into concave places) and the corners made by the parts already placed
(rectangles pack without losing the raster step). Each place is confirmed on the exact
polygons, so the raster only proposes. This module decides where parts go; it is not the
safety check, that one is verify/sheet.py."""

import math

import numpy as np
import shapely
from shapely import affinity

EPS = 1e-6


def _cells(x0, y0, nx, ny, pitch):
    x = x0 + np.arange(nx) * pitch
    y = y0 + np.arange(ny) * pitch
    xx, yy = np.meshgrid(x, y)
    return shapely.box(xx, yy, xx + pitch, yy + pitch)


def _touched(geom, cells):
    """Every cell that geom touches at all."""
    shapely.prepare(geom)
    return shapely.intersects(geom, cells)


def _grown(poly, r):
    return shapely.buffer(poly, r) if r > 0.0 else poly


def _mask(poly, pitch):
    """-> (cells touched by poly, x and y of the corner of the mask), the corner is on the raster."""
    x0, y0, x1, y1 = poly.bounds
    i, j = math.floor(x0 / pitch), math.floor(y0 / pitch)
    nx, ny = math.floor(x1 / pitch) - i + 1, math.floor(y1 / pitch) - j + 1
    return _touched(poly, _cells(i * pitch, j * pitch, nx, ny, pitch)), i * pitch, j * pitch


def _fast_size(n):
    """The next length FFT likes: only factors 2, 3 and 5."""
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def _free(occupied, mask):
    """Rows and columns where the corner of the mask may stand so that nothing overlaps."""
    ny, nx = occupied.shape
    my, mx = mask.shape
    if my > ny or mx > nx:
        return np.empty(0, int), np.empty(0, int)
    size = (_fast_size(ny + my), _fast_size(nx + mx))
    f = np.fft.rfft2(occupied, size) * np.fft.rfft2(mask[::-1, ::-1], size)
    hits = np.fft.irfft2(f, size)[my - 1:ny, mx - 1:nx]
    return np.nonzero(hits < 0.5)


class _Sheet(object):
    def __init__(self, w, h, gap, border, blocked, pitch):
        self.w, self.h, self.gap, self.border, self.pitch = w, h, gap, border, pitch
        self.nx, self.ny = int(math.ceil(w / pitch - EPS)), int(math.ceil(h / pitch - EPS))
        self.cells = _cells(-w / 2.0, -h / 2.0, self.nx, self.ny, pitch)
        self.occupied = np.zeros((self.ny, self.nx))
        self.near = []               # (polygon, its box, distance to keep): parts and zones
        for zone, clearance in blocked:
            # parts are grown by gap / 2 in the raster, so the zone takes the rest of its clearance
            self.near.append((zone, zone.bounds, clearance))
            self.occupied[_touched(_grown(zone, max(0.0, clearance - gap / 2.0)), self.cells)] = 1.0

    def fits(self, poly):
        x0, y0, x1, y1 = poly.bounds
        lx, ly = self.w / 2.0 - self.border + EPS, self.h / 2.0 - self.border + EPS
        if x0 < -lx or x1 > lx or y0 < -ly or y1 > ly:
            return False
        for k, (other, b, d) in enumerate(self.near):
            if b[0] - x1 < d and x0 - b[2] < d and b[1] - y1 < d and y0 - b[3] < d and poly.distance(other) < d - EPS:
                self.near.insert(0, self.near.pop(k))        # the next place probably fails here too
                return False
        return True

    def add(self, poly):
        self.near.append((poly, poly.bounds, self.gap))
        self.occupied[_touched(_grown(poly, self.gap / 2.0), self.cells)] = 1.0

    def corners(self, box):
        """Shifts that put the box of a part against the edges of the blank, of other parts and of zones."""
        xs, ys = [-self.w / 2.0 + self.border - box[0]], [-self.h / 2.0 + self.border - box[1]]
        for _, b, c in self.near:
            xs += [b[2] + c - box[0], b[0] - c - box[2]]
            ys += [b[3] + c - box[1], b[1] - c - box[3]]
        xx, yy = np.meshgrid(sorted(set(xs)), sorted(set(ys)))
        return xx.ravel(), yy.ravel()

    def places(self, poly, mask):
        """Candidate shifts of a turned part: (dx, dy) arrays inside the borders."""
        cells, mx, my = mask
        rows, cols = _free(self.occupied, cells)
        dx, dy = self.corners(poly.bounds)
        dx = np.concatenate([dx, -self.w / 2.0 + cols * self.pitch - mx])
        dy = np.concatenate([dy, -self.h / 2.0 + rows * self.pitch - my])
        x0, y0, x1, y1 = poly.bounds
        lx, ly = self.w / 2.0 - self.border + EPS, self.h / 2.0 - self.border + EPS
        ok = (x0 + dx >= -lx) & (x1 + dx <= lx) & (y0 + dy >= -ly) & (y1 + dy <= ly)
        return dx[ok], dy[ok]


def place(parts, blank_w, blank_h, gap, border, rotate=True, blocked=(), pitch=2.0):
    """parts = [(key, shapely Polygon in its own coordinates)], one entry per piece, mm.

    gap - between two parts, border - from a part to the edge of the blank, blocked =
    [(polygon, clearance)] in blank coordinates. rotate allows a quarter turn.
    -> (placed, left): placed = [(key, angle, dx, dy)] in the order of the input: turn the part
    about its origin by angle (0 or 90, counter-clockwise), then move it; the origin of the
    blank is its centre. left = keys that did not fit."""
    if not (blank_w > 0 and blank_h > 0 and pitch > 0) or gap <= 0 or border < 0:
        raise ValueError("bad blank %r x %r, gap %r, border %r or pitch %r" % (blank_w, blank_h, gap, border, pitch))
    if any(p.is_empty or not p.is_valid for _, p in parts):
        raise ValueError("a part has no valid outline")
    sheet = _Sheet(blank_w, blank_h, gap, border, blocked, pitch)
    turned, found = {}, {}
    for k in sorted(range(len(parts)), key=lambda i: (-parts[i][1].area, i)):
        key, poly = parts[k]
        best = None
        for angle in (0, 90) if rotate else (0,):
            kind = (key, poly.wkb, angle)
            if kind not in turned:
                t = affinity.rotate(poly, angle, origin=(0.0, 0.0)) if angle else poly
                turned[kind] = t, _mask(_grown(t, gap / 2.0), pitch)
            t, mask = turned[kind]
            dx, dy = sheet.places(t, mask)
            top, right = np.round(t.bounds[3] + dy, 6), np.round(t.bounds[2] + dx, 6)
            for i in np.lexsort((right, top)):
                score = (top[i], right[i], angle)
                if best is not None and score >= best[0]:
                    break
                there = affinity.translate(t, dx[i], dy[i])
                if sheet.fits(there):
                    best = score, angle, float(dx[i]), float(dy[i]), there
                    break
        if best is not None:
            found[k] = best[1:4]
            sheet.add(best[4])
    return ([(parts[k][0],) + found[k] for k in range(len(parts)) if k in found],
            [parts[k][0] for k in range(len(parts)) if k not in found])
