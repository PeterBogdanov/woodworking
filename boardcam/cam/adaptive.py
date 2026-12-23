# -*- coding: utf-8 -*-
"""Адаптивная черновая выборка кармана: постоянная толщина снимаемого слоя.

Область допустимых центров фрезы A = {p: расстояние до стенки >= Rt}. От точки
спирального входа по A считается геодезическое расстояние T (fast marching на
сетке). Линии уровня T с шагом load - последовательные проходы: каждый сдвигает
фронт не больше чем на load, поэтому фреза нигде не идёт полной шириной. В узком
рукаве линии уровня превращаются в короткие поперечные дуги (трохоида).
У стенок остаётся полоска тоньше load, её снимает обычный обход контура.
"""

import heapq
import math

import numpy as np

from ..geometry.polyline import _dp

LOAD = 0.25              # шаг фронта в долях диаметра фрезы
MAX_CELLS = 250000       # предел размера сетки
MIN_HELIX = 0.3          # мм, меньший радиус спирали входа не используется
RAMP_TAN = math.tan(math.radians(3.0))


def _segments(rings):
    a = np.concatenate([np.asarray(r, dtype=float) for r in rings])
    b = np.concatenate([np.roll(np.asarray(r, dtype=float), -1, axis=0) for r in rings])
    keep = np.hypot(*(b - a).T) > 1e-9
    return a[keep], b[keep]


def _inside(rings, X, Y):
    """Маска узлов сетки внутри контура (чёт-нечет по строкам, острова исключаются)."""
    a, b = _segments(rings)
    out = np.zeros((len(Y), len(X)), dtype=bool)
    for i, y in enumerate(Y):
        hit = (a[:, 1] > y) != (b[:, 1] > y)
        if hit.any():
            p, q = a[hit], b[hit]
            xs = np.sort(p[:, 0] + (y - p[:, 1]) * (q[:, 0] - p[:, 0]) / (q[:, 1] - p[:, 1]))
            out[i] = np.searchsorted(xs, X, side="right") % 2 == 1
    return out


def _distance(rings, px, py, chunk=2000):
    """Расстояние от точек до ближайшего отрезка колец."""
    a, b = _segments(rings)
    d = b - a
    L2 = (d ** 2).sum(axis=1)
    out = np.empty(len(px))
    for k in range(0, len(px), chunk):
        x, y = px[k:k + chunk, None] - a[:, 0], py[k:k + chunk, None] - a[:, 1]
        t = np.clip((x * d[:, 0] + y * d[:, 1]) / L2, 0.0, 1.0)
        out[k:k + chunk] = np.sqrt(((x - t * d[:, 0]) ** 2 + (y - t * d[:, 1]) ** 2).min(axis=1))
    return out


