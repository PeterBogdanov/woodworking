# -*- coding: utf-8 -*-
"""Операции: черновая выборка, чистовая, контур, торцовка, жёлоб.

Перенос op_* / cut_* / link_move из board_v3/generate_board.py. Изменения:
* параметры станка приходят объектом CamSettings, инструмент - словарём записи
  из библиотеки; глобальных переменных нет;
* контур (profile) идёт по ЛЮБОМУ замкнутому пути центра фрезы; табы расставлены
  по длине пути (для окружности это те же места, что и по углу);
* шапка и хвост файла пишутся постпроцессором (post.redline), здесь - только тело.
Все формулы врезания, связок и растра - без изменений.
"""

import math

from .. import i18n
from . import adaptive
from ..geometry.polyline import arc_points, circle_points, densify, dist_to_poly, point_inside
from .tabs import arc_positions, tab_distances, tab_marks, with_marks

DROP_GAP = 1.0      # быстрый спуск в выбранном месте не доходит до дна прошлого уровня, мм


def link_move(pk, cur, p_next, Rt):
    """Безопасная связка конца дуги со следующей. None -> отвод."""
    if cur is None:
        return None
    x0, y0 = cur[0]
    x1, y1 = p_next
    L = math.hypot(x1 - x0, y1 - y0)
    n = max(2, int(L / 1.2))
    for i in range(n + 1):        # проверяем ВЕСЬ отрезок связки, а не только его конец
        p = (x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n)
        if not pk.inside(p) or pk.dist_fast(p) < Rt - 0.05:
            return None
    return [p_next]


def cut_contour(g, pk, z, tool, Rt, cfg, lang=None):
    """Обход стенки на расстоянии Rt: только там, где фреза реально помещается."""
    runs, nbad = pk.contour_runs(Rt)
    g.c("(   " + i18n.t("gcode.contour_pass", lang, count=len(runs), rt=Rt,
                        runs=len(runs), nbad=nbad) + " )")
    fc = tool.get('feed_contour', tool['feed'])
    for run in runs:
        nramp = max(2, min(int(len(run) * 0.08), len(run) - 1))
        closed = run[0] == run[-1]
        # хвост = добор участка врезания на полной глубине. Замкнутый проход: вперёд по
        # следующим точкам. Открытый: в board_v3 инструмент шёл с конца прохода ПРЯМО к
        # началу участка врезания одним рабочим ходом через карман - у зубчатых контуров
        # (STL) этот ход резал стенки. Теперь: подъём на z_link, рапид к точке, где рампа
        # уже вышла на глубину, врезание в готовый паз и добор участка рампы назад.
        path = run + (run[1:nramp + 1] if closed else [])
        g.go(z=cfg.z_retract, move='G0')
        g.go(x=path[0][0], y=path[0][1], move='G0')
        for i, (x, y) in enumerate(path[1:]):
            if i < nramp:
                g.go(x=x, y=y, z=cfg.z_link + (-z - cfg.z_link) * (i + 1) / nramp, f=tool['ramp'])
            else:
                g.go(x=x, y=y, f=fc)
        if not closed:
            g.go(z=cfg.z_link, move='G0')
            g.go(x=run[nramp][0], y=run[nramp][1], move='G0')
            g.go(z=-z, f=tool['plunge'])
            for (x, y) in reversed(run[:nramp]):
                g.go(x=x, y=y, f=fc)
        g.go(z=cfg.z_retract, move='G0')


def drop(g, z, tool, cleared=0.0):
    """Спуск до глубины z. До cleared (дно, уже выбранное здесь прошлым уровнем) - быстрым ходом,
    не доходя DROP_GAP, дальше на подаче врезания."""
    if cleared > DROP_GAP:
        g.go(z=DROP_GAP - cleared, move='G0')
    g.go(z=-z, f=tool['plunge'])


