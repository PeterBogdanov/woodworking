# -*- coding: utf-8 -*-
"""V-гравировка: V-фреза идёт по средней линии области, глубина - по ширине штриха.

Фреза с полным углом A на глубине d режет полосу радиуса d * tan(A / 2). Если остриё стоит
на средней линии, а радиус равен расстоянию до границы, рез касается границы с обеих
сторон и не выходит за неё. Средняя линия - рёбра диаграммы Вороного точек границы;
рёбра, которые отвечают соседним точкам гладкой границы, отброшены.

Плоское дно: там, где штрих шире, чем даёт предел глубины, остриё идёт вдоль края на
постоянной глубине, середину выбирает концевая фреза, а углы дна, куда она не входит,
V-фреза проходит частыми линиями.
"""

import math

import numpy as np
import shapely
from shapely.ops import polylabel

from . import clear

STEP = 0.25          # шаг точек на границе, мм
CORNER_RATIO = 1.1   # путь по границе / хорда: больше - между точками есть угол
TOL = 0.01           # упрощение траектории, мм
RIDGE = 0.25         # шаг V-фрезы по плоскому дну, мм: гребешки ниже RIDGE / 2 / tan
FIT = 0.02           # допустимый выход звена средней линии за границу, мм


def half_tan(tool):
    return math.tan(math.radians(float(tool["angle"]) / 2.0))


def _sample(ring, step):
    """Замкнутое кольцо -> (точки не реже step, путь до каждой, периметр)."""
    a = np.asarray(ring, dtype=float)
    b = np.roll(a, -1, axis=0)
    pts, pos, total = [], [], 0.0
    for p, q in zip(a, b):
        L = float(np.hypot(*(q - p)))
        if L < 1e-9:
            continue
        n = max(1, int(math.ceil(L / step)))
        t = np.arange(n) / float(n)
        pts.append(p + (q - p) * t[:, None])
        pos.append(total + L * t)
        total += L
    return np.concatenate(pts), np.concatenate(pos), total


def _two_nearest(pts, q):
    """Две ближайшие точки границы: середина ребра Вороного равноудалена от своей пары."""
    P, Q = shapely.points(pts), shapely.points(q)
    tree = shapely.STRtree(P)
    first, d0 = tree.query_nearest(Q, all_matches=False, return_distance=True)
    out = np.empty((len(q), 2), dtype=int)
    out[first[0], 0] = out[first[0], 1] = first[1]
    reach = np.empty(len(q))
    reach[first[0]] = d0 * 1.001 + 1e-6
    todo = np.arange(len(q))
    while len(todo):
        k, i = tree.query(Q[todo], predicate="dwithin", distance=reach[todo])
        k = todo[k]
        other = i != out[k, 0]
        k, i = k[other], i[other]
        order = np.lexsort((np.hypot(*(pts[i] - q[k]).T), k))
        k, i = k[order], i[order]
        found, at = np.unique(k, return_index=True)
        out[found, 1] = i[at]
        todo = np.setdiff1d(todo, found)
        reach[todo] *= 2.0
    return out


class _Area(object):
    """Область с быстрыми запросами: внутри ли точка, далеко ли до границы."""

    def __init__(self, poly):
        self.poly = poly
        shapely.prepare(self.poly)
        a, b = [], []
        for ring in shapely.get_rings(shapely.get_parts(poly)):
            c = shapely.get_coordinates(ring)
            a.append(c[:-1])
            b.append(c[1:])
        self.sides = shapely.STRtree(shapely.linestrings(np.stack([np.concatenate(a), np.concatenate(b)], axis=1)))

    def inside(self, p):
        return shapely.contains_xy(self.poly, p[:, 0], p[:, 1])

    def distance(self, p):
        i, d = self.sides.query_nearest(shapely.points(p[:, :2]), all_matches=False, return_distance=True)
        out = np.empty(len(p))
        out[i[0]] = d
        return out

    def excess(self, p, r):
        """Насколько круг радиуса r в точке p выходит за границу."""
        d = self.distance(p)
        return np.where(self.inside(p), r - d, r + d)

    def fits(self, a, ra, b, rb):
        """Отрезки a-b с радиусом от ra до rb не выходят за границу."""
        ok = np.ones(len(a), dtype=bool)
        for t in (0.25, 0.5, 0.75):
            ok &= self.excess(a + (b - a) * t, ra + (rb - ra) * t) <= FIT
        return ok


def _corners(rings):
    """Вершины с острым для материала углом (внутренний угол области меньше 150 градусов)."""
    out = []
    for r in rings:
        a = np.asarray(r, dtype=float)
        u, v = a - np.roll(a, 1, axis=0), np.roll(a, -1, axis=0) - a
        turn = np.arctan2(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0], (u * v).sum(axis=1))
        out.append(a[turn > math.radians(30.0)])     # область слева от обхода
    return np.concatenate(out)


