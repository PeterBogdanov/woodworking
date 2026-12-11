# -*- coding: utf-8 -*-
"""Раскладка одинаковых деталей на одной заготовке.

Детали ставятся сеткой. Зазор между краями деталей по умолчанию равен диаметру
контурной фрезы: меньше нельзя - фреза physical не пройдёт между деталями.
Поле заготовки уменьшено на радиус фрезы с каждой стороны (контур режется
снаружи детали). Блок деталей центрируется на заготовке, поэтому деталь,
нарисованная не в центре, при count > 1 всё равно встаёт ровно.
"""

import math


def part_size(design):
    """-> ((ширина, высота), (cx, cy)) по наружному контуру детали."""
    x0, y0, x1, y1 = design.outline.bbox()
    return (x1 - x0, y1 - y0), ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


def capacity(part_w, part_h, blank_w, blank_h, gap):
    """Сколько деталей влезает сеткой: (cols, rows). Ноль, если деталь не входит."""
    avail_x = blank_w - gap
    avail_y = blank_h - gap
    cols = int(math.floor((avail_x + gap) / (part_w + gap) + 1e-9)) if part_w <= avail_x + 1e-9 else 0
    rows = int(math.floor((avail_y + gap) / (part_h + gap) + 1e-9)) if part_h <= avail_y + 1e-9 else 0
    return max(0, cols), max(0, rows)


def offsets(part_w, part_h, gap, cols, count):
    """Смещения копий от центра детали. Каждая строка центрируется отдельно."""
    if not cols:
        return []
    rows_used = int(math.ceil(count / float(cols)))
    out = []
    for i in range(count):
        row, col = divmod(i, cols)
        in_row = min(cols, count - row * cols)
        dx = (col - (in_row - 1) / 2.0) * (part_w + gap)
        dy = (row - (rows_used - 1) / 2.0) * (part_h + gap)
        out.append((dx, dy))
    return out


def compute(design, count, blank, gap):
    """Раскладка под запрошенное количество. max - сколько влезает всего."""
    (w, h), (cx, cy) = part_size(design)
    cols, rows = capacity(w, h, blank.size_x, blank.size_y, gap)
    max_count = cols * rows
    count = max(1, int(count))
    if count == 1:
        offs = [(0.0, 0.0)]
    else:
        offs = [(dx - cx, dy - cy) for (dx, dy) in offsets(w, h, gap, cols, count)]
    return {
        "count": count,
        "max": max_count,
        "gap": round(gap, 3),
        "part_w": round(w, 3),
        "part_h": round(h, 3),
        "cols": cols,
        "rows": rows,
        "offsets": offs,
    }
