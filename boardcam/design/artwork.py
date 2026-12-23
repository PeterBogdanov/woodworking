# -*- coding: utf-8 -*-
"""Рисунки SVG и DXF -> плоские области для гравировки.

OpenSCAD import() для этого не годится: он не смотрит на цвет заливки (белое становится
деревом), спрямляет дуги LWPOLYLINE, замыкает открытые контуры и молча теряет текст.

SVG: фигуры накладываются в порядке рисования, тёмное режется, почти белое вырезается
из уже нарисованного. DXF: замкнутые контуры по правилу чёт-нечет, отрезки и дуги
сшиваются по концам. Всё, что не взято, возвращается списком предупреждений (i18n-ключ, параметры).
"""

import functools
import math
import os
import re
import xml.etree.ElementTree as ET

import numpy as np
import shapely
import shapely.affinity

from .. import i18n
from ..geometry.region import Region

PX = 25.4 / 96.0               # пиксель CSS, мм
MAX_BYTES = 5 * 1024 * 1024
MAX_SHAPES = 20000            # фигур SVG или сущностей DXF с учётом повторов use / INSERT
CURVE = 32                    # отрезков на кривую Безье
ARC_STEP = math.radians(4)    # шаг дуг
WHITE = 0.94                  # от этой яркости каждого канала цвет считается фоном


class ArtworkError(ValueError):
    """Файл не читается: несёт i18n-ключ и параметры."""

    def __init__(self, code, params=None):
        self.code, self.params = code, dict(params or {})
        super().__init__(i18n.t(code, i18n.DEFAULT_LANG, **self.params))


