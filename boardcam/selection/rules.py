# -*- coding: utf-8 -*-
"""Выбор фрез и проверка выполнимости (DESIGN.md §5.4).

Правила детерминированные, считаются по каждому карману и каждой роли. Результат -
Plan: фреза на роль (с причиной) и список операций, либо отказы с кодами и
понятными фразами. Переопределения из задания ({"finish": "<id>"}) заставляют
взять конкретную фрезу; правила всё равно проверяются и могут отказать.
"""

import math

from ..cam import nest
from ..cam.ops import densify, in_zone
from ..cam.pocket import Pocket as CamPocket
from ..cam.settings import CamSettings
from ..cam.tabs import tab_count
from ..design.model import Message
from ..geometry.polyline import circle_points, dist_to_poly, path_length, point_inside
from ..geometry.offset import offset_outward
from .. import i18n
from . import messages as M


class OpSpec(object):
    """Одна операция. Операции с одинаковым filename пишутся в один файл .nc."""

    def __init__(self, kind, filename, role, title, **extra):
        self.kind, self.filename, self.role, self.title = kind, filename, role, title
        self.extra = extra

    def to_dict(self):
        d = {"kind": self.kind, "filename": self.filename, "role": self.role, "title": self.title}
        d.update({k: v for k, v in self.extra.items() if k not in ("pockets",)})
        return d


def _keepout_ring(k, dx, dy):
    """Зона запрета (машинные коорд.) -> кольцо в коорд. детали (сдвиг -dx,-dy)."""
    kind = k.get("kind", "rect")
    if kind == "rect":
        x0, y0, x1, y1 = float(k["x0"]), float(k["y0"]), float(k["x1"]), float(k["y1"])
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif kind == "circle":
        pts = circle_points((float(k["cx"]), float(k["cy"])), float(k["r"]), 0.5)
    elif kind == "polygon":
        pts = [(float(p[0]), float(p[1])) for p in k["points"]]
    else:
        return None
    return [(x - dx, y - dy) for (x, y) in pts]


def _plan_keepouts(pl, raw_ko, prof, roundover_tool, bridge):
    """Статусы прижимов для каждой копии детали; bridge - оставлять перемычку под прижимом на контуре."""
    design, cfg = pl.design, pl.cfg
    blank = design.blank
    dx, dy = blank.size_x / 2.0, blank.size_y / 2.0
    for i, k in enumerate(raw_ko):
        ring_m = _keepout_ring(k, 0.0, 0.0)
        ring_d = _keepout_ring(k, dx, dy)
        if ring_d:
            pl.keepouts.append({"id": k.get("id") or ("zone%d" % (i + 1)),
                                "ring": ring_d, "ring_m": ring_m,
                                "ring_nc": ring_m if blank.origin == "corner" else ring_d,
                                "z": float(k.get("z", 0.0)), "status": "ok"})
    if not pl.keepouts:
        return
    max_z = max(ko["z"] for ko in pl.keepouts)
    if max_z + 2.0 > cfg.z_retract:
        cfg.z_retract = max_z + 2.0
        pl.note("selection.note.keepout_z", level="info", z=cfg.z_retract)
    r_prof = prof["dia"] / 2.0 if prof else 3.0
    lim = r_prof + 1.0
    if design.outline.kind == "circle":
        ppath = circle_points((0.0, 0.0), design.outline.dia / 2.0 + r_prof + cfg.sag_finish, cfg.sag_finish)
    else:
        ppath = offset_outward(design.outline.region.outer, r_prof + cfg.sag_finish, cfg.sag_finish)
    ppath = densify(ppath)
    part_ring = design.outline.ring(0.5)
    pl.keepout_clearance = (ppath, lim)
    # что нельзя закрывать прижимом даже с перемычкой: карманы, отверстия, жёлоб, скругляемые кромки
    inner_lim = 1.0 + (roundover_tool["dia"] / 2.0 if roundover_tool else 0.0)
    inner = [reg.outer for pk in design.pockets for reg in pk.regions]
    inner += [circle_points(h.center, h.dia / 2.0, 0.5) for h in design.holes]
    groove_r = max([gv.tool_corner_r for gv in design.grooves] or [0.0]) + 1.0
    grooves = [densify(gv.centerline(0.5)) for gv in design.grooves]
    can_bridge = bridge and pl.profile.get("mode") == "full" and pl.roundover_scope not in ("outer", "all")
    offsets = (pl.layout or {}).get("offsets") or [(0.0, 0.0)]
    for ko in pl.keepouts:
        status, uncut = "ok", 0.0
        for ox, oy in offsets:
            ring = [(x - ox, y - oy) for (x, y) in ko["ring"]]
            over_part = any(design.outline.contains(p) for p in ring) or any(point_inside(p, ring) for p in part_ring)
            hit = [p for p in ppath if in_zone(p, ring, lim)]
            on_profile = bool(hit) or any(dist_to_poly(p, ppath) < lim for p in ring)
            if not over_part and not on_profile:
                continue
            busy = any(in_zone(p, ring, inner_lim) for r in inner for p in densify(r)) \
                or any(point_inside(p, r) for r in inner for p in ring) \
                or any(in_zone(p, ring, groove_r) for r in grooves for p in r)
            if can_bridge and hit and not busy and len(hit) < len(ppath):
                if status == "ok":
                    status = "bridge"
                uncut += len(hit) * path_length(ppath, True) / len(ppath)
            elif over_part:
                status = "over_part"
            elif status != "over_part":
                status = "over_profile"
        ko["status"] = status
        if status == "over_part":
            pl.refuse("KEEPOUT_OVER_PART", id=ko["id"])
        elif status == "over_profile":
            pl.refuse("KEEPOUT_OVER_PROFILE", id=ko["id"])
        elif status == "bridge":
            pl.bridges.append((ko["ring_nc"], lim))
            pl.note("selection.note.keepout_bridge", id=ko["id"], mm=max(0.0, uncut - 2.0 * r_prof),
                    out=ko["z"] + pl.profile["need"])