def cut_raster(g, pk, raster, z, tool, allow, sag, Rt, cfg, cleared=0.0):
    """Растр дна на глубине -z со связками: дуги (polar) или строки (linear).

    cleared - глубина, до которой вся область центров уже выбрана прошлым уровнем."""
    if getattr(raster, 'kind', 'polar') == 'linear':
        return cut_raster_linear(g, pk, raster.rows, z, tool, sag, Rt, cfg, cleared)
    arcs = raster.rows if hasattr(raster, 'rows') else raster
    cur = None
    for k, (rho, ivs) in enumerate(arcs):
        fwd = (k % 2 == 0)
        seq = ivs if fwd else list(reversed(ivs))
        for (t0, t1, tag0, tag1) in seq:
            if not fwd:
                t0, t1, tag0, tag1 = t1, t0, tag1, tag0
            if abs(t1 - t0) * rho < 0.8:
                continue
            p0 = (rho * math.cos(t0), rho * math.sin(t0))
            p1 = (rho * math.cos(t1), rho * math.sin(t1))
            pts = arc_points((0.0, 0.0), rho, t0, t1, sag)
            if cur is None:
                g.go(z=cfg.z_retract, move='G0')
                g.go(x=p0[0], y=p0[1], move='G0')
                nramp = 1
                acc = 0.0
                for i in range(1, len(pts)):
                    acc += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
                    nramp = i
                    if acc >= cfg.ramp_len:
                        break
                for i in range(1, len(pts)):
                    zz = -z * min(1.0, i / float(nramp))
                    g.go(x=pts[i][0], y=pts[i][1], z=zz, f=tool['ramp'] if i <= nramp else tool['feed'])
            else:
                link = link_move(pk, cur, p0, Rt)
                if link is None:
                    g.go(z=cfg.z_link, move='G0')
                    g.go(x=p0[0], y=p0[1], move='G0')
                    drop(g, z, tool, cleared)
                else:
                    for (x, y) in link:
                        g.go(x=x, y=y, f=tool['ramp'])
                    g.go(z=-z, f=tool['plunge'])
                for p in pts[1:]:
                    g.go(x=p[0], y=p[1], f=tool['feed'])
            cur = (p1, tag1)
    if cur is not None:
        g.go(z=cfg.z_retract, move='G0')


def cut_raster_linear(g, pk, rows, z, tool, sag, Rt, cfg, cleared=0.0):
    """Строки вдоль X змейкой; связка между отрезками - как у дуг (весь отрезок связки
    проверяется на зазор), иначе подъём на z_link и врезание; первый вход - рампой
    вдоль отрезка на длине ramp_len."""
    cur = None
    for k, (y, segs) in enumerate(rows):
        fwd = (k % 2 == 0)
        seq = segs if fwd else list(reversed(segs))
        for (x0, x1) in seq:
            if not fwd:
                x0, x1 = x1, x0
            if abs(x1 - x0) < 0.8:
                continue
            p0, p1 = (x0, y), (x1, y)
            if cur is None:
                g.go(z=cfg.z_retract, move='G0')
                g.go(x=p0[0], y=p0[1], move='G0')
                L = abs(x1 - x0)
                ramp = min(L, cfg.ramp_len)
                n = max(2, int(math.ceil(ramp / 1.0)))
                for i in range(1, n + 1):
                    xx = x0 + (x1 - x0) * (ramp / L) * i / n
                    g.go(x=xx, y=y, z=-z * i / n, f=tool['ramp'])
                if ramp < L - 1e-9:
                    g.go(x=x1, y=y, f=tool['feed'])
            else:
                link = link_move(pk, cur, p0, Rt)
                if link is None:
                    g.go(z=cfg.z_link, move='G0')
                    g.go(x=p0[0], y=p0[1], move='G0')
                    drop(g, z, tool, cleared)
                else:
                    for (lx, ly) in link:
                        g.go(x=lx, y=ly, f=tool['ramp'])
                    g.go(z=-z, f=tool['plunge'])
                g.go(x=p1[0], y=p1[1], f=tool['feed'])
            cur = (p1, 'bnd')
    if cur is not None:
        g.go(z=cfg.z_retract, move='G0')


def rough_levels(target, doc):
    nlev = max(1, int(math.ceil(target / doc)))
    return [target * i / nlev for i in range(1, nlev + 1)]