def parse(data, name):
    """bytes -> (геометрия shapely в мм, Y вверх; [(ключ, параметры)])."""
    if len(data) > MAX_BYTES:
        raise ArtworkError("errors.art.big", {"mb": MAX_BYTES // 1024 // 1024})
    ext = os.path.splitext(name)[1].lower()
    if ext == ".svg":
        geom, notes = _Svg(data).run()
    elif ext == ".dxf":
        geom, notes = _dxf(data)
    else:
        raise ArtworkError("errors.art.type", {"name": name})
    geom = _polygonal(geom)
    if geom.is_empty or geom.area <= 0.0:
        raise ArtworkError("errors.art.empty", {"name": name})
    return geom, notes


def contours(data, name):
    """bytes -> (замкнутые кольца в мм, Y вверх; предупреждения). Цвет не важен, белый фон листа не считается."""
    if len(data) > MAX_BYTES:
        raise ArtworkError("errors.art.big", {"mb": MAX_BYTES // 1024 // 1024})
    ext = os.path.splitext(name)[1].lower()
    if ext == ".svg":
        rings, notes = _Svg(data).rings()
    elif ext == ".dxf":
        rings, notes = _dxf_rings(data)
    else:
        raise ArtworkError("errors.art.type", {"name": name})
    if not rings:
        raise ArtworkError("errors.art.empty", {"name": name})
    return rings, notes


@functools.lru_cache(maxsize=16)
def _load(path, mtime, size):
    with open(path, "rb") as f:
        return parse(f.read(), os.path.basename(path))


def load(path):
    """Как parse(), но из файла; разбор запоминается до изменения файла."""
    try:
        st = os.stat(path)
    except OSError:
        raise ArtworkError("errors.art.missing", {"name": os.path.basename(path)})
    return _load(path, st.st_mtime_ns, st.st_size)


def place(geom, height, x=0.0, y=0.0, angle=0.0):
    """Рисунок высотой height мм с центром в (x, y), повёрнутый на angle градусов -> [Region]."""
    x0, y0, x1, y1 = geom.bounds
    k = float(height) / (y1 - y0)
    geom = shapely.affinity.translate(geom, -(x0 + x1) / 2.0, -(y0 + y1) / 2.0)
    geom = shapely.affinity.scale(geom, k, k, origin=(0, 0))
    geom = shapely.affinity.rotate(geom, float(angle), origin=(0, 0))
    geom = shapely.affinity.translate(geom, float(x), float(y))
    geom = _polygonal(shapely.simplify(geom, 0.005, preserve_topology=True))
    out = []
    for p in shapely.get_parts(geom):
        if p.area > 0.01:
            rings = [[tuple(c) for c in shapely.get_coordinates(r)[:-1]] for r in [p.exterior] + list(p.interiors)]
            out.append(Region(rings[0], rings[1:]))
    return out


def _polygonal(geom):
    parts = [p for p in shapely.get_parts(shapely.make_valid(geom)) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(parts) if parts else shapely.Polygon()


def fill(rings, evenodd):
    """Кольца -> закрашенная область по правилу nonzero или evenodd (самопересечения допустимы)."""
    rings = [np.asarray(r, dtype=float) for r in rings]
    rings = [r for r in rings if len(r) >= 3 and np.ptp(r, axis=0).max() > 0.0]
    if not rings:
        return shapely.Polygon()
    lines = [shapely.linestrings(np.vstack([r, r[:1]])) for r in rings]
    faces = shapely.get_parts(shapely.polygonize([shapely.union_all(lines)]))
    if not len(faces):
        return shapely.Polygon()
    p = shapely.get_coordinates(shapely.point_on_surface(faces))
    wind = np.zeros(len(p), dtype=int)
    for r in rings:
        a, b = r, np.roll(r, -1, axis=0)
        for k in range(0, len(p), 500):
            x, y = p[k:k + 500, 0:1], p[k:k + 500, 1:2]
            up, down = (a[:, 1] <= y) & (b[:, 1] > y), (a[:, 1] > y) & (b[:, 1] <= y)
            side = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])
            wind[k:k + 500] += (up & (side > 0)).sum(axis=1) - (down & (side < 0)).sum(axis=1)
    keep = (wind % 2 != 0) if evenodd else (wind != 0)
    return shapely.union_all(faces[keep]) if keep.any() else shapely.Polygon()


# ------------------------------------------------------------------------- SVG ---

_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])([^MmLlHhVvCcSsQqTtAaZz]*)")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}
_FUNC = re.compile(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)")
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_NAMED = {"white": (1.0, 1.0, 1.0), "snow": (1.0, 0.98, 0.98), "ivory": (1.0, 1.0, 0.94)}
_INHERIT = {"fill": "black", "fill-rule": "nonzero", "stroke": "none", "stroke-width": "1", "color": "black",
            "stroke-linecap": "butt", "stroke-linejoin": "miter", "visibility": "visible"}
_SKIP = {"defs", "symbol", "clipPath", "mask", "pattern", "marker", "linearGradient", "radialGradient", "filter",
         "style", "title", "desc", "metadata", "script"}


def _floats(s):
    return [float(v) for v in _NUM.findall(s or "")]


_UNITS = {"mm": 1.0 / PX, "cm": 10.0 / PX, "in": 96.0, "pt": 96.0 / 72.0, "pc": 16.0}


def _length(s, default=0.0, ref=1.0):
    """Длина или доля -> число в пикселях; проценты берутся от ref."""
    v = _floats(s)
    if not v:
        return default
    s = str(s).strip()
    return v[0] * ref / 100.0 if s.endswith("%") else v[0] * _UNITS.get(s[-2:], 1.0)


def _is_white(color):
    c = color.strip().lower()
    if c in _NAMED:
        return min(_NAMED[c]) >= WHITE
    if c.startswith("#"):
        h = c[1:]
        h = "".join(x * 2 for x in h[:3]) if len(h) in (3, 4) else h[:6]
        try:
            return min(int(h[i:i + 2], 16) for i in (0, 2, 4)) / 255.0 >= WHITE
        except ValueError:
            return False
    if c.startswith("rgb"):
        v = _floats(c)[:3]
        top = 100.0 if "%" in c else 255.0
        return len(v) == 3 and min(v) / top >= WHITE
    return False


def _bezier(pts, n=CURVE):
    t = np.linspace(0.0, 1.0, n + 1)[1:, None]
    p = [np.asarray(q, dtype=float) for q in pts]
    while len(p) > 1:
        p = [a * (1 - t) + b * t for a, b in zip(p, p[1:])]
    return [tuple(q) for q in p[0]]


def _arc_points(cx, cy, rx, ry, phi, a0, da):
    n = max(2, int(math.ceil(abs(da) / ARC_STEP)))
    out = []
    for k in range(1, n + 1):
        a = a0 + da * k / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * math.cos(phi) - y * math.sin(phi), cy + x * math.sin(phi) + y * math.cos(phi)))
    return out


