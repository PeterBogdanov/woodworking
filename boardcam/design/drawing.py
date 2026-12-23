# -*- coding: utf-8 -*-
"""Чертёж SVG или DXF -> деталь: контур, карманы, островки; результат - текст .scad по контракту boardcam.

Цвет не важен, важна вложенность замкнутых контуров: самый большой - край детали, внутри него -
карманы, внутри карманов - островки. Точки не сглаживаются: что нарисовано, то и режется.
"""

import math

import numpy as np
import shapely
import shapely.affinity

from .. import i18n
from . import artwork

SIMPLIFY = 0.01        # мм, упрощение ломаных
MIN_AREA = 1.0         # мм2: меньшие контуры - мусор чертежа


class DrawingError(ValueError):
    def __init__(self, code, params=None):
        self.code, self.params = code, dict(params or {})
        super().__init__(i18n.t(code, i18n.DEFAULT_LANG, **self.params))


def split(rings):
    """Кольца -> (контур детали, [карманы с островками]) - многоугольники shapely."""
    polys = [p for p in (artwork.fill([r], True) for r in rings) if p.area >= MIN_AREA]
    for p in polys:
        if p.geom_type != "Polygon" or len(p.interiors):
            raise DrawingError("errors.shape.drawing_loop")        # контур пересекает сам себя
    polys.sort(key=lambda p: -p.area)
    depth = []
    for k, p in enumerate(polys):
        around = 0
        for q in polys[:k]:
            common = shapely.area(shapely.intersection(p, q))
            if common > p.area * (1.0 - 1e-4):
                around += 1
            elif common > MIN_AREA * 0.1:
                raise DrawingError("errors.shape.drawing_cross")
        depth.append(around)
    if depth.count(0) != 1:
        raise DrawingError("errors.shape.drawing_parts", {"n": depth.count(0)})
    inner = shapely.Polygon()
    for p, d in sorted(zip(polys[1:], depth[1:]), key=lambda pd: pd[1]):
        inner = shapely.union(inner, p) if d % 2 else shapely.difference(inner, p)
    pockets = [g for g in shapely.get_parts(inner) if g.geom_type == "Polygon" and g.area >= MIN_AREA]
    return polys[0], sorted(pockets, key=lambda g: (round(-g.bounds[3]), g.bounds[0]))


def fit(outline, pockets, size):
    """Центр в (0, 0); size = [ширина, высота] - масштаб по большей стороне, None - размер из файла."""
    x0, y0, x1, y1 = outline.bounds
    k = max(size) / max(x1 - x0, y1 - y0) if size else 1.0
    matrix = [k, 0.0, 0.0, k, -k * (x0 + x1) / 2.0, -k * (y0 + y1) / 2.0]
    move = lambda p: shapely.simplify(shapely.affinity.affine_transform(p, matrix), SIMPLIFY)  # noqa: E731
    return move(outline), [move(p) for p in pockets]


def wall(outline, pockets):
    """Самая тонкая перегородка: карман - край, карман - карман."""
    edge = shapely.linearrings(shapely.get_coordinates(shapely.get_exterior_ring(outline)))
    gaps = [shapely.distance(edge, p) for p in pockets]
    gaps += [shapely.distance(a, b) for i, a in enumerate(pockets) for b in pockets[:i]]
    return float(min(gaps)) if gaps else None


def _points(ring):
    p = np.asarray(shapely.get_coordinates(ring))[:-1]
    return "[" + ", ".join("[%.3f, %.3f]" % (x, y) for x, y in p) + "]"


def _polygon(p):
    rings = [p.exterior] + list(p.interiors)
    pts, paths, n = [], [], 0
    for r in rings:
        m = len(r.coords) - 1
        pts.append(_points(r)[1:-1])
        paths.append("[%s]" % ", ".join(str(i) for i in range(n, n + m)))
        n += m
    return "polygon(points = [%s],\n                paths = [%s]);" % (", ".join(pts), ", ".join(paths))