class Plan(object):
    def __init__(self, design, lib, material, cfg, lang=None):
        self.design, self.lib, self.material, self.cfg = design, lib, material, cfg
        self.lang = lang or i18n.DEFAULT_LANG
        self.refusals = []       # Message(error)
        self.notes = []          # Message(warn/info)
        self.tools = {}          # роль -> запись фрезы (масштабированная под материал)
        self.reasons = {}        # роль -> почему выбрана
        self.ops = []            # OpSpec по порядку выполнения
        self.cam_pockets = []    # (CamPocket, design.Pocket)
        self.profile = {}
        self.layout = None       # раскладка копий: count/max/offsets (cam.nest)
        self.flatten_total = 0.0
        self.keepouts = []       # зоны запрета (прижимы): id, ring (деталь), ring_m (машина), z
        self.keepout_clearance = None  # (profile path in part coords, half width mm) or None
        self.roughing = "raster"  # черновая карманов: "raster" или "adaptive"
        self.engravings = []     # (design.Engraving, глубина основания, [ветви средней линии по буквам])
        self.floors = {}         # номер в engravings -> [cam.vcarve.Floor]: плоское дно
        self.inlays = []         # вставки инкрустации (cam.inlay.Plug)
        self.inlay_options = None
        self.programs = "separate"  # "separate" - файл на операцию, "single" - один файл с M6
        self.bridges = []        # прижимы на линии контура: (кольцо в машинных коорд., зазор центра фрезы)
        self.roundover_scope = "off"   # off | outer | pockets | holes | all

    @property
    def ok(self):
        return not self.refusals

    def refuse(self, code, feature=None, **kw):
        self.refusals.append(Message("error", M.key(code), params=kw, feature=feature))

    def note(self, code, feature=None, level="warn", **kw):
        self.notes.append(Message(level, code, params=kw, feature=feature))

    def to_dict(self):
        return {"ok": self.ok,
                "refusals": [m.to_dict() for m in self.refusals],
                "notes": [m.to_dict() for m in self.notes],
                "tools": {r: {k: v for k, v in t.items()} for r, t in self.tools.items()},
                "reasons": self.reasons,
                "ops": [o.to_dict() for o in self.ops],
                "profile": self.profile,
                "layout": self.layout,
                "raster": getattr(self, "raster_strategy", "polar"),
                "roughing": self.roughing,
                "programs": self.programs,
                "engravings": [{"id": e.id, "text": e.text, "base": base, "font": e.family}
                               for e, base, _ in self.engravings],
                "inlays": [p.to_dict() for p in self.inlays],
                "flatten_total": self.flatten_total,
                "material": self.material["id"] if self.material else None,
                "keepouts": [{"id": ko["id"], "z": ko["z"], "status": ko.get("status", "ok"),
                              "ring_m": [[round(x, 3), round(y, 3)] for (x, y) in ko["ring_m"]]}
                             for ko in self.keepouts]}


def _finish_fits(pl, tool):
    """Прямая чистовая входит в каждый карман и достаёт до дна."""
    r = tool["dia"] / 2.0
    return all(dp.depth <= float(tool["loc"]) + 1e-9
               and (pk.plan_raster(r, 0.0, tool["stepover"]) or pk.contour_runs(r)[0]) for pk, dp in pl.cam_pockets)


def _plan_rest(pl, finish, forced):
    """Мелкая фреза для углов после чистовой: самая крупная, которая оставляет почти столько же, сколько самая мелкая."""
    from ..cam import rest
    polys = [(rest.polygon(pk.region), pk, dp) for pk, dp in pl.cam_pockets]
    todo = [(poly, pk, dp) for poly, pk, dp in polys if rest.corners(poly, finish["dia"] / 2.0).area >= 1.0]
    if not todo:
        pl.note("selection.note.rest_nothing", level="info", tool=finish["id"])
        return
    mills = [forced] if forced else pl.lib.tools_for("rest", "flat")
    mills = sorted((t for t in mills if t["type"] == "flat" and t["dia"] < finish["dia"] - 1e-6), key=lambda t: -t["dia"])
    if not mills:
        pl.refuse("REST_NONE", dia=finish["dia"])
        return
    left = [sum(rest.leftover(poly, finish["dia"] / 2.0, t["dia"] / 2.0) for poly, _, _ in todo) for t in mills]
    k = next(i for i, a in enumerate(left) if a <= 1.15 * min(left) + 2.0 * len(todo))
    mill = mills[k]
    for poly, pk, dp in todo:
        if dp.depth > float(mill["loc"]) + 1e-9:
            pl.refuse("REST_LOC", fid=pk.fid, depth=dp.depth, tool=mill["id"], loc=float(mill["loc"]))
        area = rest.leftover(poly, finish["dia"] / 2.0, mill["dia"] / 2.0)
        if area >= 1.0:
            pl.note("selection.note.rest_left", feature=pk.fid, level="info", fid=pk.fid, area=area, tool=mill["id"])
    pl.tools["rest"] = pl.lib.scaled_tool(mill, pl.material)
    pl.reasons["rest"] = i18n.t("selection.reason.rest", pl.lang, dia=finish["dia"])


