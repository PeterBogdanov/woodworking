# -*- coding: utf-8 -*-
"""Прогон: дизайн + план -> траектории, проверки, файлы .nc, отчёт, каталог out/<job>/<stamp>/.

Прогон - чистая функция своих входов: никакого состояния на уровне модуля.
"""

import json
import math
import os
import re
import shutil
import time

from .. import VERSION, full_version, i18n, paths
from ..cam import adaptive, inlay, motion, ops, vcarve
from ..cam import rest as restcam
from ..cam.gcode import GCode
from ..geometry.polyline import circle_points
from ..geometry.offset import offset_outward
from ..library.store import localized
from ..post import redline
from ..verify import lint, analytic
from ..verify.report import Report
from ..preview.topview import topview_svg, preview_paths
from ..design import io as design_io
from .jobsheet import job_sheet
from .package import zip_run


REST_TOL = 0.05          # заход мелкой фрезы за контур кармана, мм
ENGRAVE_TOL = 0.05       # выход V-фрезы за контур буквы, мм
ENGRAVE_LEFT = 0.01      # доля площади букв, до которой фреза не дошла


class RunResult(object):
    def __init__(self):
        self.ok = False
        self.verdict = ""
        self.report = ""
        self.files = []          # dict(name, size, minutes, url)
        self.dir = None
        self.stamp = None
        self.messages = []
        self.heightmap = None


def profile_path(design, r, sag):
    """Путь центра контурной фрезы: СНАРУЖИ контура на расстоянии r.

    Дуги линеаризуются вписанным многоугольником, чьи хорды лежат на sag ближе к
    детали, чем сама дуга; поэтому радиус берётся r + sag - тогда хорды не заходят
    внутрь линии контура, а деталь получается больше замысла не более чем на sag."""
    if design.outline.kind == 'circle':
        return circle_points((0.0, 0.0), design.outline.dia / 2.0 + r + sag, sag)
    return offset_outward(design.outline.region.outer, r + sag, sag)


def machine_offset(blank):
    if blank.origin == 'corner':
        return (blank.size_x / 2.0, blank.size_y / 2.0)
    return (0.0, 0.0)