def _svg_arc(p0, rx, ry, rot, large, sweep, p1):
    """Дуга SVG по концам -> точки (SVG 1.1, приложение F.6)."""
    rx, ry = abs(rx), abs(ry)
    if p0 == p1:
        return []
    if rx == 0 or ry == 0:
        return [p1]
    phi = math.radians(rot)
    c, s = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2.0, (p0[1] - p1[1]) / 2.0
    x, y = c * dx + s * dy, -s * dx + c * dy
    lam = (x / rx) ** 2 + (y / ry) ** 2
    if lam > 1.0:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = max(0.0, (rx * ry) ** 2 - (rx * y) ** 2 - (ry * x) ** 2)
    k = math.sqrt(num / ((rx * y) ** 2 + (ry * x) ** 2)) * (-1.0 if large == sweep else 1.0)
    u, v = k * rx * y / ry, -k * ry * x / rx
    cx, cy = c * u - s * v + (p0[0] + p1[0]) / 2.0, s * u + c * v + (p0[1] + p1[1]) / 2.0
    a0 = math.atan2((y - v) / ry, (x - u) / rx)
    da = math.atan2((-y - v) / ry, (-x - u) / rx) - a0
    if sweep and da < 0:
        da += 2 * math.pi
    elif not sweep and da > 0:
        da -= 2 * math.pi
    return _arc_points(cx, cy, rx, ry, phi, a0, da)[:-1] + [p1]


def _arc_args(s):
    """Числа дуги; флаги могут быть слиты со следующим числом: a1 1 0 011 1."""
    out, i = [], 0
    while True:
        while i < len(s) and s[i] in " ,\t\r\n":
            i += 1
        if i >= len(s):
            return out
        if len(out) % 7 in (3, 4) and s[i] in "01":
            out.append(float(s[i]))
            i += 1
            continue
        m = _NUM.match(s, i)
        if not m:
            return out
        out.append(float(m.group(0)))
        i = m.end()


def path_subpaths(d):
    """Атрибут d -> [(точки, замкнут)]."""
    subs, cur = [], []
    pos = start = (0.0, 0.0)
    ctrl, prev = None, ""

    def flush(closed):
        if len(cur) > 1:
            subs.append((list(cur), closed))
        del cur[:]

    for cmd, raw in _CMD.findall(d or ""):
        up, rel = cmd.upper(), cmd.islower()
        if up == "Z":
            flush(True)
            pos = start
            prev = "Z"
            continue
        v = _arc_args(raw) if up == "A" else _floats(raw)
        n = _ARGS[up]
        for k in range(0, len(v) - n + 1, n):
            a = v[k:k + n]
            ox, oy = pos if rel else (0.0, 0.0)
            step = up if not (up == "M" and k) else "L"
            if step == "M":
                flush(False)
                pos = start = (ox + a[0], oy + a[1])
                cur.append(pos)
                prev = "M"
                continue
            if not cur:
                cur.append(pos)
            if step == "H":
                new = [(ox + a[0], pos[1])]
            elif step == "V":
                new = [(pos[0], oy + a[0])]
            elif step in ("L",):
                new = [(ox + a[0], oy + a[1])]
            elif step == "A":
                new = _svg_arc(pos, a[0], a[1], a[2], bool(a[3]), bool(a[4]), (ox + a[5], oy + a[6]))
            else:
                p = [(ox + a[i], oy + a[i + 1]) for i in range(0, n, 2)]
                if step in ("S", "T"):
                    same = ("C", "S") if step == "S" else ("Q", "T")
                    p.insert(0, (2 * pos[0] - ctrl[0], 2 * pos[1] - ctrl[1]) if prev in same else pos)
                ctrl = p[-2]
                new = _bezier([pos] + p)
            cur.extend(new)
            pos = new[-1] if new else pos
            prev = step
    flush(False)
    return subs