def _flat_bottom(pl, e, chains, limit, forced):
    """Плоское дно надписи: фреза, проходы и ветви для V-фрезы; -> новые ветви.

    Берётся самая крупная фреза роли clear, которой достаётся не меньше 90 % того, что
    проходит самая мелкая: остаток V-фреза чистит частыми линиями, это долго."""
    from ..cam import clear, vcarve
    mills = [forced] if forced else sorted(pl.lib.tools_for("clear", "flat"), key=lambda t: -t["dia"])
    if pl.tools.get("clear"):
        mills = [pl.tools["clear"]]              # одна фреза на все надписи
    results = []
    for mill in mills or [None]:
        parts = [vcarve.flat_bottom(r, c, limit, mill, cone=e.inlay) for r, c in zip(e.regions, chains)]
        area = sum(clear.swept(f.lines, mill["dia"] / 2.0).area for _, f in parts if f and f.lines) if mill else 0.0
        results.append((mill, parts, area))
    best = max(a for _, _, a in results)
    mill, parts, area = next(r for r in results if r[2] >= 0.9 * best - 1e-9)
    floors = [f for _, f in parts if f]
    wide = [f for f in floors if vcarve.wide(f)]
    if mill is None and wide:
        pl.refuse("CLEAR_NONE", text=e.text)
    if area > 0.0 and e.depth > float(mill["loc"]):
        pl.refuse("CLEAR_LOC", text=e.text, depth=e.depth, tool=mill["id"], loc=float(mill["loc"]))
    if area > 0.0 and not pl.tools.get("clear"):
        pl.tools["clear"] = pl.lib.scaled_tool(mill, pl.material)
        pl.reasons["clear"] = i18n.t("selection.reason.clear", pl.lang)
    return [c for c, _ in parts], floors


def _plan_engravings(pl, tool, inner_margin, mill=None):
    """Надписи и рисунки: место (верх детали или дно кармана), глубина под фрезу, прижимы.

    Глубину задаёт ширина штриха, поэтому слишком толстые буквы - отказ, а не плоское дно."""
    import shapely
    import shapely.affinity
    from ..cam import vcarve
    design, cfg = pl.design, pl.cfg
    tan = vcarve.half_tan(tool)
    r_tool = tool["dia"] / 2.0
    part = shapely.polygons(design.outline.ring(0.05))
    pockets = [(vcarve.polygon(reg), p) for p in design.pockets for reg in p.regions]
    busy = [poly for poly, _ in pockets]
    busy += [shapely.buffer(shapely.points(h.center), h.dia / 2.0) for h in design.holes]
    busy += [shapely.buffer(shapely.linearrings(gv.centerline(0.05)), gv.tool_corner_r) for gv in design.grooves]
    offsets = (pl.layout or {}).get("offsets") or [(0.0, 0.0)]
    done = []
    for e in design.engravings:
        if not e.regions:
            pl.refuse("ENGRAVE_EMPTY", text=e.text)
            continue
        for code, params in e.notes:
            pl.note(code, name=e.text, **params)
        shape = shapely.union_all([vcarve.polygon(r) for r in e.regions])
        base, thick_left = None, design.thick
        for poly, p in pockets:
            # стенка кармана мешает корпусу фрезы, скругление у стенки - ровному дну
            room = max(r_tool + 1.0, p.floor_fillet_r + 0.5)
            if shapely.contains(poly, shape) and shapely.distance(shapely.boundary(poly), shape) >= room:
                base, thick_left = p.depth, design.thick - p.depth
        if base is None and shapely.contains(part, shape) \
                and shapely.distance(shapely.boundary(part), shape) >= inner_margin \
                and all(shapely.distance(b, shape) >= inner_margin for b in busy):
            base = 0.0
        if base is None:
            pl.refuse("ENGRAVE_PLACE", text=e.text)
            continue
        if any(shapely.distance(shape, other) < 0.5 for other in done):
            pl.refuse("ENGRAVE_OVERLAP", text=e.text)
        done.append(shape)
        for ko in pl.keepouts:
            ring = shapely.polygons(ko["ring"])
            if any(shapely.distance(shapely.affinity.translate(shapely.convex_hull(shape), ox, oy), ring) < r_tool + 1.0
                   for ox, oy in offsets):
                pl.refuse("ENGRAVE_KEEPOUT", text=e.text, id=ko["id"])
        chains = [vcarve.medial_axis(r) for r in e.regions]
        depth = max(vcarve.max_radius(c) for c in chains) / tan
        floors = []
        if e.depth is not None and depth > e.depth + 1e-6:
            chains, floors = _flat_bottom(pl, e, chains, e.depth * tan, mill)
            depth = e.depth
        limit = min(float(tool["loc"]), r_tool / tan, thick_left - float(pl.lib.machine.get("min_floor", 3.0)))
        if depth > limit + 1e-6:
            pl.refuse("ENGRAVE_DEPTH", text=e.text, depth=depth, limit=limit, tool=tool["id"])
        asked = (e.font or "").split(":")[0].strip()
        if asked and e.family and asked.lower() != e.family.lower():
            pl.note("selection.note.engrave_font", font=asked, used=e.family)
        if floors:
            pl.floors[len(pl.engravings)] = floors
        if e.inlay:
            _plan_inlay(pl, e, len(pl.engravings), base, tool, mill)
        pl.engravings.append((e, base, chains))


