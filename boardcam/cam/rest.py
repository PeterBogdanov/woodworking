# -*- coding: utf-8 -*-
"""Доработка углов кармана мелкой концевой фрезой после крупной чистовой.

Что осталось, считается по настоящим ходам чистовой, а не по идеальной форме: область
замысла на высоте h минус след чистовой на той же высоте. В зоне скругления дна радиуса rc
контур на высоте h над дном отступает внутрь на fillet_offset(h, rc), там прямая фреза идёт
частыми уровнями лесенкой. Глубины положительные вниз, 0 - верх детали.
"""

import math

import numpy as np
import shapely

from . import clear
from .ops import fillet_offset, rough_levels

STAIR = 0.45         # длина ступени по дуге скругления, мм
SLIVER = 0.15        # полоски тоньше двух SLIVER не дорабатываются
MIN_AREA = 0.3       # мм2: меньший угол не стоит врезания
QUAD = 24


def polygon(region):
    return shapely.make_valid(shapely.Polygon(region.outer, region.holes))


def heights(depth, rc, doc):
    """Уровни сверху вниз: [(глубина, отступ контура)]; у скругления - по дуге."""
    if rc <= 0.0:
        return [(z, 0.0) for z in rough_levels(depth, doc)]
    straight = depth - rc
    out = [(z, 0.0) for z in rough_levels(straight, doc)] if straight > 1e-6 else []
    n = max(2, int(math.ceil(rc * math.pi / 2.0 / min(STAIR, doc))))
    for k in range(1, n + 1):
        h = rc * (1.0 - math.sin(math.pi / 2.0 * k / n))
        if depth - h > 1e-6:
            out.append((depth - h, fillet_offset(h, rc)))
    return out


def footprint(moves, depth, floor=None):
    """Осевые линии рабочих ходов на глубинах от depth до floor (без floor - ровно на depth)."""
    floor = depth if floor is None else floor
    seg = [((m[0], m[1]), (m[3], m[4])) for m in moves
           if m[6] and depth - 1e-3 < -m[2] < floor + 1e-3 and depth - 1e-3 < -m[5] < floor + 1e-3
           and (m[0], m[1]) != (m[3], m[4])]
    return shapely.linestrings(np.array(seg)) if seg else np.array([])


def centers(poly, r):
    """Где может стоять центр фрезы радиуса r."""
    return shapely.buffer(poly, -r, quad_segs=QUAD)


def _left(area, cut):
    """Остаток без волосяных полосок."""
    rest = shapely.difference(area, cut)
    core = shapely.buffer(rest, -SLIVER)
    parts = [p for p in clear.polygons(core)]
    if not parts:
        return shapely.Polygon()
    return shapely.intersection(rest, shapely.buffer(shapely.multipolygons(parts), 3.0 * SLIVER))


def corners(poly, r_big):
    """Идеальный остаток после фрезы радиуса r_big: для выбора фрезы до расчёта траекторий."""
    return _left(poly, shapely.buffer(centers(poly, r_big), r_big, quad_segs=QUAD))


def leftover(poly, r_big, r_small):
    """Сколько мм2 не достанет и мелкая фреза."""
    rest = corners(poly, r_big)
    return shapely.area(_left(rest, shapely.buffer(centers(poly, r_small), r_small, quad_segs=QUAD)))


class Rest(object):
    """Карман для доработки: groups = [[(глубина, проходы, область центров)]] - угол за углом."""

    def __init__(self, fid, poly, depth, rc, before, groups):
        self.fid, self.poly, self.depth, self.rc = fid, poly, depth, rc
        self.before, self.groups = before, groups


def prepare(fid, region, depth, rc, moves, big, mill):
    """moves - ходы чистовой big по этому карману; -> Rest."""
    poly = polygon(region)
    axis = footprint(moves, depth)
    r_big, rc_big, r = big["dia"] / 2.0, float(big.get("corner_r") or 0.0), mill["dia"] / 2.0
    step = min(float(mill["stepover"]), 0.45 * mill["dia"])

    def cut_by_big(h):
        rad = r_big - fillet_offset(h, rc_big)
        return shapely.union_all(shapely.buffer(axis, rad, quad_segs=QUAD)) if len(axis) and rad > 0 else shapely.Polygon()

    before = _left(poly, cut_by_big(max(rc, rc_big)))
    levels, cache = [], {}
    for z, inset in heights(depth, rc, float(mill["doc"])):
        area = shapely.buffer(poly, -inset, quad_segs=QUAD) if inset > 0 else poly
        key = round(min(depth - z, rc_big), 6)
        if key not in cache:
            cache[key] = cut_by_big(depth - z)
        need = _left(area, cache[key])
        allowed = centers(area, r)
        parts = [p for p in clear.polygons(need) if p.area >= MIN_AREA]
        if not parts or shapely.is_empty(allowed):
            continue
        zone = shapely.buffer(shapely.multipolygons(parts), r + 0.02)
        levels.append((z, [ln for ln in clear.rings(allowed, step, need=zone) if len(ln) > 1], allowed, zone))
    if not levels:
        return Rest(fid, poly, depth, rc, before, [])
    spots = clear.polygons(shapely.union_all([zone for _, _, _, zone in levels]))
    groups = []
    for spot in sorted(spots, key=lambda p: (round(-p.centroid.y, -1), p.centroid.x)):
        near = shapely.buffer(spot, 0.05)
        g = [(z, [ln for ln in lines if shapely.covers(near, shapely.linestrings(ln))], allowed)
             for z, lines, allowed, _ in levels]
        g = [lv for lv in g if lv[1]]
        if g:
            groups.append(g)
    return Rest(fid, poly, depth, rc, before, groups)


def check(rest, moves, tool):
    """-> (насколько фреза зашла за контур замысла, мм; остаток в плане, мм2)."""
    r, step = tool["dia"] / 2.0, 0.25
    x, y, need = [], [], []
    for x0, y0, z0, x1, y1, z1, cutting in moves:
        if min(z0, z1) >= 0.0:
            continue
        n = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / step)))
        for k in range(n + 1):
            z = z0 + (z1 - z0) * k / n
            if z < 0.0:
                x.append(x0 + (x1 - x0) * k / n)
                y.append(y0 + (y1 - y0) * k / n)
                need.append(r + fillet_offset(max(0.0, rest.depth + z), rest.rc) if z > -rest.depth - 1e-6 else 1e3)
    left = shapely.area(rest.before)
    if not x:
        return 0.0, left
    pts = shapely.points(x, y)
    dist = shapely.distance(shapely.boundary(rest.poly), pts)
    dist = np.where(shapely.covers(rest.poly, pts), dist, -dist)
    axis = footprint(moves, rest.depth - rest.rc, rest.depth)
    done = shapely.union_all(shapely.buffer(axis, r, quad_segs=QUAD)) if len(axis) else shapely.Polygon()
    return max(0.0, float(np.max(np.array(need) - dist))), shapely.area(_left(rest.before, done))