def medial_axis(region, step=STEP):
    """-> [[(x, y, радиус)]]: ветви средней линии между развилками и концами."""
    rings = region.rings()
    area = _Area(polygon(region))
    parts = [_sample(r, step) for r in rings]
    pts = np.concatenate([p[0] for p in parts])
    pos = np.concatenate([p[1] for p in parts])
    rid = np.concatenate([np.full(len(p[0]), i) for i, p in enumerate(parts)])
    per = np.array([p[2] for p in parts])
    edges = shapely.get_parts(shapely.voronoi_polygons(shapely.multipoints(pts), only_edges=True))
    seg = []
    for c, n in zip(np.split(*_coords(edges)), shapely.get_num_coordinates(edges)):
        seg.extend((c[i], c[i + 1]) for i in range(n - 1))
    seg = np.asarray(seg)
    A, B = seg[:, 0], seg[:, 1]
    keep = area.inside(A) & area.inside(B) & (np.hypot(*(A - B).T) > 1e-9)
    A, B = A[keep], B[keep]
    if not len(A):
        return _dot(region)
    near = _two_nearest(pts, (A + B) / 2.0)
    i, j = near[:, 0], near[:, 1]
    arc = np.abs(pos[i] - pos[j])
    arc = np.minimum(arc, per[rid[i]] - arc)
    chord = np.hypot(*(pts[i] - pts[j]).T)
    keep = (rid[i] != rid[j]) | (arc > CORNER_RATIO * chord)
    A, B = A[keep], B[keep]
    if not len(A):
        return _dot(region)
    # между двумя внутренними углами ребро длинное, а расстояние до границы на нём не линейно
    n = np.maximum(1, np.ceil(np.hypot(*(A - B).T) / step)).astype(int)
    A, B = (np.concatenate([a + (b - a) * (np.arange(m) + e)[:, None] / m for a, b, m in zip(A, B, n)])
            for e in (0, 1))
    return _chains(A, B, area, _corners(rings), step)


def _dot(region):
    """Круг (точка над i): средняя линия вырождена в центр, один укол."""
    area = polygon(region)
    c = polylabel(area, tolerance=0.005)
    p = (float(c.x), float(c.y), float(shapely.distance(shapely.boundary(area), c)))
    return [[p, p]]


def _coords(geoms):
    c = shapely.get_coordinates(geoms)
    return c, np.cumsum(shapely.get_num_coordinates(geoms))[:-1]


def _chains(A, B, area, corners, step):
    nodes, xy, adj = {}, [], []

    def node(p):
        k = (round(float(p[0]), 5), round(float(p[1]), 5))
        if k not in nodes:
            nodes[k] = len(xy)
            xy.append(k)
            adj.append(set())
        return nodes[k]

    # у острых выступов снаружи оба конца звена внутри, а середина может быть за границей
    ra, rb = area.distance(A), area.distance(B)
    keep = area.inside(A) & area.inside(B) & area.fits(A, ra, B, rb)
    for a, b in zip(A[keep], B[keep]):
        i, j = node(a), node(b)
        if i != j:
            adj[i].add(j)
            adj[j].add(i)
    if not xy:
        return []
    rad = list(area.distance(np.array(xy)))
    # ветвь к углу обрывается за шаг до него: довести до вершины, где глубина 0
    for i in [k for k in range(len(xy)) if len(adj[k]) == 1]:
        if len(corners):
            d = np.hypot(corners[:, 0] - xy[i][0], corners[:, 1] - xy[i][1])
            near = [k for k in np.argsort(d)[:8] if 1e-6 < d[k] < 4.0 * step] if rad[i] < 2.0 * step else []
            n = len(near)
            ok = area.fits(np.array([xy[i]] * n), rad[i], corners[near], 0.0) if n else []
            for k in [k for k, good in zip(near, ok) if good][:1]:       # угол соседнего зубца не подходит
                j = node(corners[k])
                if j == len(rad):
                    rad.append(0.0)
                adj[i].add(j)
                adj[j].add(i)
    used = set()
    out = []

    def walk(i, j):
        chain = [i, j]
        used.add((min(i, j), max(i, j)))
        while len(adj[chain[-1]]) == 2:
            nxt = [n for n in adj[chain[-1]] if (min(n, chain[-1]), max(n, chain[-1])) not in used]
            if not nxt:
                break
            used.add((min(nxt[0], chain[-1]), max(nxt[0], chain[-1])))
            chain.append(nxt[0])
        out.append(_simplify([(xy[n][0], xy[n][1], float(rad[n])) for n in chain], TOL))

    ends = [n for n in range(len(xy)) if len(adj[n]) != 2]
    for i in ends + list(range(len(xy))):            # вторым проходом - замкнутые кольца
        for j in list(adj[i]):
            if (min(i, j), max(i, j)) not in used:
                walk(i, j)
    return out


