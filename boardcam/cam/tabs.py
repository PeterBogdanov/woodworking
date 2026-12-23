# -*- coding: utf-8 -*-
"""Табы по длине пути: центры на равных расстояниях вдоль замкнутого контура."""

import math


def arc_positions(path):
    """Накопленная длина до каждой точки замкнутого пути и полная длина."""
    s = [0.0]
    for i in range(1, len(path)):
        s.append(s[-1] + math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]))
    L = s[-1] + math.hypot(path[0][0] - path[-1][0], path[0][1] - path[-1][1])
    return s, L


def with_marks(path, marks):
    """Замкнутый путь с добавленными точками на расстояниях marks от начала (по модулю длины)."""
    s, L = arc_positions(path)
    todo = sorted(set(m % L for m in marks)) if L > 0 else []
    out, k = [], 0
    for i, a in enumerate(path):
        b = path[(i + 1) % len(path)]
        end = s[i + 1] if i + 1 < len(path) else L
        out.append(a)
        while k < len(todo) and todo[k] < end - 1e-6:
            t = (todo[k] - s[i]) / (end - s[i])
            if todo[k] > s[i] + 1e-6:
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            k += 1
    return out


def tab_marks(L, n_tabs, tab_len, tab_ramp):
    """Расстояния от начала пути, где меняется наклон у табов, и середины между ними:
    у короткого контура съезды соседних табов перекрываются."""
    return [L * k / n_tabs for k in range(n_tabs)] + [
            L * (k + 0.5) / n_tabs + d for k in range(n_tabs)
            for d in (-tab_len / 2.0 - tab_ramp, -tab_len / 2.0, tab_len / 2.0, tab_len / 2.0 + tab_ramp)]


def tab_count(L, cfg, free=10.0):
    """Сколько табов помещается на контуре длиной L, чтобы между съездами соседних оставалось
    не меньше free мм сквозного реза. Меньше двух не бывает."""
    return min(cfg.tabs, max(2, int(L // (cfg.tab_len + 2.0 * cfg.tab_ramp + free))))


def tab_distances(path, n_tabs):
    """Для каждой точки пути - расстояние (по дуге) до ближайшего центра таба.
    Центры: L*(k+0.5)/n от начала пути, как 360*i/TABS + 180/TABS у окружности."""
    s, L = arc_positions(path)
    if n_tabs <= 0 or L <= 0:
        return [float('inf')] * len(path), L
    centers = [L * (k + 0.5) / n_tabs for k in range(n_tabs)]
    out = []
    for si in s:
        d = min(abs(((si - c + L / 2.0) % L) - L / 2.0) for c in centers)
        out.append(d)
    return out, L