def _matrix(s):
    m = np.eye(3)
    for name, args in _FUNC.findall(s or ""):
        v = _floats(args)
        t = np.eye(3)
        if name == "matrix" and len(v) == 6:
            t[0], t[1] = [v[0], v[2], v[4]], [v[1], v[3], v[5]]
        elif name == "translate" and v:
            t[0, 2], t[1, 2] = v[0], v[1] if len(v) > 1 else 0.0
        elif name == "scale" and v:
            t[0, 0], t[1, 1] = v[0], v[1] if len(v) > 1 else v[0]
        elif name == "rotate" and v:
            c, s_ = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            cx, cy = (v[1], v[2]) if len(v) > 2 else (0.0, 0.0)
            t[0], t[1] = [c, -s_, cx - c * cx + s_ * cy], [s_, c, cy - s_ * cx - c * cy]
        elif name == "skewX" and v:
            t[0, 1] = math.tan(math.radians(v[0]))
        elif name == "skewY" and v:
            t[1, 0] = math.tan(math.radians(v[0]))
        m = m @ t
    return m


_ENTITY = re.compile(rb"""<!ENTITY\s+[\w.\-]+\s+(?:"[^"&%<>]{0,200}"|'[^'&%<>]{0,200}')\s*>""")
_LOST = {"text": "artwork.lost.text", "image": "artwork.lost.image", "clip": "artwork.lost.clip"}