def _simplify(chain, tol):
    """Дуглас - Пекер по (x, y, радиус); концы сохраняются."""
    a = np.asarray(chain)
    keep = np.zeros(len(a), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(a) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        d, p = a[j] - a[i], a[i + 1:j] - a[i]
        L2 = float((d ** 2).sum())
        t = np.clip(p @ d / L2, 0.0, 1.0) if L2 > 1e-18 else np.zeros(len(p))
        e = np.sqrt(((p - t[:, None] * d) ** 2).sum(axis=1))
        k = int(np.argmax(e))
        if e[k] > tol:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return [tuple(float(v) for v in q) for q in a[keep]]


def _clip_radius(chain, limit):
    """Куски ветви, где радиус не больше limit; место перехода находится на звене."""
    out, cur = [], []
    for a, b in zip(chain, chain[1:]):
        if a[2] <= limit:
            cur = cur or [a]
        if (a[2] - limit) * (b[2] - limit) < 0:
            t = (limit - a[2]) / (b[2] - a[2])
            cur.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, limit))
        if b[2] <= limit:
            cur.append(b)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [c for c in out if len(c) > 1]


class Floor(object):
    """Плоское дно одной области: lines - проходы концевой фрезы, allowed - область её центров."""

    def __init__(self, poly, lines, allowed):
        self.poly, self.lines, self.allowed = poly, lines, allowed


def floor_of(region, limit, cone=False):
    """Плоское дно: край, отступивший внутрь на радиус V-фрезы на предельной глубине.

    Углы дерева, торчащие в рез, остаются острыми до дна. cone - фреза обходит их по дуге,
    получается конус: под инкрустацию, у вставки в этом месте такое же скругление."""
    if cone:
        return shapely.buffer(polygon(region), -limit, quad_segs=32)
    return shapely.buffer(polygon(region), -limit, join_style="mitre", mitre_limit=3.0)


def wide(floor):
    """Дно шире, чем разумно чистить одной V-фрезой."""
    return bool(clear.polygons(shapely.buffer(floor.poly, -1.5)))


def flat_bottom(region, chains, limit, mill, cone=False):
    """Ветви для V-фрезы и дно для концевой mill (None - дно проходит одна V-фреза).

    limit - радиус V-фрезы на предельной глубине. -> (ветви, Floor или None)"""
    floor = floor_of(region, limit, cone)
    if not clear.polygons(floor):
        return chains, None
    out = [k for c in chains for k in _clip_radius(c, limit)]
    lines, allowed = [], shapely.Polygon()
    if mill is not None:
        r = mill["dia"] / 2.0
        allowed = shapely.buffer(floor, -(r + FIT), quad_segs=16)
        lines = clear.rings(allowed, min(float(mill["stepover"]), 0.8 * r))
    rest = shapely.difference(floor, clear.swept(lines, r - 0.02)) if lines else floor
    walls = clear.lines_of(shapely.boundary(floor))
    rest = shapely.buffer(shapely.multipolygons(clear.polygons(rest)), RIDGE)
    inner = shapely.buffer(floor, -RIDGE, quad_segs=8)
    corners = clear.rings(inner, RIDGE, need=rest) if clear.polygons(inner) else []
    out += [[(x, y, limit) for x, y in p] for p in walls + corners if len(p) > 1]
    return out, Floor(floor, lines, allowed)


def _runs(chain, tan, lo, hi):
    """Куски ветви, где глубина больше lo; глубина ограничена уровнем hi."""
    z = [r / tan for _, _, r in chain]
    out, cur = [], []
    for k in range(len(chain)):
        near = z[k] > lo + 1e-6 or (k and z[k - 1] > lo + 1e-6) or (k + 1 < len(z) and z[k + 1] > lo + 1e-6)
        if near:
            cur.append((chain[k][0], chain[k][1], min(z[k], hi)))
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [r for r in out if len(r) > 1]


def max_radius(chains):
    return max((p[2] for c in chains for p in c), default=0.0)


