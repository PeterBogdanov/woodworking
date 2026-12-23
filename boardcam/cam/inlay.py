# -*- coding: utf-8 -*-
"""V-инкрустация: вставка к карману, вырезанному V-фрезой.

Вставка режется зеркально в отдельной заготовке и вклеивается лицом вниз. Карман на глубине z
имеет сечение P, сжатое на z*tan. Чтобы вставка совпала с ним, V-фреза проходит дополнение P
с начальной глубиной seat = глубина кармана - зазор под клей: на глубине seat край вставки - это
ровно P, выше к лицу она сужается так же, как карман, вместе с острыми углами. Ниже seat остаётся
просвет saw между досками, по нему вставку отпиливают.

Вокруг вставки заготовка снимается целиком до краёв, иначе борт лёг бы на деталь раньше вставки.
"""

import math

import numpy as np
import shapely
import shapely.affinity

from . import clear, vcarve
from ..design.model import Blank
from ..geometry.region import Region

MARGIN = 10.0           # от рисунка до края заготовки вставки, мм
DEFAULTS = {"glue": 0.5, "saw": 2.0, "thick": 10.0}
FIT_TOL = 0.05          # допустимое перекрытие вставки и кармана, мм
GAP_TOL = 0.15          # допустимая щель по краю на поверхности, мм


class Plug(object):
    """Вставка: n - её номер, index - номер надписи в плане, центр заготовки - (0, 0)."""

    def __init__(self, n, index, text, shape, center, blank, seat, depth, saw, glue):
        self.n, self.index, self.text = n, index, text
        self.shape, self.center, self.blank = shape, center, blank      # shape - зеркальный контур вставки
        self.seat, self.depth, self.saw, self.glue = seat, depth, saw, glue
        self.chains, self.lines, self.allowed = [], [], None

    @property
    def side(self):
        return "plug%d" % self.n

    def to_dict(self):
        return {"n": self.n, "engraving": self.index, "text": self.text, "blank": self.blank.to_dict(),
                "seat": self.seat, "depth": self.depth}

    def board(self):
        """Прямоугольник заготовки."""
        w, h = self.blank.size_x / 2.0, self.blank.size_y / 2.0
        return shapely.box(-w, -h, w, h)


def make(n, index, engraving, options, origin):
    """Размеры вставки; проходы добавляет plan()."""
    o = dict(DEFAULTS, **(options or {}))
    shape = shapely.union_all([vcarve.polygon(r) for r in engraving.regions])
    x0, y0, x1, y1 = shape.bounds
    c = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    mirrored = shapely.affinity.affine_transform(shape, [-1, 0, 0, 1, c[0], -c[1]])
    blank = Blank(math.ceil(x1 - x0 + 2 * MARGIN), math.ceil(y1 - y0 + 2 * MARGIN), o["thick"], origin)
    seat = engraving.depth - o["glue"]
    return Plug(n, index, engraving.text, mirrored, c, blank, seat, seat + o["saw"], o["saw"], o["glue"])


def _region(poly):
    ring = [(float(x), float(y)) for x, y in shapely.get_coordinates(poly.exterior)[:-1]]
    return Region(ring, [[(float(x), float(y)) for x, y in shapely.get_coordinates(h)[:-1]] for h in poly.interiors])


def plan(plug, vee, mill):
    """Проходы вставки: plug.lines для концевой mill, plug.chains для V-фрезы vee. -> площадь под mill."""
    tan = vcarve.half_tan(vee)
    limit, r = plug.saw * tan, mill["dia"] / 2.0
    board = plug.board()
    # внешний край отодвинут за заготовку: стенка нужна только у самой вставки
    far = shapely.buffer(board, r + 1.0 + 3.0 * limit, join_style="mitre")
    around = shapely.difference(far, plug.shape)
    floor = shapely.buffer(around, -limit, join_style="mitre", mitre_limit=3.0)
    plug.allowed = shapely.intersection(shapely.buffer(floor, -(r + vcarve.FIT), quad_segs=16), board)
    plug.lines = clear.rings(plug.allowed, min(float(mill["stepover"]), 0.8 * r))

    out = []
    for poly in clear.polygons(around):
        for c in vcarve.medial_axis(_region(poly)):
            for k in vcarve._clip_radius(c, limit):
                if all(abs(x) <= plug.blank.size_x / 2.0 and abs(y) <= plug.blank.size_y / 2.0 for x, y, _ in k):
                    out.append(k)
    edge = shapely.boundary(far)
    walls = [p for p in clear.lines_of(shapely.boundary(floor)) if len(p) > 1
             and shapely.distance(shapely.linestrings(p), edge) > limit + 0.5]
    rest = shapely.difference(shapely.intersection(floor, board), clear.swept(plug.lines, r - 0.02))
    rest = shapely.buffer(shapely.multipolygons(clear.polygons(rest)), vcarve.RIDGE)
    inner = shapely.buffer(floor, -vcarve.RIDGE, quad_segs=8)
    corners = clear.rings(inner, vcarve.RIDGE, need=rest) if clear.polygons(rest) and clear.polygons(inner) else []
    out += [[(x, y, limit) for x, y in p] for p in walls + corners if len(p) > 1]
    # фреза идёт от лица заготовки, а не от плоскости seat: радиус на поверхности больше
    plug.chains = [[(x, y, rad + plug.seat * tan) for x, y, rad in c] for c in out]
    return shapely.intersection(clear.swept(plug.lines, r), board).area


