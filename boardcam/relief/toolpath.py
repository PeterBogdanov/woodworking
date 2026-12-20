# -*- coding: utf-8 -*-
"""Траектории рельефа: черновая (waterline по уровням) + чистовая (растр по поверхности).

Координаты: X ∈ [0, width], Y ∈ [0, height], Z = 0 на верхней поверхности
заготовки, рез вниз отрицательный (как в boardcam.surface). Шапка/хвост файла
пишет постпроцессор (boardcam.post); здесь — только тело траектории.
"""

import math

import numpy as np

from ..cam.gcode import GCode
from . import cutter
from . import keepout


def _surface_z(z, width_mm, height_mm, x, y):
    """Билинейная интерполяция карты z (H,W) [мм, ≤0] в точке (x, y) мм."""
    H, W = z.shape
    gx = x / float(width_mm) * (W - 1)
    gy = y / float(height_mm) * (H - 1)
    j0 = min(int(gx), W - 1)
    j1 = min(j0 + 1, W - 1)
    i0 = min(int(gy), H - 1)
    i1 = min(i0 + 1, H - 1)
    fx = gx - j0
    fy = gy - i0
    top = (1.0 - fx) * z[i0, j0] + fx * z[i0, j1]
    bot = (1.0 - fx) * z[i1, j0] + fx * z[i1, j1]
    return float((1.0 - fy) * top + fy * bot)


def _rows(height_mm, stepover):
    """Y-позиции строк растра: от 0 до height_mm с шагом stepover, финал = height_mm."""
    ys = []
    y = 0.0
    while y <= height_mm + 1e-9:
        ys.append(min(y, height_mm))
        y += stepover
    if not ys or abs(ys[-1] - height_mm) > 1e-9:
        ys.append(height_mm)
    return ys


def _xs(width_mm, W):
    return [width_mm * j / float(W - 1) for j in range(W)]


def _tool_grid(z, width_mm, height_mm, tool):
    """Сетка с огибающей инструмента: кончик, не врезающийся в поверхность."""
    tool = dict(tool or {})
    return cutter.envelope(cutter.downsample_max(z), width_mm, height_mm,
                           float(tool.get("dia", 6.35)), tool.get("type", "flat"),
                           angle=tool.get("angle"))


def rough_pass(g, z, width_mm, height_mm, stepdown, finish_allowance,
               stepover, z_safe, feed, plunge, *, ox=0.0, oy=0.0,
               keepouts=None, radius=0.0):
    """Черновая waterline: горизонтальные слои по stepdown, припуск finish_allowance.

    Слой zk режет интервалы, где поверхность глубже zk - finish_allowance
    (т.е. ниже плоскости слоя ещё есть материал). Никогда не режет глубже
    поверхности + припуск; в самых глубоких точках может оставить до stepdown
    лишнего материала — его снимает чистовая.
    """
    W = z.shape[1]
    xs = _xs(width_mm, W)
    max_cut = -float(z.min())
    to_cut = max_cut - finish_allowance
    if to_cut <= 1e-9:
        return 0
    n_layers = max(1, int(math.ceil(to_cut / stepdown)))
    segs = 0
    for layer in range(1, n_layers + 1):
        zk = -min(layer * stepdown, to_cut)
        for y in _rows(height_mm, stepover):
            if keepouts is not None and len(keepouts) > 0:
                blk = keepout.blocked(keepouts, np.asarray(xs) + ox, y + oy, radius)
            else:
                blk = None
            cut = [
                (_surface_z(z, width_mm, height_mm, xs[j], y) < zk - finish_allowance)
                and not (blk is not None and blk[j])
                for j in range(W)
            ]
            j = 0
            while j < W:
                if not cut[j]:
                    j += 1
                    continue
                j1 = j
                while j1 + 1 < W and cut[j1 + 1]:
                    j1 += 1
                g.go(z=z_safe, move='G0')
                g.go(x=xs[j] + ox, y=y + oy, move='G0')
                g.go(z=zk, f=plunge)
                g.go(x=xs[j1] + ox, y=y + oy, z=zk, f=feed)
                segs += 1
                j = j1 + 1
        g.go(z=z_safe, move='G0')
    return segs