def fillet_offset(h, rc):
    """Отступ контура кармана внутрь на высоте h над чистовым дном в зоне скругления
    дно/стенка радиуса rc (след чашечной фрезы): rc - sqrt(rc^2 - (rc - h)^2)."""
    if rc <= 0.0 or h >= rc:
        return 0.0
    if h <= 0.0:
        return rc
    return rc - math.sqrt(max(0.0, rc * rc - (rc - h) ** 2))


def op_rough(g, pockets, tool, cfg, lang=None, roughing="raster"):
    """Черновая: припуск cfg.wall_allow на стенки и cfg.floor_allow на дно.
    pockets - список (карман, глубина, радиус скругления дна).

    В зоне скругления дно/стенка контур на уровне z отступает от стенки ещё на
    fillet_offset(depth - z): прямая фреза иначе срезает материал, из которого
    чашечная фреза формирует радиус (контроль по карте высот показывал зарез до
    3 мм вдоль каждой стенки). Уровень режет полосу стенки от z - doc до z; на
    глубине z сечение замысла самое узкое, поэтому отступ уровня безопасен для
    всей полосы. Возвращает {fid: [(z, F_extra)]}."""
    g.c("( " + i18n.t("gcode.rough_allow", lang, wall=cfg.wall_allow, floor=cfg.floor_allow) + " )")
    g.c()
    all_levels = {}
    for pk, depth, rc in pockets:
        target = depth - cfg.floor_allow
        levels = rough_levels(target, tool['doc'])
        lev = [(z, fillet_offset(depth - z, rc)) for z in levels]
        all_levels[pk.fid] = lev
        g.c("(" + i18n.t("gcode.pocket_header", lang, fid=pk.fid, axis=math.degrees(pk.mid),
                          levels=" ".join("%.3f/%.2f" % (z, F) for z, F in lev)) + ")")
        z_prev = 0.0
        for z, F in lev:
            if roughing == "adaptive":
                # стенку обходим последней: там остаётся полоска тоньше шага фронта
                Rt, n = adaptive.cut(g, pk, z, z_prev, tool, cfg.wall_allow, F, cfg)
                g.c("(   " + i18n.t("gcode.adaptive_level", lang, z=z, n=n, rt=Rt) + " )")
                cut_contour(g, pk, z, tool, Rt, cfg, lang)
                g.c()
                z_prev = z
                continue
            ras = pk.plan_raster(tool['dia'] / 2.0, cfg.wall_allow, tool['stepover'], F_extra=F)
            g.c("(   " + i18n.t("gcode.rough_level", lang, count=len(ras.rows), z=z,
                                kind=ras.kind, rows=len(ras.rows), rt=ras.Rt) + " )")
            cut_contour(g, pk, z, tool, ras.Rt, cfg, lang)
            # отступ уровня с глубиной только растёт: над этим уровнем всё выбрано до z_prev
            cut_raster(g, pk, ras, z, tool, cfg.wall_allow, cfg.sag_rough, ras.Rt, cfg, cleared=z_prev)
            z_prev = z
            g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")
    return all_levels


def op_finish(g, pockets, tool, cfg, lang=None):
    """Чистовая: дно растром, затем стенки обходом — финальный проход вдоль борта
    снимает следы перпендикулярного входа/выхода растра. Один проход по Z на всю глубину.
    pockets - список (карман, глубина). -> {fid: перемещения} для доработки углов."""
    r = tool['dia'] / 2.0
    done = {}
    g.c("( " + i18n.t("gcode.finish_order", lang) + " )")
    g.c("( " + i18n.t("gcode.finish_single_pass", lang) + " )")
    g.c()
    for pk, z in pockets:
        start = len(g.moves)
        ras = pk.plan_raster(r, 0.0, tool["stepover"], F_extra=0.0)
        g.c("(" + i18n.t("gcode.finish_floor", lang, count=len(ras.rows), kind=ras.kind,
                          rows=len(ras.rows), step=tool['stepover']) + ")")
        cut_raster(g, pk, ras, z, tool, 0.0, cfg.sag_finish, ras.Rt, cfg)
        g.c("(" + i18n.t("gcode.finish_wall", lang, fid=pk.fid, axis=math.degrees(pk.mid)) + ")")
        cut_contour(g, pk, z, tool, r, cfg, lang)
        done[pk.fid] = g.moves[start:]
        g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")
    return done