class _Svg(object):
    def __init__(self, data):
        # вложенные сущности XML разворачиваются в гигабайты; Illustrator пишет только короткие адреса
        if b"\x00" in data or data.count(b"<!ENTITY") != len(_ENTITY.findall(data)):
            raise ArtworkError("errors.art.read", {"err": "XML entities / UTF-16"})
        try:
            self.root = ET.fromstring(data)
        except ET.ParseError as e:
            raise ArtworkError("errors.art.read", {"err": str(e)})
        if self._tag(self.root) != "svg":
            raise ArtworkError("errors.art.read", {"err": "<svg> not found"})
        self.ids = {e.get("id"): e for e in self.root.iter() if e.get("id")}
        self.css = []
        for e in self.root.iter():
            if self._tag(e) == "style":
                text = re.sub(r"/\*.*?\*/", "", "".join(e.itertext()), flags=re.S)
                for sel, body in _RULE.findall(text):
                    self.css.extend((s.strip(), self._decl(body)) for s in sel.split(","))
        self.dark = shapely.Polygon()
        self.light = shapely.Polygon()
        self.lost, self.count = {}, 0
        self.curves = []            # (точки, белая заливка без линии) - для чертежа детали

    @staticmethod
    def _tag(e):
        return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""

    @staticmethod
    def _decl(s):
        out = {}
        for part in (s or "").split(";"):
            k, sep, v = part.partition(":")
            if sep:
                out[k.strip()] = v.replace("!important", "").strip()
        return out

    def _style(self, e, parent):
        own = {k: v for k, v in e.attrib.items()}
        classes = (e.get("class") or "").split()
        for want in (self._tag(e),), tuple("." + c for c in classes), ("#" + (e.get("id") or ""),):
            for sel, decl in self.css:
                if sel in want or (want[0:1] and sel in tuple(self._tag(e) + w for w in want if w[:1] in ".#")):
                    own.update(decl)
        own.update(self._decl(e.get("style")))
        st = dict(parent)
        for k in _INHERIT:
            if own.get(k, "inherit") != "inherit":
                st[k] = own[k]
        st["own"] = own
        return st

    def _lose(self, what):
        self.lost[what] = self.lost.get(what, 0) + 1

    def run(self):
        self._walk(self.root, np.eye(3), dict(_INHERIT), 0)
        geom = self.dark
        if geom.is_empty and ("text" in self.lost or "image" in self.lost):
            raise ArtworkError("errors.art.text")   # остался в лучшем случае фон
        if geom.is_empty:
            geom = self.light                       # белый логотип без фона
        notes = [(_LOST[k], {"n": n}) for k, n in sorted(self.lost.items())]
        k = self._scale()
        return shapely.affinity.scale(geom, k, -k, origin=(0, 0)), notes

    def rings(self):
        """Замкнутые контуры независимо от цвета; куски сшиваются по концам, как в DXF."""
        self._walk(self.root, np.eye(3), dict(_INHERIT), 0)
        notes = [(_LOST[k], {"n": n}) for k, n in sorted(self.lost.items())]
        curves = list(self.curves)
        if len(curves) > 1:
            box = np.array([np.r_[p.min(axis=0), p.max(axis=0)] for p, _ in curves])
            whole = np.r_[box[:, :2].min(axis=0), box[:, 2:].max(axis=0)]
            curves = [c for c, b in zip(curves, box) if not (c[1] and np.allclose(b, whole, atol=1e-6))]
        k = self._scale()
        rings, open_n = _join([[(float(x) * k, -float(y) * k) for x, y in p] for p, _ in curves])
        if not rings and open_n:
            raise ArtworkError("errors.art.open", {"n": open_n})
        if open_n:
            notes.append(("artwork.lost.open", {"n": open_n}))
        return _unique(rings), notes

    def _scale(self):
        """мм на единицу рисунка: height="50mm" вместе с viewBox, иначе пиксели CSS."""
        box = _floats(self.root.get("viewBox"))
        for side, i in (("height", 3), ("width", 2)):
            s = self.root.get(side) or ""
            if len(box) == 4 and box[i] > 0 and not s.strip().endswith("%") and _length(s) > 0:
                return _length(s) * PX / box[i]
        return PX

    def _walk(self, e, m, parent, depth):
        tag = self._tag(e)
        if tag in _SKIP or not tag or depth > 60:
            return
        self.count += 1
        if self.count > MAX_SHAPES:
            raise ArtworkError("errors.art.complex", {"max": MAX_SHAPES})
        st = self._style(e, parent)
        own = st["own"]
        if own.get("display") == "none" or _length(own.get("opacity"), 1.0) == 0.0:
            return
        m = m @ _matrix(own.get("transform"))
        if own.get("clip-path", "none") != "none" or own.get("mask", "none") != "none":
            self._lose("clip")
        if tag in ("svg", "g", "a", "switch"):
            for c in e:
                self._walk(c, m, st, depth + 1)
        elif tag == "use":
            ref = e.get("href") or e.get("{http://www.w3.org/1999/xlink}href") or ""
            src = self.ids.get(ref.lstrip("#"))
            if src is not None:
                t = np.eye(3)
                t[0, 2], t[1, 2] = _length(e.get("x")), _length(e.get("y"))
                for c in (src if self._tag(src) == "symbol" else [src]):
                    self._walk(c, m @ t, st, depth + 1)
        elif tag in ("text", "image", "foreignObject"):
            self._lose("text" if tag == "text" else "image")
        elif st["visibility"] == "visible":
            subs = self._shape(tag, e)
            if subs:
                self._paint(subs, st, m)

    def _shape(self, tag, e):
        g = lambda k, d=0.0: _length(e.get(k), d)       # noqa: E731
        if tag == "path":
            return path_subpaths(e.get("d"))
        if tag in ("polygon", "polyline"):
            v = _floats(e.get("points"))
            return [(list(zip(v[0::2], v[1::2])), tag == "polygon")] if len(v) >= 4 else []
        if tag == "line":
            return [([(g("x1"), g("y1")), (g("x2"), g("y2"))], False)]
        if tag in ("circle", "ellipse"):
            rx, ry = (g("r"), g("r")) if tag == "circle" else (g("rx"), g("ry"))
            return [(_arc_points(g("cx"), g("cy"), rx, ry, 0.0, 0.0, 2 * math.pi), True)] if rx > 0 and ry > 0 else []
        if tag == "rect":
            x, y, w, h = g("x"), g("y"), g("width"), g("height")
            if e.get("width", "").endswith("%") or e.get("height", "").endswith("%"):
                vb = _floats(self.root.get("viewBox")) or [0, 0, _length(self.root.get("width")), _length(self.root.get("height"))]
                w, h = _length(e.get("width"), 0.0, vb[2]), _length(e.get("height"), 0.0, vb[3])
            if w <= 0 or h <= 0:
                return []
            rx, ry = g("rx", g("ry")), g("ry", g("rx"))
            rx, ry = min(rx, w / 2.0), min(ry, h / 2.0)
            if rx <= 0 or ry <= 0:
                return [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
            q = math.pi / 2.0
            ring = []
            for cx, cy, a in ((x + w - rx, y + ry, -q), (x + w - rx, y + h - ry, 0.0), (x + rx, y + h - ry, q),
                              (x + rx, y + ry, 2 * q)):
                ring.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
                ring.extend(_arc_points(cx, cy, rx, ry, 0.0, a, q))
            return [(ring, True)]
        return []

    def _paint(self, subs, st, m):
        own = st["own"]
        jobs = []
        painted = lambda k: (st[k] not in ("none", "transparent") and _length(own.get(k + "-opacity"), 1.0) > 0.0    # noqa: E731
                             and (k == "fill" or _length(st["stroke-width"], 1.0) > 0))
        if painted("fill") or painted("stroke"):
            blank = not painted("stroke") and _is_white(st["color"] if st["fill"] == "currentColor" else st["fill"])
            for p, closed in subs:
                if (closed or painted("fill")) and p[0] != p[-1]:
                    p = list(p) + [p[0]]
                xy = np.c_[np.asarray(p, dtype=float), np.ones(len(p))] @ m.T
                self.curves.append((xy[:, :2], blank))
        if painted("fill"):
            jobs.append((fill([p for p, _ in subs], st["fill-rule"] == "evenodd"), st["fill"]))
        width = _length(st["stroke-width"], 1.0)
        if painted("stroke"):
            cap = {"round": "round", "square": "square"}.get(st["stroke-linecap"], "flat")
            join = {"round": "round", "bevel": "bevel"}.get(st["stroke-linejoin"], "mitre")
            lines = [shapely.linearrings(p) if closed and len(p) > 2 else shapely.linestrings(p) for p, closed in subs]
            jobs.append((shapely.union_all(shapely.buffer(lines, width / 2.0, quad_segs=16, cap_style=cap,
                                                          join_style=join, mitre_limit=4.0)), st["stroke"]))
        for geom, color in jobs:
            geom = shapely.affinity.affine_transform(_polygonal(geom), [m[0, 0], m[0, 1], m[1, 0], m[1, 1], m[0, 2], m[1, 2]])
            geom = _polygonal(geom)
            if _is_white(st["color"] if color == "currentColor" else color):
                self.dark = shapely.difference(self.dark, geom)
                self.light = shapely.union(self.light, geom)
            else:
                self.dark = shapely.union(self.dark, geom)


# ------------------------------------------------------------------------- DXF ---

def _pairs(data):
    if data[:22].startswith(b"AutoCAD Binary DXF"):
        raise ArtworkError("errors.art.binary_dxf")
    lines = data.decode("utf-8", "replace").splitlines()
    out = []
    try:
        for k in range(0, len(lines) - 1, 2):
            out.append((int(lines[k]), lines[k + 1].strip()))
    except ValueError:
        raise ArtworkError("errors.art.read", {"err": "DXF, line %d" % (k + 1)})
    return out


def _entities(pairs):
    """-> ([сущности модели], {блок: (базовая точка, [сущности])}); сущность = (тип, [(код, значение)])."""
    section, blocks, model, block, i = None, {}, [], None, 0
    while i < len(pairs):
        code, val = pairs[i]
        i += 1
        if code != 0:
            continue
        body = []
        while i < len(pairs) and pairs[i][0] != 0:
            body.append(pairs[i])
            i += 1
        if val == "SECTION":
            section = dict(body).get(2)
        elif val in ("ENDSEC", "EOF"):
            section = None
        elif section == "BLOCKS":
            if val == "BLOCK":
                d = dict(reversed(body))
                block = d.get(2, "")
                blocks[block] = ((float(d.get(10, 0)), float(d.get(20, 0))), [])
            elif val == "ENDBLK":
                block = None
            elif block is not None:
                blocks[block][1].append((val, body))
        elif section == "ENTITIES":
            model.append((val, body))
    return model, blocks


def _bulge(p, q, b):
    """Дуга полилинии: b = tan(угол / 4), > 0 против часовой."""
    if abs(b) < 1e-9 or p == q:
        return [q]
    ang = 4.0 * math.atan(b)
    dx, dy = q[0] - p[0], q[1] - p[1]
    h = (1.0 - b * b) / (4.0 * b)
    cx, cy = (p[0] + q[0]) / 2.0 - dy * h, (p[1] + q[1]) / 2.0 + dx * h
    r = math.hypot(p[0] - cx, p[1] - cy)
    return _arc_points(cx, cy, r, r, 0.0, math.atan2(p[1] - cy, p[0] - cx), ang)[:-1] + [q]


def _polyline(verts, closed):
    """[(x, y, bulge)] -> точки."""
    pts = [verts[0][:2]]
    for a, b in zip(verts, verts[1:] + (verts[:1] if closed else [])):
        pts.extend(_bulge(a[:2], b[:2], a[2]))
    return pts


def _spline(degree, knots, ctrl, weights):
    """NURBS -> точки (де Бур), узлов на интервал достаточно для гладкой линии."""
    ctrl = [np.array([x * w, y * w, w]) for (x, y), w in zip(ctrl, weights)]
    n = len(ctrl)
    spans = [k for k in range(degree, n) if knots[k + 1] > knots[k]]
    out = []
    for k in spans:
        for t in np.linspace(knots[k], knots[k + 1], 65)[0 if not out else 1:]:
            d = [ctrl[j + k - degree].copy() for j in range(degree + 1)]
            for r in range(1, degree + 1):
                for j in range(degree, r - 1, -1):
                    lo, hi = knots[j + k - degree], knots[j + 1 + k - r]
                    a = (t - lo) / (hi - lo) if hi > lo else 0.0
                    d[j] = (1 - a) * d[j - 1] + a * d[j]
            out.append((float(d[degree][0] / d[degree][2]), float(d[degree][1] / d[degree][2])))
    return out


_INSUNITS = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}


