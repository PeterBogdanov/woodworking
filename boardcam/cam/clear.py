# -*- coding: utf-8 -*-
"""Выборка концевой фрезой концентрическими проходами по областям shapely.

Область допустимых центров фрезы сжимается с шагом stepover; каждый проход - её граница.
need ограничивает проходы местом, где материал ещё остался: так мелкая фреза проходит
только углы после крупной. Глубины положительные вниз, 0 - верх детали.
"""

import math

import numpy as np
import shapely

RAMP = math.tan(math.radians(4.0))     # уклон врезания вдоль прохода
RAMP_LEG = 10.0                        # длина хода врезания, мм


def polygons(geom):
    """Только непустые многоугольники (buffer и difference могут вернуть линии и точки)."""
    return [p for p in shapely.get_parts(geom) if p.geom_type == "Polygon" and p.area > 1e-6]


def lines_of(geom):
    """Геометрия -> [[(x, y)]] без точек; куски одной линии склеены."""
    parts = [p for p in shapely.get_parts(geom) if p.geom_type in ("LineString", "LinearRing") and p.length > 0]
    if not parts:
        return []
    merged = shapely.line_merge(shapely.multilinestrings([shapely.linestrings(shapely.get_coordinates(p)) for p in parts]))
    return [[(float(x), float(y)) for x, y in shapely.get_coordinates(p)] for p in shapely.get_parts(merged)]


def rings(centers, step, need=None):
    """Проходы по области центров: граница, затем внутрь через step. Все точки области
    остаются не дальше step от какого-нибудь прохода."""
    out, k = [], 0
    while True:
        area = centers if k == 0 else shapely.buffer(centers, -k * step, quad_segs=16)
        polys = polygons(area)
        if not polys:
            return out
        if need is not None and not shapely.intersects(shapely.multipolygons(polys), need):
            return out
        edge = shapely.boundary(shapely.simplify(shapely.multipolygons(polys), 0.005))
        out.extend(lines_of(edge if need is None else shapely.intersection(edge, need)))
        k += 1


def swept(lines, r):
    """Площадь, которую накрывает фреза радиуса r."""
    if not lines:
        return shapely.Polygon()
    return shapely.union_all(shapely.buffer([shapely.linestrings(p) for p in lines], r, quad_segs=16))


def _closed(line):
    return len(line) > 3 and math.hypot(line[0][0] - line[-1][0], line[0][1] - line[-1][1]) < 1e-6


def _start_near(line, p):
    """-> (расстояние, линия, начатая с ближайшего к p места)."""
    a = np.asarray(line)
    d = np.hypot(a[:, 0] - p[0], a[:, 1] - p[1])
    if _closed(line):
        k = int(np.argmin(d[:-1]))
        return float(d[k]), line[k:-1] + line[:k + 1]
    return (float(d[0]), line) if d[0] <= d[-1] else (float(d[-1]), line[::-1])


def _leg(line, length):
    """Начало линии длиной не больше length."""
    out, left = [line[0]], length
    for a, b in zip(line, line[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L >= left:
            t = left / L if L > 0 else 0.0
            return out + [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)]
        out.append(b)
        left -= L
    return out


def _ramp(g, line, z0, z1, tool):
    """Врезание от z0 до z1 ходами туда-обратно по началу линии; заканчивается в её начале."""
    leg = _leg(line, RAMP_LEG)
    cum = [0.0]
    for a, b in zip(leg, leg[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    L = cum[-1]
    if L < 1.0 or z1 - z0 < 1e-6:
        g.go(z=-z1, f=tool["plunge"])
        return
    n = max(1, int(math.ceil((z1 - z0) / (2.0 * L * RAMP))))
    dz = (z1 - z0) / (2.0 * n)
    z = z0
    for _ in range(n):
        for pts, s in ((leg[1:], cum[1:]), (leg[-2::-1], [L - c for c in cum[-2::-1]])):
            for (x, y), c in zip(pts, s):
                g.go(x=x, y=y, z=-(z + dz * c / L), f=tool["ramp"])
            z += dz


def cut(g, lines, depths, top, allowed, tool, cfg):
    """Проходы lines на глубинах depths; top - глубина поверхности, allowed - где можно идти в материале."""
    cut_levels(g, [(z, lines, allowed) for z in depths], top, tool, cfg)


def cut_levels(g, levels, top, tool, cfg):
    """levels = [(глубина, проходы, область центров)] сверху вниз.

    На следующий проход и уровень фреза переходит не поднимаясь, если отрезок лежит в области
    центров той глубины, на которой она идёт."""
    feed = tool.get("feed_contour", tool["feed"])
    g.go(z=cfg.z_retract, move="G0")
    prev, down, safe = top, False, None
    for z, lines, allowed in levels:
        todo, fresh = [list(p) for p in lines if len(p) > 1], True      # fresh: глубина ещё прошлого уровня
        here = shapely.buffer(allowed, 1e-3)
        shapely.prepare(here)
        while todo:
            near = [_start_near(p, g.xy) for p in todo]
            k = min(range(len(todo)), key=lambda i: near[i][0])
            dist, line = near[k]
            todo.pop(k)
            stay = down and dist <= 3.0 * tool["dia"] and shapely.covers(safe, shapely.linestrings([g.xy, line[0]]))
            if stay:
                if dist > 1e-6:
                    g.go(x=line[0][0], y=line[0][1], f=tool["ramp"])
            else:
                if down:
                    g.go(z=cfg.z_link, move="G0")
                g.go(x=line[0][0], y=line[0][1], move="G0")
                g.go(z=min(cfg.z_link, 2.0) - prev, move="G0")
                g.go(z=-prev, f=tool["plunge"])
            if fresh or not stay:
                _ramp(g, line, prev, z, tool)
            fresh, down, safe = False, True, here
            for x, y in line[1:]:
                g.go(x=x, y=y, f=feed)
        if down:
            prev = z
    g.go(z=cfg.z_retract, move="G0")