def _plan_inlay(pl, e, index, base, vee, forced):
    """Вставка к надписи: заготовка, фреза для окружения и проходы. Скорости - как для материала детали."""
    from ..cam import inlay, vcarve
    o = dict(inlay.DEFAULTS, **(pl.inlay_options or {}))
    if base > 0.0:
        return pl.refuse("INLAY_POCKET", text=e.text)
    if e.depth is None or e.depth - o["glue"] < 1.0:
        return pl.refuse("INLAY_DEPTH", text=e.text, need=o["glue"] + 1.0)
    plug = inlay.make(len(pl.inlays) + 1, index, e, o, pl.design.blank.origin)
    limit = min(float(vee["loc"]), vee["dia"] / 2.0 / vcarve.half_tan(vee))
    if plug.depth > limit + 1e-6:
        return pl.refuse("INLAY_LIMIT", text=e.text, depth=plug.depth, limit=limit)
    if plug.blank.thick < plug.depth + 3.0:
        return pl.refuse("INLAY_THIN", thick=plug.blank.thick, need=plug.depth + 3.0)
    if pl.tools.get("plug"):
        mills = [pl.tools["plug"]]               # одна фреза на все вставки
    else:
        mills = [forced] if forced else sorted(pl.lib.tools_for("clear", "flat"), key=lambda t: -t["dia"])
        mills = [t for t in mills if float(t["loc"]) >= plug.depth]
    if not mills:
        return pl.refuse("CLEAR_NONE", text=e.text)
    area = [inlay.plan(plug, vee, m) for m in mills]
    k = next(i for i, a in enumerate(area) if a >= 0.9 * max(area))
    if k != len(mills) - 1:
        inlay.plan(plug, vee, mills[k])
    if not pl.tools.get("plug"):
        pl.tools["plug"] = pl.lib.scaled_tool(mills[k], pl.material)
        pl.reasons["plug"] = i18n.t("selection.reason.plug", pl.lang)
    pl.inlays.append(plug)


def _join_programs(pl):
    """Операции верхней стороны - в один файл со сменой фрез (M6).

    Торцовка остаётся отдельной (после неё Z обнуляют заново), низ после переворота тоже;
    он уходит в конец списка. Контроллер различает фрезы только по номеру, поэтому
    номера обязаны быть и не должны совпадать."""
    seen = {}
    for op in pl.ops:
        tool = pl.tools[op.role]
        num = tool.get("num")
        if isinstance(num, bool) or not isinstance(num, int) or num < 1:
            pl.refuse("TOOL_NUM_MISSING", tool=tool["id"])
        elif seen.setdefault(num, tool["id"]) != tool["id"]:
            pl.refuse("TOOL_NUM_DUPLICATE", num=num, a=seen[num], b=tool["id"])
    flat = [op for op in pl.ops if op.kind == "flatten"]
    bottom = [op for op in pl.ops if op.extra.get("side") == "bottom"]
    plugs = [op for op in pl.ops if "inlay" in op.extra]         # другая заготовка - свой файл
    top = [op for op in pl.ops if op not in flat and op not in bottom and op not in plugs]
    if len(top) > 1:
        for op in top:
            op.filename = "01_all_tools.nc"
    for op in plugs:
        op.filename = "%d0_plug_all_tools.nc" % pl.inlays[op.extra["inlay"]].n
    pl.ops = flat + top + bottom + plugs


def _widest(region):
    """Diameter of the largest circle that fits into the region, mm (to 0.05)."""
    from shapely.geometry import Polygon
    shape = Polygon(region.outer, region.holes).buffer(0)
    x0, y0, x1, y1 = shape.bounds
    lo, hi = 0.0, min(x1 - x0, y1 - y0) / 2.0
    while hi - lo > 0.025:
        mid = (lo + hi) / 2.0
        lo, hi = (lo, mid) if shape.buffer(-mid).is_empty else (mid, hi)
    return 2.0 * lo