def finish_pass(g, z, width_mm, height_mm, stepover, z_safe, feed, plunge, *,
                ox=0.0, oy=0.0, keepouts=None, radius=0.0):
    """Чистовой растр: кончик фрезы следует компенсированной сетке (огибающей
    инструмента), а не исходной поверхности; зигзаг вдоль X."""
    W = z.shape[1]
    xs = _xs(width_mm, W)
    rows = _rows(height_mm, stepover)
    for k, y in enumerate(rows):
        seq = range(W) if (k % 2 == 0) else range(W - 1, -1, -1)
        if keepouts is not None and len(keepouts) > 0:
            blk = keepout.blocked(keepouts, np.asarray(xs) + ox, y + oy, radius)
        else:
            blk = None
        down = False
        for j in seq:
            zz = _surface_z(z, width_mm, height_mm, xs[j], y)
            is_blocked = blk is not None and blk[j]
            if is_blocked:
                if down:
                    g.go(z=z_safe, move='G0')
                    down = False
                continue
            if not down:
                g.go(z=z_safe, move='G0')
                g.go(x=xs[j] + ox, y=y + oy, move='G0')
                g.go(z=zz, f=plunge)
                down = True
            else:
                g.go(x=xs[j] + ox, y=y + oy, z=zz, f=feed)
        if down:
            g.go(z=z_safe, move='G0')


def tool_params(rec, role, allowance=0.5):
    """Запись фрезы из библиотеки (dict) → параметры для generate().

    role: "rough" | "finish". Черновая берёт doc как шаг по глубине (stepdown)
    и припуск allowance; чистовая — только растр по поверхности. Подачи, обороты
    и шаг строк берутся из записи фрезы (stepover=0 → авто: dia*0.5 / dia*0.1).
    """
    rec = rec or {}
    dia = float(rec.get("dia", 6.35) or 6.35)
    if role == "rough":
        return {
            "dia": dia,
            "type": str(rec.get("type") or "flat"),
            "angle": rec.get("angle"),
            "stepover": float(rec.get("stepover") or dia * 0.5),
            "stepdown": float(rec.get("doc") or 1.0),
            "allowance": float(allowance),
            "feed": float(rec.get("feed", 2000.0) or 2000.0),
            "plunge": float(rec.get("plunge", 500.0) or 500.0),
            "rpm": float(rec.get("rpm", 16000.0) or 16000.0),
        }
    return {
        "dia": dia,
        "type": str(rec.get("type") or "flat"),
        "angle": rec.get("angle"),
        "stepover": float(rec.get("stepover") or dia * 0.1),
        "feed": float(rec.get("feed", 2000.0) or 2000.0),
        "plunge": float(rec.get("plunge", 500.0) or 500.0),
        "rpm": float(rec.get("rpm", 16000.0) or 16000.0),
    }


def _prepare(heights, stock_thickness, machine):
    """Общая подготовка: карта z (мм, ≤0) и безопасная высота.

    Строка 0 карты — верх картинки, а Y станка растёт от оператора, поэтому
    строки переворачиваются: верх картинки уходит на дальний край (Y = height),
    иначе рельеф вырезается зеркально.
    """
    z = np.flipud(np.asarray(heights, dtype=np.float32)) - float(stock_thickness)
    z_safe = float((machine or {}).get("z_safe", 9.0))
    return z, z_safe