def op_rest(g, rests, big, tool, cfg, lang=None):
    """Углы карманов мелкой фрезой: rests = [cam.rest.Rest], big - фреза, после которой они остались.

    -> {fid: перемещения} для проверки."""
    from . import clear
    done = {}
    for rest in rests:
        start = len(g.moves)
        n = max([len(levels) for levels in rest.groups] or [0])
        g.c("( " + i18n.t("gcode.rest", lang, fid=rest.fid, dia=big["dia"], n=n) + " )")
        for levels in rest.groups:
            clear.cut_levels(g, levels, 0.0, tool, cfg)
        done[rest.fid] = g.moves[start:]
        g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")
    return done


def in_zone(p, ring, clearance):
    """Точка p внутри кольца ring или ближе clearance к нему."""
    return point_inside(p, ring) or dist_to_poly(p, ring) < clearance


def free_runs(path, rings, clearance):
    """Замкнутый частый путь -> куски [индексы], где центр фрезы не ближе clearance к зонам.

    Если зоны путь не задевают - None (контур режется целиком)."""
    bad = [any(in_zone(p, r, clearance) for r in rings) for p in path]
    if not any(bad):
        return None
    n = len(path)
    start = bad.index(True)
    runs, cur = [], []
    for k in range(n):
        i = (start + k) % n
        if not bad[i]:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def _profile_z(zt, tab_top, d, cfg):
    """Глубина точки контура на уровне zt: d - расстояние по пути до центра таба."""
    half = cfg.tab_len / 2.0
    if tab_top is None or zt <= tab_top or d >= half + cfg.tab_ramp:
        return -zt
    if d <= half:
        return -tab_top
    return -(tab_top + (zt - tab_top) * (d - half) / cfg.tab_ramp)


def _profile_bridged(g, path, runs, dists, levels, tab_z, tool, cfg):
    """Контур кусками: над прижимами фреза идёт на z_retract, материал под ними остаётся."""
    for zt in levels:
        for run in runs:
            z = [_profile_z(zt, tab_z, dists[i], cfg) for i in run]
            g.go(z=cfg.z_retract, move='G0')
            g.go(x=path[run[0]][0], y=path[run[0]][1], move='G0')
            g.go(z=cfg.z_link, move='G0')
            g.go(z=z[0], f=tool['plunge'])
            for i, zc in zip(run[1:], z[1:]):
                g.go(x=path[i][0], y=path[i][1], z=zc, f=tool['feed'])
        g.go(z=cfg.z_retract, move='G0')
        g.c()