def _dxf(data):
    rings, notes = _dxf_rings(data)
    return fill(rings, True), notes


def _dxf_rings(data):
    """Замкнутые контуры в мм, без повторов."""
    pairs = _pairs(data)
    model, blocks = _entities(pairs)
    unit = next((_INSUNITS.get(int(pairs[k + 1][1]), 1.0) for k in range(len(pairs) - 1)
                 if pairs[k] == (9, "$INSUNITS")), 1.0)
    lost, curves, count = {}, [], [0]
    ignore = {"SEQEND", "VERTEX", "POINT", "VIEWPORT", "ATTRIB", "ATTDEF"}

    def lose(kind):
        lost[kind] = lost.get(kind, 0) + 1

    def emit(pts, m):
        p = np.c_[np.asarray(pts, dtype=float), np.ones(len(pts))] @ m.T
        if len(p) > 1:
            curves.append([(float(a), float(b)) for a, b in p[:, :2]])

    def walk(ents, m, depth):
        i = 0
        while i < len(ents):
            kind, body = ents[i]
            i += 1
            count[0] += 1
            if count[0] > MAX_SHAPES:
                raise ArtworkError("errors.art.complex", {"max": MAX_SHAPES})
            d = dict(reversed(body))                 # первое значение кода
            f = lambda c, v=0.0: float(d.get(c, v))  # noqa: E731
            every = lambda c: [float(v) for k, v in body if k == c]      # noqa: E731
            if int(f(67)) == 1:
                continue                             # пространство листа
            mm = m
            if kind not in ("LINE", "SPLINE", "ELLIPSE") and f(230, 1.0) < 0:
                mm = m @ np.diag([-1.0, 1.0, 1.0])   # обратная нормаль: X зеркально
            if kind == "LINE":
                emit([(f(10), f(20)), (f(11), f(21))], mm)
            elif kind == "CIRCLE":
                emit([(f(10) + f(40), f(20))] + _arc_points(f(10), f(20), f(40), f(40), 0.0, 0.0, 2 * math.pi), mm)
            elif kind == "ARC":
                a0, a1 = math.radians(f(50)), math.radians(f(51))
                da = (a1 - a0) % (2 * math.pi) or 2 * math.pi
                emit([(f(10) + f(40) * math.cos(a0), f(20) + f(40) * math.sin(a0))]
                     + _arc_points(f(10), f(20), f(40), f(40), 0.0, a0, da), mm)
            elif kind == "ELLIPSE":
                rx = math.hypot(f(11), f(21))
                a0, da = f(41), (f(42, 2 * math.pi) - f(41)) % (2 * math.pi) or 2 * math.pi
                side = -1.0 if f(230, 1.0) < 0 else 1.0
                phi, ry = math.atan2(f(21), f(11)), rx * f(40, 1.0) * side
                x, y = rx * math.cos(a0), ry * math.sin(a0)
                emit([(f(10) + x * math.cos(phi) - y * math.sin(phi), f(20) + x * math.sin(phi) + y * math.cos(phi))]
                     + _arc_points(f(10), f(20), rx, ry, phi, a0, da), mm)
            elif kind == "LWPOLYLINE":
                verts = []
                for c, v in body:
                    if c == 10:
                        verts.append([float(v), 0.0, 0.0])
                    elif c == 20 and verts:
                        verts[-1][1] = float(v)
                    elif c == 42 and verts:
                        verts[-1][2] = float(v)
                if len(verts) > 1:
                    emit(_polyline([tuple(v) for v in verts], int(f(70)) & 1), mm)
            elif kind == "POLYLINE":
                verts = []
                while i < len(ents) and ents[i][0] == "VERTEX":
                    v = dict(reversed(ents[i][1]))
                    if not int(v.get(70, 0)) & 16:   # опорные точки сплайна не лежат на линии
                        verts.append((float(v.get(10, 0)), float(v.get(20, 0)), float(v.get(42, 0))))
                    i += 1
                if int(f(70)) & (16 | 64):
                    lose("POLYLINE 3D")
                elif len(verts) > 1:
                    emit(_polyline(verts, int(f(70)) & 1), mm)
            elif kind == "SPLINE":
                ctrl, knots = list(zip(every(10), every(20))), every(40)
                deg, w = int(f(71, 3)), every(41)
                if len(ctrl) > deg and len(knots) == len(ctrl) + deg + 1:
                    emit(_spline(deg, knots, ctrl, w if len(w) == len(ctrl) else [1.0] * len(ctrl)), mm)
                else:
                    lose("SPLINE")
            elif kind == "INSERT" and d.get(2) in blocks and depth < 20:
                (bx, by), sub = blocks[d[2]]
                c, s = math.cos(math.radians(f(50))), math.sin(math.radians(f(50)))
                sx, sy = f(41, 1.0), f(42, 1.0)
                t = np.array([[c * sx, -s * sy, f(10)], [s * sx, c * sy, f(20)], [0, 0, 1.0]])
                walk(sub, mm @ t @ np.array([[1.0, 0, -bx], [0, 1.0, -by], [0, 0, 1.0]]), depth + 1)
            elif kind not in ignore:
                lose(kind)

    walk(model, np.eye(3), 0)
    rings, open_n = _join(curves)
    notes = [("artwork.lost.open", {"n": open_n})] if open_n else []
    if lost:
        notes.append(("artwork.lost.entities", {"list": ", ".join("%s: %d" % kv for kv in sorted(lost.items()))}))
    if not rings and open_n:
        raise ArtworkError("errors.art.open", {"n": open_n})
    return [[(x * unit, y * unit) for x, y in r] for r in _unique(rings)], notes