def build(data, filename, name, size=None, thickness=None, pocket_depth=None, with_pocket=True):
    """-> (текст .scad, сведения {size, points, pockets, skipped, wall, notes})."""
    rings, notes = artwork.contours(data, filename)
    outline, pockets = split(rings)
    skipped = 0 if with_pocket else len(pockets)
    outline, pockets = fit(outline, pockets if with_pocket else [], size)
    x0, y0, x1, y1 = outline.bounds
    w, h = x1 - x0, y1 - y0
    thick = float(thickness or 20.0)
    depth = float(pocket_depth or 0.0) or max(1.0, round(thick * 0.4, 1))
    if pockets and depth > thick - 3.0:
        raise DrawingError("errors.shape.drawing_deep", {"depth": depth, "thick": thick})
    thin = wall(outline, pockets)
    code = TEMPLATE % {
        "blank_x": math.ceil((w + 40.0) / 10.0) * 10, "blank_y": math.ceil((h + 40.0) / 10.0) * 10,
        "thick": _num(thick), "depth": _num(depth),
        "outline": _points(outline.exterior),
        "pockets": "\n        ".join(_polygon(p) for p in pockets) or "square(0);",
        "cut": "pocket_cut();" if pockets else "",
        "features": '[["pocket", 1, ["svg", "pocket:1"], pocket_depth, floor_r]]' if pockets else "[]",
        "export": 'else if (export == "pocket:1") {\n        pocket_region();\n    }' if pockets else "",
        "wall": '["wall_min", %.2f * min(k)], ' % thin if thin is not None else "",
        "w": "%.2f" % w, "h": "%.2f" % h, "shape": name}
    return code, {"size": [round(w, 2), round(h, 2)], "points": len(outline.exterior.coords) - 1,
                  "pockets": len(pockets), "skipped": skipped, "wall": thin, "notes": notes}


def _num(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


TEMPLATE = """// Drawing import, written by boardcam.design.drawing. Points are used as drawn.

/* [Заготовка] */
// Заготовка по X, мм
blank_x = %(blank_x)d;       // [50:5:800]
// Заготовка по Y, мм
blank_y = %(blank_y)d;       // [50:5:800]
// Толщина заготовки, мм
blank_thick = %(thick)s;     // [3:0.5:60]

/* [Изделие] */
// Размер по X, мм: рисунок растягивается
size_x = %(w)s;              // [10:0.5:800]
// Размер по Y, мм: рисунок растягивается
size_y = %(h)s;              // [10:0.5:800]
// Высота, мм
thick = %(thick)s;           // [3:0.5:60]
// Глубина карманов, мм
pocket_depth = %(depth)s;    // [0.5:0.5:50]
// Скругление дна у стенки, мм (0 - плоское дно, 6.35 - чашечная фреза)
floor_r = 0;                 // [0, 6.35]

/* [Hidden] */
export = "";
floor_style = "steps";
floor_steps = 12;
drawn_x = %(w)s;             // размер, в котором записаны точки
drawn_y = %(h)s;
k = [size_x / drawn_x, size_y / drawn_y];

module outline_region() {
    scale(k) polygon(%(outline)s);
}

module pocket_region() {
    scale(k) union() {
        %(pockets)s
    }
}

module pocket_cut() {
    eps = 0.01;
    if (floor_r <= 0) {
        translate([0, 0, -pocket_depth]) linear_extrude(pocket_depth + 1) pocket_region();
    } else if (floor_style == "exact") {
        minkowski() {
            translate([0, 0, -pocket_depth + floor_r])
                linear_extrude(pocket_depth + 2) offset(delta = -floor_r) pocket_region();
            sphere(r = floor_r, $fn = 32);
        }
    } else {
        for (s = [0 : floor_steps - 1]) {
            h0 = floor_r * (1 - cos(90 * s / floor_steps));
            h1 = floor_r * (1 - cos(90 * (s + 1) / floor_steps));
            d  = floor_r * (1 - sin(90 * (s + 0.5) / floor_steps));
            if (h0 < pocket_depth)
                translate([0, 0, -pocket_depth + h0 - eps])
                    linear_extrude(min(h1, pocket_depth + 1) - h0 + 2 * eps) offset(delta = -d) pocket_region();
        }
        if (pocket_depth > floor_r)
            translate([0, 0, -pocket_depth + floor_r - eps])
                linear_extrude(pocket_depth - floor_r + 1 + eps) pocket_region();
    }
}

module model() {
    difference() {
        translate([0, 0, -thick]) linear_extrude(thick) outline_region();
        %(cut)s
    }
}

function messages() = concat(
    (pocket_depth > thick - 3)
        ? [["error", "TOO_DEEP", str("pocket ", pocket_depth, " mm leaves less than 3 mm of floor in ", thick, " mm")]] : []
);
function has_error() = len(messages()) > 0;

echo(boardcam_design = [
    ["schema", 1], ["shape", "%(shape)s"], ["variant", "drawing"], ["units", "mm"],
    ["blank", [blank_x, blank_y, blank_thick]], ["origin", "corner"],
    ["thick", thick],
    ["outline", ["svg", "outline"]],
    ["features", %(features)s],
    ["derived", [%(wall)s["size", max(size_x, size_y)]]],
    ["messages", messages()]
]);

if (!has_error()) {
    if (export == "") {
        model();
    } else if (export == "outline") {
        outline_region();
    } %(export)s
}
"""