def cut_region(g, chains, base, tool, cfg):
    """Одна буква (область): уровни через doc, на каждом - ветви по ближайшему концу.

    base - глубина поверхности, на которой стоит текст (0 - верх детали, иначе дно кармана)."""
    tan = half_tan(tool)
    deepest = max_radius(chains) / tan
    n = max(1, int(math.ceil(deepest / float(tool["doc"]) - 1e-9)))
    g.go(z=cfg.z_retract, move="G0")
    for lev in range(n):
        lo, hi = deepest * lev / n, deepest * (lev + 1) / n
        todo = [r for c in chains for r in _runs(c, tan, lo if lev else -1.0, hi)]
        down = False
        while todo:
            x, y = g.xy
            best = min(((math.hypot(r[e][0] - x, r[e][1] - y), i, e) for i, r in enumerate(todo) for e in (0, -1)))
            run = todo.pop(best[1])
            if best[2] == -1:
                run = run[::-1]
            if not (down and best[0] < 1e-4 and abs(g.z + base + run[0][2]) < 1e-3):
                if down:
                    g.go(z=cfg.z_link, move="G0")
                g.go(x=run[0][0], y=run[0][1], move="G0")
                g.go(z=min(cfg.z_link, 2.0) - base, move="G0")
                g.go(z=-base - run[0][2], f=tool["plunge"])
                down = True
            for px, py, d in run[1:]:
                g.go(x=px, y=py, z=-base - d, f=tool["feed"])
        g.go(z=cfg.z_link, move="G0")
    g.go(z=cfg.z_retract, move="G0")


# --------------------------------------------------------------------- проверка ---

def check(regions, base, moves, tool, step=0.1, flat=None, cone=False):
    """-> (наибольший выход за контур, мм; доля площади, до которой фреза не дошла).

    flat = (глубина дна от base, концевая фреза, её перемещения): плоское дно считается
    сделанным там, где прошла концевая фреза или линии V-фрезы лежат чаще двух RIDGE.

    Независимо от построения: по готовым перемещениям и контурам букв."""
    tan = half_tan(tool)
    m = np.array([v[:6] for v in moves if v[6]], dtype=float).reshape(-1, 6)
    if not len(m):
        return 0.0, 1.0
    area = shapely.union_all([polygon(reg) for reg in regions])
    a, b = m[:, :3], m[:, 3:]
    n = np.maximum(1, np.ceil(np.hypot(*(b - a)[:, :2].T) / step)).astype(int) + 1
    k = np.repeat(np.arange(len(m)), n)
    t = (np.arange(len(k)) - np.repeat(np.cumsum(n) - n, n)) / (n[k] - 1.0)
    P = a[k] + (b - a)[k] * t[:, None]
    r = np.maximum(0.0, -P[:, 2] - base) * tan
    P, r = P[r > 1e-9], r[r > 1e-9]
    over = float(_Area(area).excess(P, r).max()) if len(P) else 0.0
    r0, r1 = (np.maximum(0.0, -e[:, 2] - base) * tan for e in (a, b))
    cut = np.maximum(r0, r1) > 1e-6
    disc = [shapely.buffer(shapely.points(e[cut, :2]), np.maximum(q[cut], 1e-6), quad_segs=16)
            for e, q in ((a, r0), (b, r1))]
    left = shapely.difference(area, shapely.union_all(shapely.convex_hull(shapely.union(*disc))))
    if flat is not None:
        depth, mill, mill_moves = flat
        r = mill["dia"] / 2.0 if mill else 0.0
        c = np.array([v[:6] for v in mill_moves if v[6]], dtype=float).reshape(-1, 6)
        c = c[np.minimum(c[:, 2], c[:, 5]) < -base - 1e-6]
        done = shapely.Polygon()
        if len(c):
            # стенка наклонная, самое узкое место у дна: туда фреза обязана помещаться на любой глубине
            k = np.concatenate([c[:, :2] + (c[:, 3:5] - c[:, :2]) * t for t in (0.0, 0.25, 0.5, 0.75, 1.0)])
            over = max(over, float(_Area(area).excess(k, np.full(len(k), r + depth * tan)).max()))
            deep = c[np.maximum(c[:, 2], c[:, 5]) < -base - depth + 1e-3]
            done = shapely.union_all(shapely.buffer(shapely.linestrings(deep[:, [0, 1, 3, 4]].reshape(-1, 2, 2)), r, quad_segs=16))
        low = m[np.maximum(m[:, 2], m[:, 5]) < -base - depth + 1e-3]
        lines = shapely.linestrings(low[:, [0, 1, 3, 4]].reshape(-1, 2, 2))
        floor = shapely.union_all([floor_of(reg, depth * tan, cone) for reg in regions])
        done = shapely.union(done, shapely.union_all(shapely.buffer(lines, RIDGE)))
        left = shapely.union(shapely.difference(left, floor), shapely.difference(floor, done))
    return max(0.0, over), float(left.area / area.area)


def polygon(region):
    return shapely.make_valid(shapely.polygons(shapely.linearrings(region.outer),
                                               [shapely.linearrings(h) for h in region.holes] or None))