def _unique(rings):
    """Без повторов: контур, нарисованный дважды, по правилу чёт-нечет исчез бы."""
    if len(rings) < 2:
        return rings
    poly = shapely.polygons([shapely.linearrings(r) for r in rings])
    sig = np.c_[shapely.bounds(poly), shapely.area(poly) / np.maximum(shapely.length(poly), 1e-12)]
    tol = 1e-4 * float(np.ptp(np.concatenate([np.asarray(r) for r in rings]), axis=0).max())
    return [r for i, r in enumerate(rings) if not (np.abs(sig[:i] - sig[i]) <= tol).all(axis=1).any()]


def _join(curves):
    """Куски -> замкнутые кольца; -> (кольца, сколько цепочек осталось открытыми)."""
    if not curves:
        return [], 0
    allp = np.concatenate([np.asarray(c) for c in curves])
    tol = max(1e-9, 1e-4 * float(np.ptp(allp, axis=0).max()))
    near = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1]) <= tol     # noqa: E731
    rings, rest, seen = [], [], set()
    for c in curves:
        if near(c[0], c[-1]) and len(c) > 3:
            rings.append(c[:-1])
        else:
            key = tuple(sorted((tuple(round(v / tol) for v in c[0]), tuple(round(v / tol) for v in c[-1])))) + (len(c),)
            if len(c) == 2 and key in seen:
                continue                             # отрезок нарисован дважды
            seen.add(key)
            rest.append(c)
    still = 0
    while rest:
        chain = list(rest.pop())
        while not near(chain[0], chain[-1]):
            best = min(((math.hypot(c[e][0] - chain[-1][0], c[e][1] - chain[-1][1]), k, e)
                        for k, c in enumerate(rest) for e in (0, -1)), default=None)
            if best is None or best[0] > tol:
                break
            c = rest.pop(best[1])
            chain.extend((c if best[2] == 0 else c[::-1])[1:])
        if near(chain[0], chain[-1]) and len(chain) > 3:
            rings.append(chain[:-1])
        else:
            still += 1
    return rings, still