def _emit_rough(g, z, width_mm, height_mm, rough, z_safe, *,
                ox=0.0, oy=0.0, keepouts=None):
    """Добавить в g черновую часть траектории."""
    rough = dict(rough or {})
    allowance = float(rough.get("allowance", 0.5))
    rough_stepdown = float(rough.get("stepdown", 1.0))
    rough_stepover = float(rough.get("stepover") or rough.get("dia", 6.35) * 0.5)
    g.c("( relief roughing: stepdown %.2f mm, allowance %.2f mm, stepover %.2f mm, tool-compensated )"
        % (rough_stepdown, allowance, rough_stepover))
    radius = float(rough.get("dia", 6.35)) / 2.0
    if keepouts is not None and len(keepouts) > 0:
        g.c("( keep-out zones: %d, tool radius %.2f mm )" % (len(keepouts), radius))
    zg = _tool_grid(z, width_mm, height_mm, rough)
    rough_pass(g, zg, width_mm, height_mm, rough_stepdown, allowance, rough_stepover,
               z_safe, float(rough.get("feed", 2000.0)), float(rough.get("plunge", 500.0)),
               ox=ox, oy=oy, keepouts=keepouts, radius=radius)


def _emit_finish(g, z, width_mm, height_mm, finish, z_safe, *,
                 ox=0.0, oy=0.0, keepouts=None):
    """Добавить в g чистовую часть траектории."""
    finish = dict(finish or {})
    finish_dia = float(finish.get("dia", 6.35))
    finish_type = str(finish.get("type") or "flat")
    finish_stepover = float(finish.get("stepover") or finish_dia * 0.1)
    g.c("( relief finishing: %s D%.2f, raster stepover %.2f mm, tool-compensated )"
        % (finish_type, finish_dia, finish_stepover))
    radius = finish_dia / 2.0
    if keepouts is not None and len(keepouts) > 0:
        g.c("( keep-out zones: %d, tool radius %.2f mm )" % (len(keepouts), radius))
    zg = _tool_grid(z, width_mm, height_mm, finish)
    finish_pass(g, zg, width_mm, height_mm, finish_stepover, z_safe,
                float(finish.get("feed", 2000.0)), float(finish.get("plunge", 500.0)),
                ox=ox, oy=oy, keepouts=keepouts, radius=radius)
    g.c("( relief done )")


def generate_rough(heights, width_mm, height_mm, stock_thickness, rough, machine, *,
                   ox=0.0, oy=0.0, keepouts=None):
    """Черновая часть рельефа → GCode (отдельная программа)."""
    z, z_safe = _prepare(heights, stock_thickness, machine)
    g = GCode()
    _emit_rough(g, z, width_mm, height_mm, rough, z_safe,
                ox=ox, oy=oy, keepouts=keepouts)
    return g


def generate_finish(heights, width_mm, height_mm, stock_thickness, finish, machine, *,
                    ox=0.0, oy=0.0, keepouts=None):
    """Чистовая часть рельефа → GCode (отдельная программа)."""
    z, z_safe = _prepare(heights, stock_thickness, machine)
    g = GCode()
    _emit_finish(g, z, width_mm, height_mm, finish, z_safe,
                 ox=ox, oy=oy, keepouts=keepouts)
    return g


def generate(heights, width_mm, height_mm, stock_thickness, rough, finish, machine, *,
             ox=0.0, oy=0.0, keepouts=None):
    """heights (H,W) float32 (мм, верх = stock_thickness) → GCode тела траектории.

    rough:  dict(dia, type, stepover, stepdown, allowance, feed, plunge, rpm)
    finish: dict(dia, type, stepover, feed, plunge, rpm)
    machine: dict(z_safe)  — безопасная высота отвода.
    """
    z, z_safe = _prepare(heights, stock_thickness, machine)
    g = GCode()
    _emit_rough(g, z, width_mm, height_mm, rough, z_safe,
                ox=ox, oy=oy, keepouts=keepouts)
    _emit_finish(g, z, width_mm, height_mm, finish, z_safe,
                 ox=ox, oy=oy, keepouts=keepouts)
    return g