def cam_pockets_for(design):
    """Карманы дизайна -> карманы для траекторий (область может распасться на части)."""
    out = []
    for p in design.pockets:
        if len(p.regions) == 1:
            out.append((CamPocket(p.regions[0], p.id), p))
        else:
            for k, reg in enumerate(p.regions):
                out.append((CamPocket(reg, "%s%s" % (p.id, chr(ord('a') + k))), p))
    return out


def plan(design, lib, material=None, overrides=None, options=None, lang=None, offsets=None, pocket_bits=True):
    """offsets - готовые места копий на общей заготовке (jobs.sheet); без них копии расставляет cam.nest.
    pocket_bits=False - без фрез для карманов и без списка операций, для selection.clamps: проверка прижимов
    от них не зависит, а подбор занимает секунды."""
    cfg = CamSettings(lib.machine)
    overrides = dict(overrides or {})
    options = dict(options or {})
    mat = lib.material(material) if material else lib.reference_material()
    pl = Plan(design, lib, mat, cfg, lang=lang)
    if mat is None:
        pl.refuse("MATERIAL_UNKNOWN", mid=material, have=", ".join(m["id"] for m in lib.materials))
        return pl
    for m in design.errors():
        pl.refusals.append(Message("error", M.key("SHAPE_ERROR"), params={"code": m.code, "text": m.text}, feature=m.feature))
    if pl.refusals:
        return pl
    for m in design.messages:
        if m.level != "error":
            pl.notes.append(m)

    # переопределения из задания: фреза должна существовать и иметь роль
    forced = {}
    for role, tid in overrides.items():
        if not tid:
            continue
        t = lib.tool(tid)
        if t is None:
            pl.refuse("OVERRIDE_UNKNOWN", role=role, tid=tid)
        elif role not in t.get("roles", ()):
            pl.refuse("OVERRIDE_ROLE", tid=tid, role=role, roles=", ".join(t.get("roles", ())))
        else:
            forced[role] = t
    if pl.refusals:
        return pl

    def pick(role, tool):
        pl.tools[role] = lib.scaled_tool(tool, mat)
        if pl.tools[role]["rpm"] < min(mat["rpm"], 10 ** 9):
            pl.note("selection.note.rpm", tool=tool["id"], rpm=pl.tools[role]["rpm"], level="info")

    pl.cam_pockets = cam_pockets_for(design)
    # стратегия растра: дуги вокруг центра только для круглых досок (стенки-дуги соосны кольцам);
    # у прямых стенок дуги касаются стенки и оставляют полосы - там строки вдоль X
    strategy = 'polar' if design.outline.kind == 'circle' and options.get("raster", "auto") == "auto" \
        else options.get("raster", "linear")
    if strategy not in ('polar', 'linear'):
        strategy = 'linear'
    for pk, dp in pl.cam_pockets:
        pk.strategy = strategy
    pl.raster_strategy = strategy
    pl.roughing = options.get("roughing", "raster")
    pl.programs = options.get("programs", "separate")
    pl.inlay_options = options.get("inlay")
    blank, thick = design.blank, design.thick
    min_floor = float(lib.machine.get("min_floor", 3.0))

    # --- карманы: чистовая --------------------------------------------------------
    rest_on = options.get("rest") == "on"
    finish_tool = None
    fillets = sorted({round(p.floor_fillet_r, 2) for p in design.pockets})
    if design.pockets and pocket_bits:
        if len(fillets) > 1:
            pl.refuse("FINISH_FILLET", fid=", ".join(p.id for p in design.pockets), r=fillets[0],
                      nearest=i18n.t("selection.nearest.mixed_fillets", pl.lang,
                                     radii=", ".join(str(x) for x in fillets)))
        else:
            fr = fillets[0]
            if fr > 0:
                cands = [t for t in lib.tools_for("finish", "bowl") if abs(float(t.get("corner_r", 0)) - fr) <= 0.1]
                if "finish" in forced:
                    ft = forced["finish"]
                    if ft["type"] != "bowl" or abs(float(ft.get("corner_r", 0)) - fr) > 0.1:
                        pl.refuse("FINISH_FILLET", fid=design.pockets[0].id, r=fr,
                                  nearest=i18n.t("selection.nearest.forced", pl.lang,
                                                 tool=ft["id"], r=float(ft.get("corner_r", 0))))
                    else:
                        finish_tool = ft
                        pl.reasons["finish"] = i18n.t("selection.reason.finish_forced_match", pl.lang, r=fr)
                elif cands:
                    finish_tool = max(cands, key=lambda t: t["dia"])
                    pl.reasons["finish"] = i18n.t("selection.reason.finish_single_bowl", pl.lang, r=fr) \
                        if len(cands) == 1 else i18n.t("selection.reason.finish_biggest_bowl", pl.lang, r=fr)
                else:
                    near = M.nearest(lib.tools_for("finish"), "corner_r", fr)
                    pl.refuse("FINISH_FILLET", fid=", ".join(p.id for p in design.pockets), r=fr,
                              nearest=(i18n.t("selection.nearest.closest", pl.lang,
                                              tool=M.tool_short(near)) if near else ""))
            else:
                cands = lib.tools_for("finish", "flat")
                if rest_on:
                    # углы доберёт мелкая фреза, поэтому дно и стенки может пройти и крупная черновая
                    cands = [t for t in cands + [t for t in lib.tools_for("rough", "flat") if t not in cands]
                             if _finish_fits(pl, t)] or cands
                if "finish" in forced:
                    finish_tool = forced["finish"]
                    pl.reasons["finish"] = i18n.t("selection.reason.finish_forced", pl.lang)
                elif cands:
                    finish_tool = max(cands, key=lambda t: t["dia"])
                    pl.reasons["finish"] = i18n.t("selection.reason.finish_flat", pl.lang)
                else:
                    pl.refuse("FINISH_FLAT", fid=", ".join(p.id for p in design.pockets))
    if finish_tool is not None:
        pick("finish", finish_tool)
        r = finish_tool["dia"] / 2.0
        for pk, dp in pl.cam_pockets:
            if dp.depth > float(finish_tool["loc"]) + 1e-9:
                pl.refuse("FINISH_DEPTH", fid=pk.fid, depth=dp.depth, tool=finish_tool["id"], loc=float(finish_tool["loc"]))
            if dp.depth > thick - min_floor + 1e-9:
                pl.refuse("FLOOR_MIN", fid=pk.fid, depth=dp.depth, floor=thick - dp.depth, min=min_floor)
            ras = pk.plan_raster(r, 0.0, finish_tool["stepover"])
            runs, nbad = pk.contour_runs(r)
            if not ras and not runs:
                pl.refuse("FINISH_FITS", fid=pk.fid, tool=finish_tool["id"], dia=finish_tool["dia"], wide=_widest(pk.region))
            elif nbad:
                pl.note("selection.note.finish_leftover",
                        fid=pk.fid, tool=finish_tool["id"], n=nbad, allow=cfg.wall_allow,
                        feature=pk.fid, level="info")

    # --- карманы: черновая --------------------------------------------------------
    rough_tool = None
    if design.pockets and pocket_bits:
        cands = sorted(lib.tools_for("rough", "flat"), key=lambda t: -t["dia"])
        if "rough" in forced:
            cands = [forced["rough"]]
        if not cands:
            pl.refuse("ROUGH_NONE")
        else:
            for t in cands:
                fits = True
                for pk, dp in pl.cam_pockets:
                    if not pk.plan_raster(t["dia"] / 2.0, cfg.wall_allow, t["stepover"]):
                        fits = False
                        bad = pk
                        break
                if fits:
                    rough_tool = t
                    pl.reasons["rough"] = (i18n.t("selection.reason.rough_forced", pl.lang) if "rough" in forced else
                                           i18n.t("selection.reason.rough_biggest", pl.lang))
                    break
            if rough_tool is None:
                thin = min(cands, key=lambda t: t["dia"])
                pl.refuse("ROUGH_FITS", fid=bad.fid, smallest=M.tool_short(thin), wide=_widest(bad.region),
                          need=thin["dia"] + 2.0 * cfg.wall_allow)
    if rough_tool is not None:
        pick("rough", rough_tool)
        from ..cam.ops import fillet_offset
        for pk, dp in pl.cam_pockets:
            if dp.depth - cfg.floor_allow > float(rough_tool["loc"]) + 1e-9:
                pl.refuse("ROUGH_DEPTH", tool=rough_tool["id"], loc=float(rough_tool["loc"]), depth=dp.depth - cfg.floor_allow)
            F = fillet_offset(cfg.floor_allow, dp.floor_fillet_r)
            ras = pk.plan_raster(rough_tool["dia"] / 2.0, cfg.wall_allow, rough_tool["stepover"], F_extra=F)
            if not ras:
                pl.note("selection.note.rough_floor", fid=pk.fid, rt=ras.Rt, feature=pk.fid)

    if rest_on and finish_tool is not None and not pl.refusals:
        _plan_rest(pl, finish_tool, forced.get("rest"))

    # --- стенки ---------------------------------------------------------------------
    wall = design.derived.get("wall_min")
    if isinstance(wall, (int, float)) and wall < cfg.min_wall - 1e-9:
        pl.refuse("WALL_MIN", wall=wall, min=cfg.min_wall)

    # --- торцовка / толщина -----------------------------------------------------------
    flatten_opt = options.get("flatten", "auto")
    surf = forced.get("surface") or (max(lib.tools_for("surface"), key=lambda t: t["dia"]) if lib.tools_for("surface") else None)
    flatten = False
    if blank.thick < thick - 1e-9:
        pl.refuse("BLANK_THIN", bt=blank.thick, t=thick)
    elif blank.thick > thick + 1e-9:
        d = blank.thick - thick
        if flatten_opt == "off":
            pl.note("selection.note.blank_thicker_off", d=d, thick=thick)
        elif surf is None:
            if flatten_opt == "on":
                pl.refuse("FLATTEN_NONE", d=d)
            else:
                pl.note("selection.note.blank_thicker_no_tool", d=d, thick=thick)
        else:
            flatten = True
            pl.flatten_total = d
            pick("surface", surf)
            pl.reasons["surface"] = i18n.t("selection.reason.surface", pl.lang, d=d)

    # --- контур ---------------------------------------------------------------------
    prof_cands = lib.tools_for("profile", "flat")
    prof = forced.get("profile") or (max(prof_cands, key=lambda t: t["loc"]) if prof_cands else None)
    if prof is None:
        pl.refuse("PROFILE_NONE")
    else:
        pick("profile", prof)
        pl.reasons["profile"] = i18n.t("selection.reason.profile_forced", pl.lang) if "profile" in forced \
            else i18n.t("selection.reason.profile_longest", pl.lang)
        loc = float(prof["loc"])
        need = (thick if flatten else max(thick, blank.thick)) + cfg.profile_extra
        mode = options.get("profile_mode", "auto")
        if mode == "auto":
            mode = "full" if need <= loc - 1.2 else "flip"
        pl.profile = {"mode": mode, "need": need, "loc": loc}
        n_tabs = tab_count(path_length(design.outline.ring(0.05), True) + math.pi * prof["dia"], cfg)
        if n_tabs < cfg.tabs:
            pl.note("selection.note.tabs_fewer", level="info", n=n_tabs, usual=cfg.tabs)
            cfg.tabs = n_tabs
        if mode == "full":
            pl.profile["tab_z"] = thick - cfg.tab_h
        else:
            d_top = min(loc - 1.2, need - 4.0)
            d_bot = need - d_top + 2.5                      # перекрытие по стыку
            pl.profile.update({"d_top": d_top, "d_bot": d_bot, "tab_z_bot": thick - d_top - cfg.tab_h})
            pl.note("selection.note.profile_flip", loc=loc, need=need)
            if d_bot > loc - 1.2:
                pl.refuse("PROFILE_LOC", d_bot=d_bot, loc=loc, tool=prof["id"])
        # заготовка: контур снаружи детали, фрезе нужен запас 2*r с каждой стороны
        x0, y0, x1, y1 = design.outline.bbox()
        margin = 2.0 * prof["dia"] / 2.0
        need_x, need_y = (x1 - x0) + 2 * margin, (y1 - y0) + 2 * margin
        if need_x > blank.size_x + 1e-6 or need_y > blank.size_y + 1e-6:
            pl.refuse("BLANK_FIT", need=need_x, need_y=need_y, margin=margin, bx=blank.size_x, by=blank.size_y)
    if blank.size_x > cfg.field[0] or blank.size_y > cfg.field[1] or blank.size_x > float(lib.machine.get("max_blank", 1e9)):
        pl.refuse("BLANK_FIELD", bx=blank.size_x, by=blank.size_y, fx=cfg.field[0], fy=cfg.field[1])

    # --- жёлоб ---------------------------------------------------------------------
    groove_tool = None
    if design.grooves:
        rr = design.grooves[0].tool_corner_r
        cands = [t for t in lib.tools_for("groove", "ball") if abs(float(t.get("corner_r", 0)) - rr) <= 0.1]
        if "groove" in forced:
            cands = [forced["groove"]]
        if not cands:
            near = M.nearest(lib.tools_for("groove"), "corner_r", rr)
            pl.refuse("GROOVE_TOOL", fid=design.grooves[0].id, r=rr,
                      nearest=(i18n.t("selection.nearest.closest", pl.lang,
                                      tool=M.tool_short(near)) if near else ""))
        else:
            groove_tool = cands[0]
            pick("groove", groove_tool)
            pl.reasons["groove"] = i18n.t("selection.reason.groove", pl.lang, r=rr)
            for gv in design.grooves:
                if gv.depth > float(groove_tool["loc"]):
                    pl.refuse("GROOVE_DEPTH", fid=gv.id, depth=gv.depth, tool=groove_tool["id"], loc=float(groove_tool["loc"]))

    # --- скругление верхних кромок (roundover) ----------------------------------------
    ro_scope = options.get("roundover", "off")
    if ro_scope not in ("outer", "pockets", "holes", "all"):
        ro_scope = "off"
    roundover_tool = None
    if ro_scope != "off":
        roundover_tool = forced.get("roundover")
        if roundover_tool is None:
            cands = lib.tools_for("roundover")
            if not cands:
                pl.refuse("ROUNDOVER_NONE")
            else:
                roundover_tool = min(cands, key=lambda t: float(t.get("corner_r", 0)))
                pl.note("selection.note.roundover_auto", level="info", tool=roundover_tool["id"])
        if roundover_tool is not None:
            pick("roundover", roundover_tool)
            pl.reasons["roundover"] = i18n.t("selection.reason.roundover_forced", pl.lang)
            if float(roundover_tool.get("doc", 0.0)) <= 0:
                pl.refuse("ROUNDOVER_DEPTH", tool=roundover_tool["id"])
    pl.roundover_scope = ro_scope

    # --- раскладка копий на заготовке ------------------------------------------------
    if offsets is not None:
        pl.layout = {"count": len(offsets), "offsets": list(offsets)}
    elif prof is not None:
        try:
            count = int(options.get("count") or 1)
        except (TypeError, ValueError):
            count = 1
        count = max(1, count)
        try:
            gap = float(options.get("gap") or 0.0) or float(prof["dia"])
        except (TypeError, ValueError):
            gap = float(prof["dia"])
        pl.layout = nest.compute(design, count, blank, gap)
        if count > pl.layout["max"]:
            pl.refuse("COUNT_FIT", count=count, max=pl.layout["max"],
                      w=pl.layout["part_w"], h=pl.layout["part_h"], gap=gap,
                      bx=blank.size_x, by=blank.size_y)
        elif count > 1:
            pl.note("selection.count_ok", level="info", count=count, max=pl.layout["max"])

    # --- зоны запрета (прижимы) ------------------------------------------------------
    raw_ko = options.get("keepouts") or []
    if raw_ko:
        _plan_keepouts(pl, raw_ko, prof, roundover_tool, options.get("keepout_profile") == "bridge")

    # --- надписи V-фрезой ------------------------------------------------------------
    engrave_tool = None
    if design.engravings:
        engrave_tool = forced.get("engrave") or max(lib.tools_for("engrave", "vee"), key=lambda t: t["loc"], default=None)
        if engrave_tool is None:
            pl.refuse("ENGRAVE_NONE")
        else:
            pick("engrave", engrave_tool)
            pl.reasons["engrave"] = i18n.t("selection.reason.engrave", pl.lang, angle=float(engrave_tool["angle"]))
            if not pl.refusals:
                _plan_engravings(pl, engrave_tool, 1.0 + (roundover_tool["dia"] / 2.0 if roundover_tool else 0.0),
                                 forced.get("clear"))

    if pl.refusals or not pocket_bits:
        return pl

    # --- список операций -------------------------------------------------------------
    if flatten:
        pl.ops.append(OpSpec("flatten", "00_flatten_top.nc", "surface",
                             i18n.t("selection.op_title.flatten", pl.lang, mm=pl.flatten_total)))
    if design.pockets:
        pl.ops.append(OpSpec("rough", "01_rough_%s.nc" % rough_tool["id"], "rough",
                             i18n.t("selection.op_title.rough", pl.lang, n=len(pl.cam_pockets), name=rough_tool["name"])))
        pl.ops.append(OpSpec("finish", "02_finish_%s.nc" % finish_tool["id"], "finish",
                             i18n.t("selection.op_title.finish", pl.lang, name=finish_tool["name"])))
    if "rest" in pl.tools:
        pl.ops.append(OpSpec("rest", "02r_rest_%s.nc" % pl.tools["rest"]["id"], "rest",
                             i18n.t("selection.op_title.rest", pl.lang, name=pl.tools["rest"]["name"])))
    if any(f.lines for floors in pl.floors.values() for f in floors):
        pl.ops.append(OpSpec("clear", "02u_clear_%s.nc" % pl.tools["clear"]["id"], "clear",
                             i18n.t("selection.op_title.clear", pl.lang, name=pl.tools["clear"]["name"])))
    if pl.engravings:
        pl.ops.append(OpSpec("engrave", "02v_engrave_%s.nc" % engrave_tool["id"], "engrave",
                             i18n.t("selection.op_title.engrave", pl.lang, name=engrave_tool["name"])))
    if pl.profile["mode"] == "full":
        pl.ops.append(OpSpec("profile", "03_profile_full.nc", "profile",
                             i18n.t("selection.op_title.profile_full", pl.lang),
                             depth=pl.profile["need"], tab_z=pl.profile["tab_z"], side="top"))
    else:
        pl.ops.append(OpSpec("profile", "03a_profile_top.nc", "profile",
                             i18n.t("selection.op_title.profile_top", pl.lang, depth=pl.profile["d_top"]),
                             depth=pl.profile["d_top"], tab_z=None, side="top"))
        pl.ops.append(OpSpec("profile", "03b_profile_bottom_FLIP.nc", "profile",
                             i18n.t("selection.op_title.profile_bottom", pl.lang, depth=pl.profile["d_bot"]),
                             depth=pl.profile["d_bot"], tab_z=pl.profile["tab_z_bot"], side="bottom"))
    if groove_tool is not None:
        pl.ops.append(OpSpec("groove", "05_groove_%s.nc" % groove_tool["id"], "groove",
                             i18n.t("selection.op_title.groove", pl.lang, name=groove_tool["name"])))
    if roundover_tool is not None:
        pl.ops.append(OpSpec("roundover", "04_roundover_%s.nc" % roundover_tool["id"], "roundover",
                             i18n.t("selection.op_title.roundover", pl.lang, name=roundover_tool["name"]),
                             depth=float(roundover_tool.get("doc", 0.0))))
    for k, plug in enumerate(pl.inlays):
        mill = pl.tools["plug"]
        pl.ops.append(OpSpec("inlay_clear", "%d0_plug_clear_%s.nc" % (plug.n, mill["id"]), "plug",
                             i18n.t("selection.op_title.plug_clear", pl.lang, n=plug.n, name=mill["name"]), side=plug.side, inlay=k))
        pl.ops.append(OpSpec("inlay_vcarve", "%d1_plug_vcarve_%s.nc" % (plug.n, engrave_tool["id"]), "engrave",
                             i18n.t("selection.op_title.plug_vcarve", pl.lang, n=plug.n, name=engrave_tool["name"]),
                             side=plug.side, inlay=k))
    if pl.programs == "single":
        _join_programs(pl)
    return pl
