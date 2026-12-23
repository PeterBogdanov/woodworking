# -*- coding: utf-8 -*-
"""Аналитические проверки траекторий: зазоры до стенок, покрытие дна, контур снаружи детали.

Перенос из board_v3 (main(): КОНТРОЛЬ ЗАЗОРОВ, coverage_check). Пороги
(-0.05 / -0.25 / +0.25, 2*wall_allow) - контракт, не трогать.
"""

import math

from ..cam.tabs import tab_distances
from ..geometry.polyline import pt, densify, dist_to_poly, dist_to_rings, point_inside, min_corner_angle
from ..geometry.distance import build_seg_grid, seg_grid_dist


def clearance_rough(pk, raster):
    """Минимальное расстояние центра фрезы до контура по концам и серединам проходов растра."""
    pts = raster.samples()
    if not pts:
        return 0.0
    return min(dist_to_rings(p, pk.rings) for p in pts)


def clearance_finish(pk, runs):
    allp = [p for rn in runs for p in rn]
    return (min(dist_to_rings(p, pk.rings) for p in allp) if allp else 0.0), len(allp)


def coverage_check(pk, segs, r_tool, min_bound_dist, step, cell=12.0, keep=None):
    """Все точки кармана, удалённые от контура не менее min_bound_dist,
    должны попадать в диск радиуса r_tool от траектории. keep - расстояние центра фрезы
    до стенки в этой операции: у черновой это радиус плюс припуск.
    -> (проверено, не снято, из них доступных фрезе, худший остаток)."""
    grid = build_seg_grid(segs, cell)
    xs = [p[0] for p in pk.outer]
    ys = [p[1] for p in pk.outer]
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    tested = missed = hard = 0
    worst = 0.0
    nx = int((xmax - xmin) / step)
    ny = int((ymax - ymin) / step)
    for i in range(nx + 1):
        for j in range(ny + 1):
            p = (xmin + i * step, ymin + j * step)
            if not pk.inside(p):
                continue
            if dist_to_rings(p, pk.rings) < min_bound_dist:
                continue
            tested += 1
            best = seg_grid_dist(grid, p, cell)
            if best > r_tool + 0.25:
                missed += 1
                if pk.reachable(p, r_tool, keep):      # фреза сюда физически влезает - это дыра
                    hard += 1
                    worst = max(worst, best - r_tool)
    return tested, missed, hard, worst


def profile_clearance(path, outline_ring, r):
    """Контур снаружи детали: каждая точка пути и середина каждой хорды должны быть
    вне контура и не ближе r к нему. -> (минимальное расстояние, число точек внутри детали)."""
    worst = 1e9
    inside = 0
    n = len(path)
    for i in range(n):
        a, b = path[i], path[(i + 1) % n]
        for p in (a, (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))):
            d = dist_to_poly(p, outline_ring)
            worst = min(worst, d)
            if point_inside(p, outline_ring):
                inside += 1
    return worst, inside


def profile_depth(moves, path, depth, tab_z, cfg, skip=()):
    """Глубина, до которой контур прорезан на самом деле, точка за точкой вдоль пути.

    moves - перемещения операции в координатах детали; skip = [(кольцо, зазор)] - места под
    прижимами, где материал остаётся намеренно. -> (мм пути не до глубины, мм табов тоньше замысла)."""
    import numpy as np
    dense = densify(path)
    dists, L = tab_distances(dense, cfg.tabs)
    half = cfg.tab_len / 2.0
    want = np.full(len(dense), -float(depth))
    if tab_z is not None and depth > tab_z:
        want = -(tab_z + (depth - tab_z) * np.clip((np.array(dists) - half) / cfg.tab_ramp, 0.0, 1.0))
    cut = np.array([m[:6] for m in moves if m[6] and min(m[2], m[5]) < 0.0], dtype=float).reshape(-1, 6)
    a, v = cut[:, :2], cut[:, 3:5] - cut[:, :2]
    vv = np.maximum((v * v).sum(axis=1), 1e-18)
    shallow = thin = 0
    for p, w in zip(dense, want):
        if any(point_inside(p, ring) or dist_to_poly(p, ring) < gap + 1.0 for ring, gap in skip):
            continue
        t = np.clip(((np.array(p) - a) * v).sum(axis=1) / vv, 0.0, 1.0)
        near = np.hypot(*(a + v * t[:, None] - p).T) < 0.02
        z = (cut[:, 2] + (cut[:, 5] - cut[:, 2]) * t)[near]
        z = z.min() if len(z) else 0.0
        shallow += z > w + 0.1
        thin += z < w - 0.1
    return shallow * L / len(dense), thin * L / len(dense)


def sharpest_corner(pk):
    return min_corner_angle(pk.outer)
