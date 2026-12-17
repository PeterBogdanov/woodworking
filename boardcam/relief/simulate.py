# -*- coding: utf-8 -*-
"""Симуляция обработанной поверхности: предпросмотр «что выйдет из-под фрезы».

Модель повторяет компенсированный инструмент, который использует траектория
(boardcam.relief.cutter): сначала огибающая (envelope) — минимальная высота
кончика фрезы, не врезающейся в поверхность, затем след (sweep) — поверхность,
оставленная фрезой при движении кончика по огибающей. Это замыкание по форме
инструмента: плоское дно (flat) или сферический конец (ball). Узкие (глубокие)
детали меньше фрезы сглаживаются, широкие — остаются.

Крупные сетки предварительно прореживаются консервативным максимумом
(cutter.downsample_max), поэтому форма результата может быть меньше входа;
для сеток ≤ 500 px по стороне форма не меняется.
"""

import numpy as np

from . import cutter


def machined_heights(heights, tool_dia_mm, width_mm, height_mm=None, tool_type="flat",
                     tool_angle=None):
    """heights (H,W) float32 [мм, верх = толщина заготовки] → симулированные высоты.

    tool_dia_mm пусто (None) или <= 0 → копия без изменений (нет инструмента).
    tool_type: "flat" | "ball". Модель — огибающая + след фрезы (cutter.envelope
    + cutter.sweep), та же, что даёт компенсацию в траектории. Сетка может быть
    прорежена cutter.downsample_max, поэтому результат может быть меньше входа.
    """
    z = np.asarray(heights, dtype=np.float32)
    if z.size == 0:
        return z.copy()
    if not tool_dia_mm or float(tool_dia_mm) <= 0.0:
        return z.copy()

    dia = float(tool_dia_mm)
    hh = float(height_mm) if height_mm else float(width_mm)
    g = cutter.downsample_max(z)
    env = cutter.envelope(g, width_mm, hh, dia, tool_type, angle=tool_angle)
    return cutter.sweep(env, width_mm, hh, dia, tool_type, angle=tool_angle)
