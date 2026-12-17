# -*- coding: utf-8 -*-
"""Морфологические операции с учётом формы фрезы (boardcam/relief/cutter.py).

Функции строят огибающую (envelope) и след (sweep) инструмента на сетке
высот в миллиметрах. Координаты узлов: (i,j) → (x = width_mm*j/(W-1),
y = height_mm*i/(H-1)). Модель учитывает плоское дно (flat) и сферический
конец (ball) фрезы. Также есть прореживание сетки с консервативным максимумом.
"""

import math

import numpy as np


def downsample_max(z, max_side=500):
    """Уменьшить сетку, выбирая максимум в каждом блоке (никогда не занижает).

    z: (H,W) float32, max_side: максимальная сторона результата. Если сетка
    уже не больше max_side, возвращается копия. Иначе стороны дополняются
    краевыми значениями до кратности k = ceil(max(H,W)/max_side), затем
    делится на блоки k×k и берётся максимальное значение блока.
    """
    max_side = int(max_side)
    if max_side <= 0:
        return np.array(z, dtype=np.float32, copy=True)
    z = np.array(z, dtype=np.float32, copy=True)
    if z.size == 0:
        return z
    H, W = z.shape
    if max(H, W) <= max_side:
        return z
    k = int(math.ceil(max(H, W) / float(max_side)))
    H_pad = ((H + k - 1) // k) * k
    W_pad = ((W + k - 1) // k) * k
    if H_pad > H or W_pad > W:
        z = np.pad(z, ((0, H_pad - H), (0, W_pad - W)), mode="edge")
    H_new = H_pad // k
    W_new = W_pad // k
    blocks = z.reshape(H_new, k, W_new, k)
    out = blocks.max(axis=(1, 3))
    return out.astype(np.float32, copy=False)


def kernel(tool_type, dia_mm, dx, dy, angle=None):
    """Вернуть список смещений (di, dj, off) для инструмента на сетке.

    di, dj — целые смещения в узлах сетки, off — превышение поверхности
    фрезы над её нижней точкой на данном смещении (мм). dx, dy — расстояния
    между узлами по столбцам и строкам (мм). Включаются все смещения, для
    которых (dj*dx)^2 + (di*dy)^2 <= (dia_mm/2)^2. Для tool_type == "ball"
    off = R - sqrt(R^2 - d^2); для "vee" с углом при вершине angle (градусы)
    off = d / tan(angle/2); для остальных (flat, vee без угла, неизвестные) off = 0
    (плоское дно — консервативно).
    """
    if not dia_mm or float(dia_mm) <= 0.0:
        return [(0, 0, 0.0)]
    R = float(dia_mm) / 2.0
    tool = str(tool_type).lower() if tool_type is not None else ""
    half_tan = None
    if tool == "vee" and angle and 0.0 < float(angle) < 180.0:
        half_tan = math.tan(math.radians(float(angle)) / 2.0)
    max_di = int(R / dy) if dy > 0 else 0
    max_dj = int(R / dx) if dx > 0 else 0
    # добавляем по одному, чтобы не потерять граничные точки из-за
    # ошибок округления; условие ниже отфильтрует лишние.
    max_di += 1
    max_dj += 1
    result = []
    for di in range(-max_di, max_di + 1):
        for dj in range(-max_dj, max_dj + 1):
            d2 = (dj * dx) ** 2 + (di * dy) ** 2
            if d2 <= R * R + 1e-6:
                if tool == "ball":
                    d2_clamped = min(d2, R * R)
                    off = R - math.sqrt(max(0.0, R * R - d2_clamped))
                elif half_tan:
                    off = math.sqrt(d2) / half_tan
                else:
                    off = 0.0
                result.append((di, dj, off))
    if not result:
        result.append((0, 0, 0.0))
    return result


def _pad_and_get_pad(kern):
    pad_i = max(abs(di) for di, dj, off in kern)
    pad_j = max(abs(dj) for di, dj, off in kern)
    return pad_i, pad_j


def envelope(z, width_mm, height_mm, dia_mm, tool_type, angle=None):
    """Минимальная высота кончика фрезы, не врезающаяся в поверхность z."""
    z = np.array(z, dtype=np.float32, copy=True)
    if z.size == 0:
        return z
    H, W = z.shape
    if H < 2 or W < 2 or not dia_mm or float(dia_mm) <= 0.0:
        return z
    dx = width_mm / (W - 1)
    dy = height_mm / (H - 1)
    kern = kernel(tool_type, float(dia_mm), dx, dy, angle)
    pad_i, pad_j = _pad_and_get_pad(kern)
    padded = np.pad(z, ((pad_i, pad_i), (pad_j, pad_j)), mode="edge")
    H, W = z.shape
    tip = None
    for di, dj, off in kern:
        block = padded[pad_i + di: pad_i + di + H,
                      pad_j + dj: pad_j + dj + W]
        shifted = block - np.float32(off)
        if tip is None:
            tip = shifted.copy()
        else:
            np.maximum(tip, shifted, out=tip)
    return tip.astype(np.float32, copy=False)


def sweep(tip, width_mm, height_mm, dia_mm, tool_type, angle=None):
    """Поверхность, оставленная фрезой с кончиком, следующим по tip."""
    tip = np.array(tip, dtype=np.float32, copy=True)
    if tip.size == 0:
        return tip
    H, W = tip.shape
    if H < 2 or W < 2 or not dia_mm or float(dia_mm) <= 0.0:
        return tip
    dx = width_mm / (W - 1)
    dy = height_mm / (H - 1)
    kern = kernel(tool_type, float(dia_mm), dx, dy, angle)
    pad_i, pad_j = _pad_and_get_pad(kern)
    padded = np.pad(tip, ((pad_i, pad_i), (pad_j, pad_j)), mode="edge")
    H, W = tip.shape
    out = None
    for di, dj, off in kern:
        block = padded[pad_i + di: pad_i + di + H,
                      pad_j + dj: pad_j + dj + W]
        shifted = block + np.float32(off)
        if out is None:
            out = shifted.copy()
        else:
            np.minimum(out, shifted, out=out)
    return out.astype(np.float32, copy=False)
