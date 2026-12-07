# -*- coding: utf-8 -*-
"""Симуляция обработанной поверхности: предпросмотр «что выйдет из-под фрезы».

Толстая фреза не может войти в углубления уже своего диаметра — мелкие (узкие)
детали сглаживаются, рельеф выглядит грубее. Модель — морфологическое замыкание
карты высот квадратным окном радиуса r = радиус фрезы в пикселях: сначала dilate
(максимум по окну), затем erode (минимум по окну). Узкие тёмные (глубокие) детали
при этом заполняются, широкие — остаются.
"""

import numpy as np


def machined_heights(heights, tool_dia_mm, width_mm, height_mm=None):
    """heights (H,W) float32 [мм, верх = толщина заготовки] → симулированные высоты.

    tool_dia_mm пусто (None) или <= 0 → копия без изменений (нет инструмента).
    Радиус окна r = (tool_dia_mm / 2) * px_per_mm, где px_per_mm — среднее
    число пикселей на мм по X и Y. r < 1 → копия (фреза тоньше одного пикселя).
    """
    z = np.asarray(heights, dtype=np.float32)
    if z.size == 0:
        return z.copy()
    if not tool_dia_mm or float(tool_dia_mm) <= 0.0:
        return z.copy()

    H, W = z.shape
    hh = float(height_mm) if height_mm else float(width_mm)
    px_per_mm = 0.5 * (W / float(width_mm) + H / hh)
    r = int(round((float(tool_dia_mm) / 2.0) * px_per_mm))
    if r < 1:
        return z.copy()
    return _erode(_dilate(z, r), r)


def _dilate(a, r):
    """Морфологическое расширение: максимум по квадратному окну (2r+1)."""
    return _box(a, r, np.max)


def _erode(a, r):
    """Морфологическое сужение: минимум по квадратному окну (2r+1)."""
    return _box(a, r, np.min)


def _box(a, r, op):
    """Сепарабельный фильтр квадратным окном (2r+1): по оси 0, затем по оси 1.

    Для max/min сепарабельность точна (максимум прямоугольника = максимум
    по строкам, затем по столбцам).
    """
    a = _axis(a, 0, r, op)
    a = _axis(a, 1, r, op)
    return a


def _axis(a, axis, r, op):
    """Одномерный скользящий op (max/min) по заданной оси с отражением краёв."""
    from numpy.lib.stride_tricks import sliding_window_view

    k = 2 * r + 1
    moved = np.moveaxis(a, axis, -1)
    p = np.pad(moved, [(0, 0)] * (moved.ndim - 1) + [(r, r)], mode="edge")
    w = sliding_window_view(p, k, axis=-1)
    out = op(w, axis=-1)
    return np.moveaxis(out, -1, axis)