def cut_clear(g, plug, mill, cfg):
    from .ops import rough_levels
    clear.cut(g, plug.lines, rough_levels(plug.depth, mill["doc"]), 0.0, plug.allowed, mill, cfg)


def cut_vee(g, plug, vee, cfg):
    vcarve.cut_region(g, plug.chains, 0.0, vee, cfg)


# --------------------------------------------------------------------- проверка ---

def removed(moves, tool, z):
    """Что фреза сняла на глубине z от верха - по готовым перемещениям."""
    m = np.array([v[:6] for v in moves if v[6] and min(v[2], v[5]) < -z], dtype=float).reshape(-1, 6)
    if not len(m):
        return shapely.Polygon()
    a, b = m[:, :3].copy(), m[:, 3:].copy()
    for p, q in ((a, b), (b, a)):                       # часть хода выше z отрезается
        up = -p[:, 2] < z
        t = (z + p[up, 2]) / (p[up, 2] - q[up, 2])
        p[up] = p[up] + (q[up] - p[up]) * t[:, None]
    if tool["type"] != "vee":
        lines = shapely.linestrings(np.stack([a[:, :2], b[:, :2] + 1e-9], axis=1))
        return shapely.union_all(shapely.buffer(lines, tool["dia"] / 2.0, quad_segs=16))
    tan = vcarve.half_tan(tool)
    disc = [shapely.buffer(shapely.points(p[:, :2]), np.maximum((-p[:, 2] - z) * tan, 1e-6), quad_segs=16) for p in (a, b)]
    return shapely.union_all(shapely.convex_hull(shapely.union(*disc)))


def width(geom, limit=5.0):
    """Наибольшая толщина области, мм (с точностью до 0.005)."""
    if not clear.polygons(geom):
        return 0.0
    geom = shapely.multipolygons(clear.polygons(geom))
    lo, hi = 0.0, limit
    while hi - lo > 0.005:
        mid = (lo + hi) / 2.0
        if clear.polygons(shapely.buffer(geom, -mid / 2.0, quad_segs=4)):
            lo = mid
        else:
            hi = mid
    return lo


def check(plug, plug_moves, pocket_moves, base=0.0):
    """-> (перекрытие вставки и кармана, мм; щель по краю на поверхности, мм; не снято вокруг вставки, мм2).

    plug_moves, pocket_moves = [(перемещения, фреза)]. Сечения считаются по настоящим ходам обеих
    программ, вставка переворачивается обратно в координаты детали."""
    def plug_at(h):
        cut = shapely.union_all([removed(m, t, h) for m, t in plug_moves])
        return shapely.difference(plug.board(), cut)

    def pocket_at(z):
        return shapely.union_all([removed(m, t, base + z) for m, t in pocket_moves])
    cx, cy = plug.center
    back = [-1, 0, 0, 1, cx, cy]
    over = 0.0
    for z in (0.02, 0.33 * plug.seat, 0.67 * plug.seat, plug.seat - 0.02):
        solid = shapely.affinity.affine_transform(plug_at(plug.seat - z), back)
        over = max(over, width(shapely.difference(solid, pocket_at(z))))
    face = shapely.affinity.affine_transform(plug_at(plug.seat - 0.02), back)
    gap = width(shapely.difference(pocket_at(0.02), face))
    tan = vcarve.half_tan(next(t for _, t in plug_moves if t["type"] == "vee"))
    low = plug.seat + 0.75 * plug.saw
    flare = shapely.buffer(plug.shape, 0.75 * plug.saw * tan + FIT_TOL, join_style="mitre", mitre_limit=3.0)
    return over, gap, float(shapely.difference(plug_at(low), flare).area)