def path_clearance(pockets, segs, step=1.0):
    """Наименьшее расстояние рабочих отрезков до стенок; отрицательное - центр фрезы вне карманов."""
    s = np.unique(np.round(np.array([a + b for a, b in segs], dtype=float), 4), axis=0)
    pts = []
    for x0, y0, x1, y1 in s:
        n = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / step)))
        t = np.arange(n + 1) / float(n)
        pts.append(np.column_stack([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t]))
    pts = np.unique(np.round(np.concatenate(pts), 3), axis=0)
    best = np.full(len(pts), -np.inf)
    for pk in pockets:
        a, b = _segments(pk.rings)
        for k in range(0, len(pts), 2000):
            x, y = pts[k:k + 2000, 0, None], pts[k:k + 2000, 1, None]
            hit = (a[:, 1] > y) != (b[:, 1] > y)
            with np.errstate(divide="ignore", invalid="ignore"):
                right = x < a[:, 0] + (y - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
            d = _distance(pk.rings, x[:, 0], y[:, 0])
            d[(hit & right).sum(axis=1) % 2 == 0] *= -1.0
            best[k:k + 2000] = np.maximum(best[k:k + 2000], d)
    return float(best.min())


class Field(object):
    """Расстояние до стенок кармана на сетке; считается один раз на карман."""

    def __init__(self, pk):
        xs = [p[0] for p in pk.outer]
        ys = [p[1] for p in pk.outer]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        self.h = max(0.4, math.sqrt(w * h / MAX_CELLS))
        self.x0, self.y0 = min(xs) - 2 * self.h, min(ys) - 2 * self.h
        self.nx, self.ny = int(w / self.h) + 5, int(h / self.h) + 5
        X = self.x0 + np.arange(self.nx) * self.h
        Y = self.y0 + np.arange(self.ny) * self.h
        self.dist = np.zeros((self.ny, self.nx))
        inside = _inside(pk.rings, X, Y)
        ii, jj = np.nonzero(inside)
        self.dist[ii, jj] = _distance(pk.rings, X[jj], Y[ii])

    def point(self, i, j):
        return (self.x0 + j * self.h, self.y0 + i * self.h)


def _march(allowed, sources, h):
    """Геодезическое расстояние (мм) по клеткам allowed от sources {(i, j): значение}."""
    ny, nx = allowed.shape
    ok = np.zeros((ny + 2, nx + 2), dtype=bool)
    ok[1:-1, 1:-1] = allowed
    W = nx + 2
    ok = ok.ravel().tolist()
    inf = float("inf")
    T = [inf] * len(ok)
    done = [False] * len(ok)
    heap = []
    for (i, j), v in sources.items():
        k = (i + 1) * W + j + 1
        T[k] = v
        heap.append((v, k))
    heapq.heapify(heap)
    while heap:
        _, k = heapq.heappop(heap)
        if done[k]:
            continue
        done[k] = True
        for n in (k - 1, k + 1, k - W, k + W):
            if done[n] or not ok[n]:
                continue
            a = min(T[n - 1], T[n + 1])
            b = min(T[n - W], T[n + W])
            if a > b:
                a, b = b, a
            if b - a >= h:
                v = a + h
            else:
                v = 0.5 * (a + b + math.sqrt(2.0 * h * h - (a - b) ** 2))
            if v < T[n]:
                T[n] = v
                heapq.heappush(heap, (v, n))
    return np.array(T).reshape(ny + 2, W)[1:-1, 1:-1]


def _isolines(T, level, cmin, cmax, field):
    """Линии уровня T = level: [(точки, замкнута)]."""
    nx = T.shape[1]
    points, links = {}, {}

    def cross(key, i0, j0, i1, j1):
        if key not in points:
            a, b = T[i0, j0], T[i1, j1]
            t = (level - a) / (b - a)
            p0, p1 = field.point(i0, j0), field.point(i1, j1)
            points[key] = (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
        return key

    for i, j in zip(*np.nonzero((cmin < level) & (cmax >= level))):
        i, j = int(i), int(j)
        c = [T[i, j] >= level, T[i, j + 1] >= level, T[i + 1, j + 1] >= level, T[i + 1, j] >= level]
        base = i * nx + j
        e = []
        if c[0] != c[1]:
            e.append(cross(2 * base, i, j, i, j + 1))
        if c[1] != c[2]:
            e.append(cross(2 * (base + 1) + 1, i, j + 1, i + 1, j + 1))
        if c[2] != c[3]:
            e.append(cross(2 * (base + nx), i + 1, j, i + 1, j + 1))
        if c[3] != c[0]:
            e.append(cross(2 * base + 1, i, j, i + 1, j))
        if len(e) == 4 and (T[i:i + 2, j:j + 2].mean() >= level) == c[0]:
            pairs = [(e[0], e[1]), (e[2], e[3])]
        elif len(e) == 4:
            pairs = [(e[3], e[0]), (e[1], e[2])]
        else:
            pairs = [(e[0], e[1])]
        for a, b in pairs:
            links.setdefault(a, []).append(b)
            links.setdefault(b, []).append(a)

    out, seen = [], set()

    def walk(start):
        line = [start]
        seen.add(start)
        while True:
            nxt = [n for n in links[line[-1]] if n not in seen]
            if not nxt:
                return line
            seen.add(nxt[0])
            line.append(nxt[0])

    for k in [k for k in links if len(links[k]) == 1]:
        if k not in seen:
            out.append(([points[n] for n in walk(k)], False))
    for k in links:
        if k not in seen:
            line = walk(k)
            out.append(([points[n] for n in line], len(line) > 2))
    return out


def _nearest(points, p):
    a = np.asarray(points)
    d = np.hypot(a[:, 0] - p[0], a[:, 1] - p[1])
    k = int(d.argmin())
    return k, float(d[k])


class Front(object):
    """Один проход: линия уровня и проходы, которые должны быть сделаны до него."""

    def __init__(self, pts, closed, level):
        self.pts, self.closed, self.level = pts, closed, level
        self.parents = []


class Island(object):
    """Связный кусок области центров: вход по спирали и проходы от него."""

    def __init__(self, center, helix_r, fronts):
        self.center, self.helix_r, self.fronts = center, helix_r, fronts


def _fronts(T, load, field):
    big = np.where(np.isfinite(T), T, np.nan)
    corners = np.stack([big[:-1, :-1], big[:-1, 1:], big[1:, :-1], big[1:, 1:]])
    bad = np.isnan(corners).any(axis=0)
    cmin = np.where(bad, np.inf, corners.min(axis=0))
    cmax = np.where(bad, -np.inf, corners.max(axis=0))
    top = float(np.nanmax(big))
    fronts, prev = [], []
    n = max(1, int(math.ceil(top / load - 1e-9)))
    step = top / n
    for k in range(1, n + 1):
        level = min(k * step, top - 1e-3)
        cur = [Front(pts, closed, level) for pts, closed in _isolines(T, level, cmin, cmax, field)
               if len(pts) >= 2]
        if prev:
            allp = np.concatenate([np.asarray(f.pts) for f in prev])
            owner = np.concatenate([np.full(len(f.pts), i) for i, f in enumerate(prev)])
            for f in cur:
                ids = set()
                for p in f.pts[::4] + [f.pts[-1]]:
                    ids.add(int(owner[_nearest(allp, p)[0]]))
                f.parents = [prev[i] for i in ids]
        fronts += cur
        if cur:
            prev = cur
    return fronts


def plan(pk, r_tool, allow, F_extra, dia):
    """Проходы для одного уровня -> (Rt, [Island])."""
    key = (round(r_tool, 6), round(allow, 6), round(F_extra, 6), round(dia, 6))
    cache = pk.__dict__.setdefault("_adaptive_cache", {})
    if key in cache:
        return cache[key]
    field = pk.__dict__.get("_adaptive_field")
    if field is None:
        field = pk._adaptive_field = Field(pk)
    load = LOAD * dia
    Rt = r_tool + allow + F_extra
    left = field.dist >= Rt
    islands = []
    while left.any():
        d = np.where(left, field.dist, 0.0)
        i, j = np.unravel_index(int(d.argmax()), d.shape)
        room = float(d[i, j]) - Rt
        if room < MIN_HELIX:
            break                       # остались щели: их проходит обход контура
        r0 = min(0.4 * dia, room)
        c = field.point(i, j)
        src = {}
        n = int(r0 / field.h) + 1
        for a in range(max(0, i - n), min(field.ny, i + n + 1)):
            for b in range(max(0, j - n), min(field.nx, j + n + 1)):
                if math.hypot(a - i, b - j) * field.h <= r0 and left[a, b]:
                    src[(int(a), int(b))] = 0.0
        T = _march(left, src, field.h)
        reached = np.isfinite(T)
        fronts = _fronts(T, load, field) if T[reached].max() > 1e-6 else []
        islands.append(Island(c, r0, fronts))
        left &= ~reached
    cache[key] = (Rt, islands)
    return cache[key]


def _helix(g, isl, z_from, z_to, tool):
    """Спиральный вход до глубины z_to (мм вниз) и круг на дне."""
    r, (cx, cy) = isl.helix_r, isl.center
    turns = max(1, int(math.ceil((z_to - z_from) / (2 * math.pi * r * RAMP_TAN))))
    seg = max(12, int(2 * math.pi * r / 1.0))
    n = turns * seg
    for k in range(1, n + seg + 1):
        a = 2 * math.pi * k / seg
        z = z_from + (z_to - z_from) * min(1.0, k / float(n))
        g.go(x=cx + r * math.cos(a), y=cy + r * math.sin(a), z=-z, f=tool["ramp"])
    return (cx + r, cy)


def cut(g, pk, z, z_prev, tool, allow, F_extra, cfg):
    """Выбрать карман на глубине z; z_prev - глубина предыдущего уровня. -> (Rt, проходов)."""
    Rt, islands = plan(pk, tool["dia"] / 2.0, allow, F_extra, tool["dia"])
    count = 0
    for isl in islands:
        g.go(z=cfg.z_retract, move="G0")
        g.go(x=isl.center[0] + isl.helix_r, y=isl.center[1], move="G0")
        top = z_prev - 0.5                 # полмиллиметра над дном предыдущего уровня
        g.go(z=cfg.z_link, move="G0")
        if z_prev > 1.0:
            g.go(z=1.0 - z_prev, move="G0")      # прошлый уровень здесь уже выбран
        g.go(z=-top, f=tool["plunge"])
        cur = _helix(g, isl, top, z, tool)
        done, last = set(), None
        todo = list(isl.fronts)
        while todo:
            ready = [f for f in todo if all(id(p) in done for p in f.parents)]
            kids = [f for f in ready if last is None or last in f.parents]
            best = min(kids or ready, key=lambda f: _nearest(f.pts, cur)[1])
            todo.remove(best)
            pts = list(best.pts)
            k, _ = _nearest(pts, cur)
            if best.closed:
                pts = pts[k:] + pts[:k] + [pts[k]]
            elif math.hypot(pts[0][0] - cur[0], pts[0][1] - cur[1]) > math.hypot(pts[-1][0] - cur[0], pts[-1][1] - cur[1]):
                pts.reverse()
            pts = _dp(pts, 0.02)
            link = _link(pk, cur, pts[0], Rt, best, last)
            if not link:
                # подъём, спуск в уже выбранное место предыдущего прохода
                q = isl.center
                if best.parents:
                    allp = [p for f in best.parents for p in f.pts]
                    q = allp[_nearest(allp, pts[0])[0]]
                g.go(z=cfg.z_link, move="G0")
                g.go(x=q[0], y=q[1], move="G0")
                g.go(z=1.0 - z, move="G0")
                g.go(z=-z, f=tool["plunge"])
            for x, y in pts:
                g.go(x=x, y=y, f=tool["feed"])
            cur = pts[-1]
            last = best
            done.add(id(best))
            count += 1
        g.go(z=cfg.z_retract, move="G0")
    return Rt, count


def _link(pk, a, b, Rt, front, last):
    """Можно ли перейти к началу прохода по прямой, не поднимая фрезу."""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if last is None or last not in front.parents:
        if front.parents:
            return False
    if L > 4.0 * Rt:
        return False
    n = max(2, int(L / 0.5))
    return all(pk._good((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n), Rt) for k in range(n + 1))