def op_profile(g, path, depth, tab_z, tool, cfg, lang=None, keepouts=None):
    """Контур по замкнутому пути центра фрезы (path - без повтора первой точки).
    tab_z = глубина от текущего Z0, на которой рез стоит над табом (None -> табов нет).
    keepouts = [(кольцо в координатах станка, зазор до центра фрезы)] - прижимы на линии контура."""
    runs = None
    if keepouts:
        dense = densify(path)
        local = [[(x - g.ox, y - g.oy) for (x, y) in ring] for ring, _ in keepouts]
        runs = free_runs(dense, local, max(c for _, c in keepouts))
        if runs is not None:
            path = dense
    g.c("( " + i18n.t("gcode.profile_depth", lang, depth=depth) + " )")
    if tab_z is not None:
        g.c("( " + i18n.t("gcode.profile_tabs", lang, count=cfg.tabs, tabs=cfg.tabs,
                          tab_len=cfg.tab_len, tab_z=tab_z) + " )")
    else:
        g.c("( " + i18n.t("gcode.profile_no_tabs", lang) + " )")
    g.c()
    nlev = max(1, int(math.ceil(depth / tool['doc'])))
    levels = [depth * i / nlev for i in range(1, nlev + 1)]
    use_tabs = tab_z is not None
    L = arc_positions(path)[1]
    ramp = min(max(0.05 * L, cfg.ramp_len), 0.5 * L)
    if runs is None:
        # глубина задаётся только в точках пути, поэтому у прямых сторон нужны точки на концах табов и рампы
        path = with_marks(path, [ramp] + (tab_marks(L, cfg.tabs, cfg.tab_len, cfg.tab_ramp) if use_tabs else []))
    dists, L = tab_distances(path, cfg.tabs)
    g.c("( " + i18n.t("gcode.profile_levels", lang, levels=" ".join("%.2f" % z for z in levels),
                      length=L) + " )")
    if runs is not None:
        g.c("( " + i18n.t("gcode.profile_bridges", lang, n=len(runs)) + " )")
        _profile_bridged(g, path, runs, dists, levels, tab_z, tool, cfg)
    else:
        s = arc_positions(path)[0]
        g.go(x=path[0][0], y=path[0][1], move='G0')
        g.go(z=cfg.z_link, move='G0')
        g.go(z=0.0, f=tool['plunge'])
        for zt in levels:
            z0 = g.z                         # рампа с глубины предыдущего уровня: съём нигде не больше одного уровня
            for i, (x, y) in enumerate(path):
                zc = _profile_z(zt, tab_z, dists[i], cfg)
                if s[i] < ramp - 1e-6:
                    zc = max(zc, z0 + (-zt - z0) * s[i] / ramp)
                g.go(x=x, y=y, z=zc, f=tool['ramp'] if s[i] <= ramp + 1e-6 else tool['feed'])
            g.go(x=path[0][0], y=path[0][1], z=_profile_z(zt, tab_z, dists[0], cfg), f=tool['feed'])
            g.c()
        # под рампой последнего уровня остался клин - второй проход по этому участку
        for i in range(1, len(path)):
            if s[i] > ramp + 1e-6:
                break
            g.go(x=path[i][0], y=path[i][1], z=_profile_z(levels[-1], tab_z, dists[i], cfg), f=tool['feed'])
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")
    return levels


def op_flatten(g, tool, blank_x, blank_y, total, cfg, lang=None):
    """Торцовка верха змейкой; перешагивание на рабочей подаче, не G0 в материале."""
    g.c("( " + i18n.t("gcode.flatten_doc", lang, doc=tool['doc'], step=tool['stepover']) + " )")
    g.c()
    nlev = max(1, int(math.ceil(total / tool['doc']))) if total > 1e-9 else 0
    g.c("( " + i18n.t("gcode.flatten_passes", lang, count=nlev, total=total, passes=nlev) + " )")
    if nlev == 0:
        g.c("( " + i18n.t("gcode.flatten_nothing", lang) + " )")
    half = blank_x / 2.0 - tool['dia'] / 2.0
    half_y = blank_y / 2.0 - tool['dia'] / 2.0
    g.go(z=cfg.z_retract, move='G0')
    for lev in range(1, nlev + 1):
        z = -total * lev / nlev
        g.c("( " + i18n.t("gcode.flatten_level", lang, lev=lev, n=nlev, z=z) + " )")
        y = half_y
        fwd = True
        first = True
        while y >= -half_y - 1e-9:
            x0 = -half if fwd else half
            x1 = half if fwd else -half
            if first:
                g.go(z=cfg.z_retract, move='G0')
                g.go(x=x0, y=y, move='G0')
                g.go(z=cfg.z_link, move='G0')
                g.go(z=z, f=tool['plunge'])
                first = False
            else:
                g.go(y=y, f=tool['feed'])  # перешагивание на рабочей подаче, НЕ G0 в материале
            g.go(x=x1, y=y, f=tool['feed'])
            fwd = not fwd
            y -= tool['stepover']
        g.go(z=cfg.z_retract, move='G0')
    g.c("G0 Z" + _f(cfg.z_retract + 5.0))
    g.c("M05")
    g.c("M30")