class Cut(object):
    """Операции одного дизайна: G-code и то, что нужно проверкам."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def cut_operations(design, plan, off, lang=None):
    """Траектории всех операций плана -> Cut. off - центр детали на станке."""
    cfg, blank = plan.cfg, design.blank
    pockets = [pk for pk, dp in plan.cam_pockets]
    depths = {pk.fid: dp.depth for pk, dp in plan.cam_pockets}
    fillets = {pk.fid: dp.floor_fillet_r for pk, dp in plan.cam_pockets}

    # ---------------------------------------------------------------- траектории ---
    files = []                       # (fn, GCode, tool, title, side)
    g_rough = g_fin = None
    engrave_moves = None             # первая копия: [перемещения V-фрезы] по надписям
    fin_moves, rests, rest_moves = {}, [], {}    # первая копия: чистовая по карманам, доработка углов
    clear_moves = {}                 # первая копия: номер надписи -> перемещения концевой фрезы
    prof_paths = []                  # (side, path, r)
    offsets = [(0.0, 0.0)]
    if plan.layout and plan.layout.get("offsets"):
        offsets = plan.layout["offsets"]
    marks = (plan.layout or {}).get("marks")     # лист из разных деталей: строка перед каждой копией
    plugs = {p.side: p for p in plan.inlays}
    plug_moves = {p.side: [] for p in plan.inlays}
    for op in plan.ops:
        tool = plan.tools[op.role]
        g = GCode(off)
        side = op.extra.get("side", "top")
        if side in plugs:                # вставка режется из своей заготовки
            g = GCode(machine_offset(plugs[side].blank))
            ops.op_plug(g, plugs[side], op.kind, tool, cfg, lang=lang)
            plug_moves[side].append((g.moves, tool))
            files.append((op.filename, g, tool, op.title, side))
            continue
        if op.kind == "flatten":
            ops.op_flatten(g, tool, blank.size_x, blank.size_y, plan.flatten_total, cfg, lang=lang)
        else:
            # копии одинаковые: геометрия считается один раз, меняется только смещение
            for k, (dx, dy) in enumerate(offsets):
                if k:
                    # предыдущая копия закончилась M05 M30: конец программы убираем,
                    # шпиндель включаем снова с паузой на разгон
                    if g.L and g.L[-1] == "M30":
                        g.L.pop()
                    for line in redline.spindle_start(tool["rpm"], lang):
                        g.c(line)
                g.ox, g.oy = off[0] + dx, off[1] + (dy if side == "top" else -dy)
                if marks:
                    g.c(marks[k])
                if op.kind == "rough":
                    ops.op_rough(g, [(pk, depths[pk.fid], fillets[pk.fid]) for pk in pockets], tool, cfg, lang=lang,
                                 roughing=plan.roughing)
                elif op.kind == "finish":
                    moves = ops.op_finish(g, [(pk, depths[pk.fid]) for pk in pockets], tool, cfg, lang=lang)
                    fin_moves = fin_moves or moves
                elif op.kind == "rest":
                    if not k:
                        rests = [restcam.prepare(pk.fid, pk.region, depths[pk.fid], fillets[pk.fid], fin_moves[pk.fid],
                                                 plan.tools["finish"], tool) for pk in pockets]
                        rests = [x for x in rests if x.groups]
                    moves = ops.op_rest(g, rests, plan.tools["finish"], tool, cfg, lang=lang)
                    rest_moves = rest_moves or moves
                elif op.kind == "profile":
                    d = design if side == "top" else design.mirrored_y()
                    path = profile_path(d, tool["dia"] / 2.0, cfg.sag_finish)
                    start = len(g.moves)
                    ops.op_profile(g, path, op.extra["depth"], op.extra["tab_z"], tool, cfg, lang=lang,
                                   keepouts=plan.bridges)
                    skip = [([(x - g.ox, y - g.oy) for x, y in ring], gap) for ring, gap in plan.bridges or ()]
                    prof_paths.append((side, path, tool["dia"] / 2.0, d, op.extra, g.moves[start:], skip))
                elif op.kind == "clear":
                    moves = ops.op_clear(g, plan.engravings, plan.floors, tool, cfg, lang=lang)
                    clear_moves = clear_moves or moves
                elif op.kind == "engrave":
                    moves = ops.op_engrave(g, plan.engravings, tool, cfg, lang=lang)
                    engrave_moves = engrave_moves or moves
                elif op.kind == "groove":
                    for gv in design.grooves:
                        ops.op_groove(g, tool, gv.centerline(cfg.sag_finish), gv.depth, cfg, lang=lang)
                elif op.kind == "roundover":
                    scope = getattr(plan, "roundover_scope", "all")
                    edges = []
                    if scope in ("outer", "all"):
                        edges.append(design.outline.ring(cfg.sag_finish))
                    if scope in ("pockets", "all"):
                        for pk in pockets:
                            edges.extend(pk.rings)
                    if scope in ("holes", "all"):
                        for h in design.holes:
                            edges.append(circle_points(h.center, h.dia / 2.0, cfg.sag_finish))
                    ops.op_roundover(g, edges, float(op.extra.get("depth", tool["doc"])), tool, cfg, lang=lang)
                else:
                    raise ValueError("неизвестная операция %r" % op.kind)
        if op.kind == "rough":
            g_rough = g
        elif op.kind == "finish":
            g_fin = g
        files.append((op.filename, g, tool, op.title, side))
    return Cut(pockets=pockets, depths=depths, fillets=fillets, files=files, rough=g_rough, finish=g_fin,
               profiles=prof_paths, rests=rests, rest_moves=rest_moves, clear_moves=clear_moves, engrave_moves=engrave_moves,
               plug_moves=plug_moves)


def describe(rep, design, plan, ctx, off=None, lang=None):
    """Строки отчёта о детали; off - центр детали на станке, без него (лист) нет строк о заготовке и материале."""
    blank = design.blank
    job_name = ctx.get("job")
    rep.line(i18n.t("report.product.shape", lang, shape=design.shape,
                    preset=design.source.get("preset") or "-") +
             (i18n.t("report.product.job", lang, job=job_name) if job_name else ""))
    if design.outline.kind == 'circle':
        rep.line(i18n.t("report.geometry.circle", lang, dia=design.outline.dia))
    else:
        x0, y0, x1, y1 = design.outline.bbox()
        rep.line(i18n.t("report.geometry.polygon", lang, w=x1 - x0, h=y1 - y0,
                        n=len(design.outline.region.outer)))
    if off is not None:
        zero = i18n.t("report.product.zero_corner" if blank.origin == 'corner' else "report.product.zero_center", lang)
        rep.line(i18n.t("report.product.blank", lang, x=blank.size_x, y=blank.size_y, z=blank.thick, zero=zero))
        rep.line(i18n.t("report.product.center", lang, x=off[0], y=off[1]))
        rep.line(i18n.t("report.product.thick", lang, t=design.thick))
        if plan.layout and plan.layout.get("count", 1) > 1:
            rep.line(i18n.t("report.product.count", lang, n=plan.layout["count"],
                            max=plan.layout["max"], gap=plan.layout["gap"]))
    if design.pockets:
        ds = sorted({p.depth for p in design.pockets})
        rep.line(i18n.t("report.product.pockets", lang, np=len(design.pockets), n=len(plan.cam_pockets),
                        depths="/".join("%.1f" % d for d in ds),
                        area=sum(p.area for p in design.pockets) / 100.0))
    if design.grooves:
        rep.line(i18n.t("report.product.grooves", lang, n=len(design.grooves), d=design.grooves[0].depth))
    if off is not None:
        rep.line(i18n.t("report.product.material", lang, material=ctx["material"],
                        scale=float(plan.material.get("feed_scale", 1.0))))
    prm = design.source.get("params") or {}
    if prm:
        rep.line(i18n.t("report.product.params", lang,
                        params=" ".join("%s=%s" % (k, v) for k, v in sorted(prm.items()))))

    raster_mode = i18n.t("report.raster.polar" if getattr(plan, "raster_strategy", "polar") == "polar"
                         else "report.raster.rows", lang)
    if plan.roughing == "adaptive":
        raster_mode = i18n.t("report.raster.adaptive", lang)
    rep.line(i18n.t("report.product.raster", lang, mode=raster_mode))


def check_part(rep, design, plan, cut, res, verify_heightmap=None, lang=None):
    """Разделы отчёта от выбора фрез до карты высот: все проверки одной детали."""
    cfg, files, prof_paths = plan.cfg, cut.files, cut.profiles
    pockets, depths, fillets, g_rough, g_fin = cut.pockets, cut.depths, cut.fillets, cut.rough, cut.finish
    rests, rest_moves, clear_moves, engrave_moves = cut.rests, cut.rest_moves, cut.clear_moves, cut.engrave_moves
    rep.section(i18n.t("report.section.tools", lang))
    for role in ("surface", "rough", "finish", "rest", "clear", "engrave", "plug", "profile", "groove", "roundover"):
        t = plan.tools.get(role)
        if t:
            corner = (" R%.2f" % t["corner_r"]) if t.get("corner_r") else ""
            rep.line(i18n.t("report.tools.line", lang, role=role, id=t["id"], dia=t["dia"],
                            corner=corner, rpm=t["rpm"], dial=t.get("dial", 0), feed=t["feed"]))
            rep.line("           %s" % plan.reasons.get(role, ""))
    for m in plan.notes:
        if m.level == "info" and m.code == "RPM":
            rep.line("  " + m.resolved(lang))

    rep.section(i18n.t("report.section.geometry", lang))
    wall = design.derived.get("wall_min")
    if isinstance(wall, (int, float)):
        rep.line(i18n.t("report.geometry.wall", lang, wall=wall, min=cfg.min_wall))
        if wall < cfg.min_wall - 1e-9:
            rep.fail(i18n.t("report.geometry.wall_fail", lang, wall=wall, min=cfg.min_wall))
    for m in plan.notes:
        if m.level != "info" or m.code not in ("RPM",):
            if m.code != "FINISH_LEFTOVER":
                rep.warn(m.resolved(lang))
    for pk in pockets:
        ang = analytic.sharpest_corner(pk)
        rep.line(i18n.t("report.geometry.pocket", lang, fid=pk.fid, axis=math.degrees(pk.mid),
                        area=pk.area / 100.0, rmin=pk.r_min, depth=depths[pk.fid], ang=ang))
        if ang < 60.0:
            # в чертеже и при доработке углов острый угол задуман, в остальных фигурах это брак контура
            sharp = rep.warn if "rest" in plan.tools or design.variant == "drawing" else rep.fail
            sharp(i18n.t("report.geometry.sharp", lang, fid=pk.fid, ang=ang))
        for h in pk.holes:
            rep.line(i18n.t("report.geometry.island", lang, n=len(h)))

    rep.section(i18n.t("report.section.clearance", lang))
    tr, tf = plan.tools.get("rough"), plan.tools.get("finish")
    if tr and plan.roughing == "adaptive" and g_rough is not None and pockets:
        need = tr['dia'] / 2.0 + cfg.wall_allow
        worst = adaptive.path_clearance(pockets, g_rough.segs)
        good = worst >= need - 0.05
        rep.line(i18n.t("report.clearance.adaptive", lang, worst=worst, need=need - 0.05,
                        status=("OK" if good else i18n.t("report.status.violation", lang))))
        if not good:
            rep.ok = False
    elif tr:
        r = tr['dia'] / 2.0
        for pk in pockets:
            levels = ops.rough_levels(depths[pk.fid] - cfg.floor_allow, tr['doc'])
            worst_margin, worst_txt = 1e9, ""
            for z in levels:
                F = ops.fillet_offset(depths[pk.fid] - z, fillets[pk.fid])
                ras = pk.plan_raster(r, cfg.wall_allow, tr['stepover'], F_extra=F)
                Rt = ras.Rt
                if not ras:
                    rep.warn(i18n.t("report.clearance.rough_empty", lang, fid=pk.fid, z=z, f=F))
                    continue
                worst = analytic.clearance_rough(pk, ras)
                if worst - Rt < worst_margin:
                    worst_margin, worst_txt = worst - Rt, i18n.t("report.clearance.rough_worst", lang,
                                                                 z=z, worst=worst, need=Rt - 0.05)
            good = worst_margin >= -0.05
            rep.line(i18n.t("report.clearance.rough", lang, fid=pk.fid, n=len(levels), worst=worst_txt,
                            status=("OK" if good else i18n.t("report.status.violation", lang))))
            if not good:
                rep.ok = False
    if tf:
        r = tf['dia'] / 2.0
        for pk in pockets:
            runs, nbad = pk.contour_runs(r)
            worst, npts = analytic.clearance_finish(pk, runs)
            good = worst >= r - 0.25
            rep.line(i18n.t("report.clearance.finish", lang, fid=pk.fid, n=len(runs), worst=worst,
                            need=r - 0.25, status=("OK" if good else i18n.t("report.status.wall_cut", lang))))
            rep.line(i18n.t("report.clearance.finish_leftover", lang, tool=tf['id'], n=nbad,
                            total=nbad + npts, allow=cfg.wall_allow))
            if not good:
                rep.ok = False
    for side, path, r, d, extra, moves, skip in prof_paths:
        ring = d.outline.ring(cfg.sag_finish)
        worst, inside = analytic.profile_clearance(path, ring, r)
        good = worst >= r - 0.05 and inside == 0
        side_label = i18n.t("report.side.top" if side == "top" else "report.side.bottom", lang)
        rep.line(i18n.t("report.clearance.profile", lang, side=side_label, worst=worst, need=r - 0.05,
                        n=inside, status=("OK" if good else i18n.t("report.status.cuts_part", lang))))
        if not good:
            rep.ok = False
        # наружный эквидистант зубчатого контура самопересекается петлями; петли лежат снаружи
        # своего контура, но могут заходить в деталь - ловим по длине пути
        from ..geometry.polyline import path_length
        L_path, L_ring = path_length(path, True), path_length(ring, True)
        limit = L_ring + 2 * math.pi * r
        rep.line(i18n.t("report.clearance.profile_len", lang, side=side_label, lpath=L_path,
                        lring=L_ring, limit=limit,
                        status=("OK" if L_path <= limit * 1.02 + 1.0 else i18n.t("report.status.offset_self_intersect", lang))))
        if L_path > limit * 1.02 + 1.0:
            rep.ok = False
        shallow, thin = analytic.profile_depth(moves, path, extra["depth"], extra["tab_z"], cfg, skip)
        good = shallow < 1.5 and thin < 1.5
        rep.line(i18n.t("report.clearance.profile_depth", lang, side=side_label, depth=extra["depth"], shallow=shallow,
                        thin=thin, status=("OK" if good else i18n.t("report.status.violation", lang))))
        if not good:
            rep.ok = False

    if rests:
        rep.section(i18n.t("report.section.rest", lang))
        for x in rests:
            over, after = restcam.check(x, rest_moves[x.fid], plan.tools["rest"])
            good = over <= REST_TOL
            rep.line(i18n.t("report.rest.line", lang, fid=x.fid, before=x.before.area, after=after, tool=plan.tools["rest"]["id"],
                            over=over, tol=REST_TOL, status=("OK" if good else i18n.t("report.status.violation", lang))))
            if not good:
                rep.ok = False

    if engrave_moves:
        rep.section(i18n.t("report.section.engrave", lang))
        vee, mill = plan.tools["engrave"], plan.tools.get("clear")
        for i, (e, base, letters) in enumerate(plan.engravings):
            depth = max(vcarve.max_radius(c) for c in letters) / vcarve.half_tan(vee)
            rep.line(i18n.t("report.engrave.art" if e.file else "report.engrave.text", lang, text=" / ".join(e.text.split("\n")),
                            base=base, depth=depth, font=e.family or "?"))
            flat = None
            if plan.floors.get(i):
                flat = (e.depth, mill, clear_moves.get(i, []))
                if i in clear_moves:
                    rep.line(i18n.t("report.engrave.flat", lang, depth=e.depth, tool=mill["id"]))
            over, left = vcarve.check(e.regions, base, engrave_moves[i], vee, flat=flat, cone=e.inlay)
            good = over <= ENGRAVE_TOL and left <= ENGRAVE_LEFT
            rep.line(i18n.t("report.engrave.check", lang, base=base, over=over, tol=ENGRAVE_TOL, left=left * 100.0,
                            status=("OK" if good else i18n.t("report.status.violation", lang))))
            if not good:
                rep.ok = False

    if plan.inlays:
        rep.section(i18n.t("report.section.inlay", lang))
    for p in plan.inlays:
        pocket = [(engrave_moves[p.index], plan.tools["engrave"])]
        if p.index in clear_moves:
            pocket.append((clear_moves[p.index], plan.tools["clear"]))
        over, gap, left = inlay.check(p, cut.plug_moves[p.side], pocket)
        good = over <= inlay.FIT_TOL and gap <= inlay.GAP_TOL and left <= 1.0
        rep.line(i18n.t("report.inlay.plug", lang, n=p.n, text=" / ".join(p.text.split("\n")), seat=p.seat, glue=p.glue, saw=p.saw))
        rep.line(i18n.t("report.inlay.blank", lang, x=p.blank.size_x, y=p.blank.size_y, z=p.blank.thick))
        rep.line(i18n.t("report.inlay.fit", lang, over=over, tol=inlay.FIT_TOL, gap=gap, left=left,
                        status=("OK" if good else i18n.t("report.status.violation", lang))))
        if not good:
            rep.ok = False

    if verify_heightmap is not None:
        verify_heightmap(rep, design, plan, pockets, files, res, lang=lang)
    else:
        rep.section(i18n.t("report.section.coverage", lang, step=cfg.coverage_step))
        tot_m = 0
        if g_rough is not None and tr:
            for pk in pockets:
                t, m, hd, w = analytic.coverage_check(pk, g_rough.segs, tr['dia'] / 2.0, cfg.wall_allow + 0.010, cfg.coverage_step,
                                                       keep=tr['dia'] / 2.0 + cfg.wall_allow)
                if hd == 0:
                    status = "OK"
                elif w <= 2.0 * cfg.wall_allow:
                    status = i18n.t("report.coverage.finish_will_cut", lang, w=w)
                else:
                    status = i18n.t("report.status.hole", lang)
                rep.line(i18n.t("report.coverage.rough", lang, fid=pk.fid, n=t, m=m, hd=hd, w=w, status=status))
                tot_m += hd if w > 2.0 * cfg.wall_allow else 0
        if g_fin is not None and tf:
            for pk in pockets:
                t, m, hd, w = analytic.coverage_check(pk, g_fin.segs, tf['dia'] / 2.0, 0.0, cfg.coverage_step)
                status = "OK" if hd == 0 else i18n.t("report.status.hole", lang)
                rep.line(i18n.t("report.coverage.finish", lang, fid=pk.fid, n=t, m=m, hd=hd, w=w, status=status))
                tot_m += hd
        if tot_m:
            rep.ok = False


def program_time(g, axes):
    """-> (минуты операции вместе с раскруткой шпинделя, из них минуты в воздухе). axes - motion.Machine."""
    secs = motion.durations(g.moves, g.feeds, axes)
    pause = sum(float(p) for p in re.findall(r"^G4 P([\d.]+)", "\n".join(g.L), re.M))    # разгон между копиями
    air = sum(t for t, m in zip(secs, g.moves) if not m[6] or min(m[2], m[5]) >= 0.0) / 60.0
    return (float(secs.sum()) + pause + redline.SPINUP_SEC) / 60.0, air


def write_programs(rep, res, tmp_dir, files, design, plan, lib, ctx, lang=None):
    """Файлы .nc, оценка времени и линтер; -> операции с минутами для карты работы."""
    cfg, blank = plan.cfg, design.blank
    plugs = {p.side: p for p in plan.inlays}
    rep.section(i18n.t("report.section.files", lang))
    total = air = 0.0
    axes = motion.Machine(lib.machine)
    sheet_files = []
    programs = {}                    # имя файла -> операции в порядке выполнения
    for item in files:
        programs.setdefault(item[0], []).append(item)
    for fn, items in programs.items():
        side = items[0][4]
        c = dict(ctx)
        if side in plugs:
            c["blank"] = plugs[side].blank
        c["zero"] = redline.zero_note(c["blank"], side, lang=lang)
        if fn.startswith("00"):
            c["zero"] += i18n.t("report.files.before_flatten", lang)
        if plan.programs == "single":
            title = items[0][3] if len(items) == 1 else i18n.t("gcode.all_tools", lang, n=len(items))
            text = redline.render_multi(title, [(t, tool, g) for _, g, tool, t, _ in items], c, lang=lang)
        else:
            _, g, tool, title, _ = items[0]
            text = redline.render(title, tool, c, g, lang=lang)
        with open(os.path.join(tmp_dir, "nc", fn), "w", encoding="utf-8") as f:
            f.write(text)
        op_mins = []
        for _, g, _, _, _ in items:
            op_min, op_air = program_time(g, axes)
            op_mins.append(op_min)
            air += op_air
        mins = sum(op_mins)
        total += mins
        size = len(text.encode("utf-8"))
        rep.line(i18n.t("report.files.line", lang, fn=fn, n=text.count("\n"), kb=size / 1024.0,
                        path=sum(it[1].cut_len for it in items) / 1000.0, mins=mins))
        res.files.append({"name": fn, "size": size, "minutes": int(round(mins)),
                          "role": ", ".join(dict.fromkeys(it[2]["id"] for it in items))})
        sheet_files.extend(it + (m,) for it, m in zip(items, op_mins))
    rep.line(i18n.t("report.files.total", lang, total=total))
    rep.line(i18n.t("report.time.line", lang, accel=axes.accel_xy, air=air, part=100.0 * air / max(total, 1e-9)))

    rep.section(i18n.t("report.section.lint", lang))
    for fn, items in programs.items():
        radii = {it[2]["num"]: it[2]["dia"] / 2.0 for it in items} if plan.programs == "single" else None
        plug = plugs.get(items[0][4])
        probs = lint.check_nc(os.path.join(tmp_dir, "nc", fn), plug.blank if plug else blank, plug.depth if plug else design.thick,
                              0.0 if plug else cfg.profile_extra, cfg.z_retract,
                              lang=lang, keepouts=None if plug else plan.keepouts, tool_radius=items[0][2]["dia"] / 2.0, tool_radii=radii)
        rep.line(i18n.t("report.lint.line", lang, fn=fn,
                        result="OK" if not probs else "!! " + "; ".join(probs[:3])))
        if probs:
            rep.ok = False
    return sheet_files


def run_context(design, plan, lib, job_name, stamp, lang=None):
    """Данные для шапок .nc и карты работы."""
    mat = plan.material
    return {"openscad_version": design.source.get("openscad_version", "?"), "shape": design.shape,
            "preset": design.source.get("preset"), "job": job_name, "stamp": stamp, "blank": design.blank,
            "material": localized(mat, "notes", lang) or localized(mat, "title", lang), "machine": lib.machine,
            "z_safe": plan.cfg.z_retract, "zero": redline.zero_note(design.blank, lang=lang)}


def free_stamp(job_dir):
    """Метка нового прогона. Второй прогон за ту же секунду получает номер, а не каталог первого."""
    now = stamp = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while any(os.path.exists(os.path.join(job_dir, stamp + ext)) for ext in ("", ".tmp")):
        n += 1
        stamp = "%s-%d" % (now, n)
    return stamp


def open_run(run_dir):
    """Пустой <run_dir>.tmp: каталог прогона появляется целиком, когда всё записано."""
    tmp_dir = run_dir.rstrip("/\\") + ".tmp"
    if os.path.isdir(tmp_dir):
        shutil.rmtree(tmp_dir)
    os.makedirs(os.path.join(tmp_dir, "nc"))
    return tmp_dir


def close_run(rep, res, tmp_dir, run_dir, sheet_md, preview, meta, t_start):
    """Отчёт, карта работы (None - её нет), картинка (текст SVG или байты PNG), design.json, архив; <run_dir>.tmp -> run_dir."""
    report = rep.finish()
    res.ok = rep.ok
    res.verdict = rep.verdict
    res.report = report
    texts = {"report.txt": report, "job_sheet.md": sheet_md}
    if isinstance(preview, bytes):
        with open(os.path.join(tmp_dir, "preview.png"), "wb") as f:
            f.write(preview)
    else:
        texts["preview.svg"] = preview
    for fn, text in texts.items():
        if text is not None:
            with open(os.path.join(tmp_dir, fn), "w", encoding="utf-8") as f:
                f.write(text)
    if res.heightmap is not None:
        res.heightmap.save(os.path.join(tmp_dir, "machined.bin"))
    head = {"boardcam": full_version(), "stamp": res.stamp, "job": meta.pop("job"), "verdict": rep.verdict, "ok": rep.ok,
            "files": res.files, "seconds": round(time.time() - t_start, 1)}
    with open(os.path.join(tmp_dir, "design.json"), "w", encoding="utf-8") as f:
        json.dump(dict(head, **meta), f, ensure_ascii=False, indent=1)
    zip_run(tmp_dir)
    if os.path.isdir(run_dir):
        shutil.rmtree(run_dir)
    os.rename(tmp_dir, run_dir)
    res.dir = run_dir
    return res


def cut_paths(plan, design, cut):
    """Линии траекторий для превью, в координатах детали."""
    paths = preview_paths(plan, cut.pockets, design, plan.cfg)
    for side, path, *_ in cut.profiles:
        paths.append(('profile', path + [path[0]]))
    paths.extend(("rest", ln) for x in cut.rests for levels in x.groups for ln in levels[-1][1])
    return paths


def generate(design, plan, lib, run_dir, job_name=None, stl_path=None, verify_heightmap=None, stamp=None, lang=None):
    """Полный прогон в каталог run_dir (создаётся атомарно: <run_dir>.tmp -> run_dir)."""
    if not plan.ok:
        raise ValueError("план содержит отказы: " + "; ".join(m.resolved(lang) for m in plan.refusals))
    t_start = time.time()
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    off = machine_offset(design.blank)
    ctx = run_context(design, plan, lib, job_name, stamp, lang)
    rep = Report(lang=lang)
    res = RunResult()
    res.stamp = stamp
    lint.selftest(design.blank, design.thick, plan.cfg.profile_extra, plan.cfg.z_retract)
    cut = cut_operations(design, plan, off, lang)

    rep.section(i18n.t("report.section.product", lang, version=full_version(), osc=ctx["openscad_version"]))
    describe(rep, design, plan, ctx, off, lang)
    check_part(rep, design, plan, cut, res, verify_heightmap, lang)
    tmp_dir = open_run(run_dir)
    steps = write_programs(rep, res, tmp_dir, cut.files, design, plan, lib, ctx, lang)

    preview = topview_svg(design, cut.pockets, cut_paths(plan, design, cut), lang=lang,
                          keepouts=plan.keepouts, clearance=plan.keepout_clearance)
    if stl_path and os.path.isfile(stl_path):
        shutil.copyfile(stl_path, os.path.join(tmp_dir, "model.stl"))
    return close_run(rep, res, tmp_dir, run_dir, job_sheet(design, plan, steps, rep.verdict, ctx, lang=lang), preview,
                     {"job": job_name, "design": design.to_dict(), "plan": plan.to_dict()}, t_start)


# ------------------------------------------------------------------ оркестрация ---

def project_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def build_design(root, shape, preset=None, overrides=None, openscad=None, want_stl=True):
    """Фигура shapes/<shape>.scad + набор + переопределения -> (Design, BuildResult)."""
    from ..scad import runner
    script = paths.shape_file(root, shape)
    if not os.path.isfile(script):
        raise runner.OpenScadError("нет файла фигуры %s" % script)
    osc = openscad or runner.OpenScad()
    params = runner.merged_params(script, preset, overrides)
    res = runner.build(script, params, os.path.join(paths.out_dir(root), ".cache"), osc, want_stl=want_stl)
    design = runner.design_from_build(res, script, preset, params, osc)
    design.source["shape_file"] = os.path.join("shapes", shape + ".scad")
    return design, res


def design_for_job(job, root, lib, openscad=None, want_stl=True, art_dir=None):
    """-> (Design с гравировкой из options.engrave, путь к STL или None)."""
    design, stl = _shape_for_job(job, root, lib, openscad, want_stl)
    design.engravings = build_engravings((job.get("options") or {}).get("engrave"), root, openscad, art_dir=art_dir)
    return design, stl


def build_engravings(items, root, openscad=None, lang=None, art_dir=None):
    """options.engrave -> [design.Engraving] в координатах детали. art_dir - папка рисунков."""
    from ..design import artwork
    from ..design.model import Engraving
    from ..geometry.region import Region
    from ..scad.text import text_regions
    from .dirs import user_art_dir
    out = []
    for i, it in enumerate(items or []):
        if it.get("file"):
            geom, notes = artwork.load(os.path.join(art_dir or user_art_dir(), it["file"]))
            regions = artwork.place(geom, it["size"], it.get("x", 0.0), it.get("y", 0.0), it.get("angle", 0.0))
            out.append(Engraving("art%d" % (i + 1), it["file"], regions, file=it["file"], notes=notes,
                                 depth=it.get("depth"), inlay=it.get("inlay", False)))
            continue
        regions, family = text_regions(it["text"], it["size"], os.path.join(paths.out_dir(root), ".cache"),
                                       it.get("font"), it.get("angle", 0.0), openscad, lang)
        dx, dy = float(it.get("x", 0.0)), float(it.get("y", 0.0))
        moved = [Region([(x + dx, y + dy) for x, y in r.outer],
                        [[(x + dx, y + dy) for x, y in h] for h in r.holes]) for r in regions]
        out.append(Engraving("text%d" % (i + 1), it["text"], moved, it.get("font"), family, depth=it.get("depth"),
                             inlay=it.get("inlay", False)))
    return out


def _shape_for_job(job, root, lib, openscad=None, want_stl=True):
    """-> (Design, путь к STL или None). Фигура из OpenSCAD либо восстановление из STL (mesh)."""
    if job.get("mesh"):
        from ..design.from_mesh import from_mesh
        stl = os.path.join(root, job["mesh"])
        if not os.path.isfile(stl):
            raise ValueError("нет файла %s" % stl)
        blank = None
        b = (job.get("options") or {}).get("blank")
        if b:
            from ..design.model import Blank
            blank = Blank(b[0], b[1], b[2])
        design = from_mesh(stl, pitch=float((job.get("options") or {}).get("mesh_pitch", 0.5)), blank=blank, library=lib)
        return design, stl
    design, bres = build_design(root, job["shape"], job.get("preset"), job.get("overrides"), openscad, want_stl=want_stl)
    return design, bres.stl_path


def run_job(job, root, lib, out_root=None, openscad=None, heightmap=True, stamp=None, lang=None,
            art_dir=None):
    """Задание -> (design, plan, RunResult|None). RunResult=None при отказах плана."""
    from ..selection import rules
    design, stl_path = design_for_job(job, root, lib, openscad, art_dir=art_dir)
    plan = rules.plan(design, lib, job.get("material"), job.get("tools"), job.get("options"), lang=lang)
    if not plan.ok:
        return design, plan, None
    out_root = out_root or paths.out_dir(root)
    stamp = stamp or free_stamp(os.path.join(out_root, job["name"]))
    run_dir = os.path.join(out_root, job["name"], stamp)
    hm = None
    if heightmap and stl_path:
        import functools
        from ..verify.heightmap import verify_run
        hm = functools.partial(verify_run, stl_path=stl_path)
    res = generate(design, plan, lib, run_dir, job_name=job["name"], stl_path=stl_path,
                   verify_heightmap=hm, stamp=stamp, lang=lang)
    return design, plan, res