def op_engrave(g, engravings, tool, cfg, lang=None):
    """Надписи V-фрезой: engravings = [(design.Engraving, глубина основания, [ветви по буквам])].

    -> [перемещения надписи] для проверки."""
    from . import vcarve
    done = []
    for e, base, letters in engravings:
        depth = max(vcarve.max_radius(c) for c in letters) / vcarve.half_tan(tool)
        g.c("( " + i18n.t("gcode.engrave", lang, text=" / ".join(e.text.split("\n")), base=base, depth=depth) + " )")
        start = len(g.moves)
        order = sorted(range(len(letters)), key=lambda i: letters[i][0][0][0])     # слева направо
        for i in order:
            vcarve.cut_region(g, letters[i], base, tool, cfg)
        done.append(g.moves[start:])
        g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")
    return done


def op_clear(g, engravings, floors, tool, cfg, lang=None):
    """Плоское дно гравировок концевой фрезой; floors = {номер надписи: [cam.vcarve.Floor]}.

    -> {номер надписи: перемещения} для проверки."""
    from . import clear
    done = {}
    for i, (e, base, _) in enumerate(engravings):
        floors_i = [f for f in floors.get(i, ()) if f.lines]
        if not floors_i:
            continue
        g.c("( " + i18n.t("gcode.clear", lang, text=" / ".join(e.text.split("\n")), base=base, depth=e.depth) + " )")
        start = len(g.moves)
        for f in floors_i:
            clear.cut(g, f.lines, [base + z for z in rough_levels(e.depth, tool["doc"])], base, f.allowed, tool, cfg)
        done[i] = g.moves[start:]
        g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")
    return done


def op_plug(g, plug, kind, tool, cfg, lang=None):
    """Вставка инкрустации: сначала концевая фреза снимает всё вокруг, затем V-фреза режет край."""
    from . import inlay
    g.c("( " + i18n.t("gcode.plug", lang, n=plug.n, text=" / ".join(plug.text.split("\n")), seat=plug.seat, depth=plug.depth) + " )")
    if kind == "inlay_clear":
        inlay.cut_clear(g, plug, tool, cfg)
    else:
        inlay.cut_vee(g, plug, tool, cfg)
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")


def op_groove(g, tool, path, depth, cfg, lang=None):
    """Жёлоб по замкнутому пути (окружность на бортике) шаровой фрезой, 3 витка вниз."""
    g.c("( " + i18n.t("gcode.groove_depth", lang, depth=depth) + " )")
    g.c()
    g.go(x=path[0][0], y=path[0][1], move='G0')
    for zi in range(1, 4):
        zt = -depth * zi / 3.0
        if zi == 1:
            g.go(z=zt, f=tool['ramp'])
            for (x, y) in path[1:]:
                g.go(x=x, y=y, f=tool['feed'])
        else:
            for (x, y) in path:
                g.go(x=x, y=y, z=zt, f=tool['feed'])
        g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")


def op_roundover(g, edges, depth, tool, cfg, lang=None):
    """Скругление верхних кромок pointed-tip roundover-фрезой.

    Ось фрезы идёт ПРЯМО по кромке (без офсета по XY), остриё на Z=-depth.
    edges - список замкнутых путей (наружный контур + кольца карманов)."""
    g.c("( " + i18n.t("gcode.roundover_depth", lang, depth=depth) + " )")
    g.c()
    for ring in edges:
        if not ring:
            continue
        pts = list(ring)
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        nramp = max(3, min(int(len(pts) * 0.08), len(pts) - 1))
        path = pts + pts[1:nramp + 1]
        g.go(z=cfg.z_retract, move='G0')
        g.go(x=path[0][0], y=path[0][1], move='G0')
        for i, (x, y) in enumerate(path[1:]):
            if i < nramp:
                g.go(x=x, y=y, z=cfg.z_link + (-depth - cfg.z_link) * (i + 1) / nramp, f=tool['ramp'])
            else:
                g.go(x=x, y=y, f=tool['feed'])
        g.go(z=cfg.z_retract, move='G0')
        g.c()
    g.c("G0 Z" + _f(cfg.z_retract + 8.0))
    g.c("M05")
    g.c("M30")


def _f(v):
    from .gcode import fnum
    return fnum(v)


def circle_path(r, sag):
    return circle_points((0.0, 0.0), r, sag)
