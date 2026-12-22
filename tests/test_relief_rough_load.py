# -*- coding: utf-8 -*-
"""Roughing leaves the finishing tool a thin layer and never gouges the relief."""

import math

import numpy as np
import pytest

from boardcam.relief import toolpath

SIZE = 60.0
STOCK = 20.0
N = 121
ROUGH = {"dia": 6.35, "type": "flat", "stepover": 3.2, "stepdown": 3.8, "allowance": 0.5,
         "feed": 1500.0, "plunge": 300.0, "rpm": 16000}
FINISH = {"dia": 1.5875, "type": "ball", "stepover": 0.3, "feed": 900.0, "plunge": 200.0, "rpm": 18000}
MACHINE = {"z_safe": 9.0}


def bowl(depth):
    yy, xx = np.mgrid[0:N, 0:N] / float(N - 1)
    dip = np.exp(-((xx - 0.45) ** 2 + (yy - 0.6) ** 2) * 8)
    return (STOCK - depth * dip / dip.max()).astype(np.float32)


def surface(heights):
    """Relief z in machine orientation (row 0 is Y = 0)."""
    return np.flipud(heights) - STOCK


def cut(moves, dia):
    """Height field left by a flat cutter that runs the cutting moves."""
    step = SIZE / (N - 1)
    yy, xx = np.mgrid[0:N, 0:N] * step
    field = np.zeros((N, N))
    for x0, y0, z0, x1, y1, z1, cutting in moves:
        if not cutting:
            continue
        n = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / step)))
        for t in np.linspace(0.0, 1.0, n + 1):
            x, y, z = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z0 + (z1 - z0) * t
            mask = (xx - x) ** 2 + (yy - y) ** 2 <= (dia / 2.0) ** 2
            field[mask] = np.minimum(field[mask], z)
    return field


@pytest.mark.parametrize("depth", [2.0, 5.0, 8.0])
def test_roughing_leaves_a_thin_layer(depth):
    heights = bowl(depth)
    g = toolpath.generate_rough(heights, SIZE, SIZE, STOCK, ROUGH, MACHINE)
    left = cut(g.moves, ROUGH["dia"]) - surface(heights)
    assert left.min() > 0.0, "roughing cuts into the relief"
    assert left.max() <= toolpath.MAX_FINISH_LOAD


def test_depth_per_pass_stays_within_stepdown():
    """Material above the tool path before each move is at most one stepdown."""
    g = toolpath.generate_rough(bowl(8.0), SIZE, SIZE, STOCK, ROUGH, MACHINE)
    layers = sorted({round(m[5], 3) for m in g.moves if m[6] and m[2] == m[5]}, reverse=True)
    assert -3.8 in layers
    step = SIZE / (N - 1)
    field = np.zeros((N, N))
    yy, xx = np.mgrid[0:N, 0:N] * step
    for m in g.moves:
        if m[6]:
            i, j = int(round(m[4] / step)), int(round(m[3] / step))
            assert field[i, j] - m[5] <= ROUGH["stepdown"] + 0.05
            # a layer is one long move: clear everything between its ends
            lo, hi = min(m[0], m[3]), max(m[0], m[3])
            mask = ((xx >= lo - 3.0) & (xx <= hi + 3.0) & (abs(yy - m[4]) <= 3.0)) if m[2] == m[5] else \
                ((xx - m[3]) ** 2 + (yy - m[4]) ** 2 <= 9.0)
            field[mask] = np.minimum(field[mask], max(m[2], m[5]))


def test_descent_respects_plunge_rate():
    g = toolpath.generate_rough(bowl(8.0), SIZE, SIZE, STOCK, ROUGH, MACHINE)
    feeds = [float(line.split("F")[1]) for line in g.L if line.startswith("G1")]
    cuts = [m for m in g.moves if m[6]]
    assert len(feeds) == len(cuts)
    for (x0, y0, z0, x1, y1, z1, _), f in zip(cuts, feeds):
        if z1 < z0:
            length = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
            assert f * (z0 - z1) / length <= ROUGH["plunge"] * 1.01
        assert f <= ROUGH["feed"]


def test_untouched_top_is_not_traversed():
    heights = np.full((N, N), STOCK, dtype=np.float32)
    heights[50:71, 50:71] = STOCK - 3.0
    g = toolpath.generate_rough(heights, SIZE, SIZE, STOCK, ROUGH, MACHINE)
    xs = [m[3] for m in g.moves if m[6]]
    assert xs and min(xs) > 24.0 and max(xs) < 36.0


def test_finish_load_reports_narrow_places():
    left, share = toolpath.finish_load(bowl(8.0), SIZE, SIZE, STOCK, ROUGH, FINISH)
    assert left <= toolpath.MAX_FINISH_LOAD and share == 0.0
    slot = np.full((N, N), STOCK, dtype=np.float32)
    slot[:, 57:64] = STOCK - 4.0      # 3 mm wide, the 6.35 mm tool does not fit
    left, share = toolpath.finish_load(slot, SIZE, SIZE, STOCK, ROUGH, FINISH)
    assert left == pytest.approx(4.0, abs=0.05) and 0.0 < share < 0.1


def slot(depth):
    """3 mm wide slot: the 6.35 mm roughing tool does not fit."""
    heights = np.full((N, N), STOCK, dtype=np.float32)
    heights[:, 57:64] = STOCK - depth
    return heights


def max_bite(moves, field, dia):
    """Largest depth the tool centre removes in one cutting move; field is updated."""
    step = SIZE / (N - 1)
    yy, xx = np.mgrid[0:N, 0:N] * step
    bite = 0.0
    for x0, y0, z0, x1, y1, z1, cutting in moves:
        if not cutting:
            continue
        i, j = int(round(y1 / step)), int(round(x1 / step))
        bite = max(bite, field[i, j] - z1)
        mask = (xx - x1) ** 2 + (yy - y1) ** 2 <= (dia / 2.0) ** 2
        field[mask] = np.minimum(field[mask], z1)
    return bite


@pytest.mark.parametrize("depth, extra", [(1.4, 0), (4.0, 2), (6.0, 3)])
def test_finishing_takes_narrow_places_in_steps(depth, extra):
    heights = slot(depth)
    finish = dict(FINISH, stepover=0.5)
    single = toolpath.generate_finish(heights, SIZE, SIZE, STOCK, finish, MACHINE)
    steps = toolpath.generate_finish(heights, SIZE, SIZE, STOCK, finish, MACHINE, rough=ROUGH)
    assert min(m[5] for m in steps.moves) == pytest.approx(-depth, abs=0.01)
    assert steps.L[-len(single.L) + 1:] == single.L[1:], "the last pass is the usual raster"
    levels = {round(m[5], 2) for m in steps.moves[:len(steps.moves) - len(single.moves)] if m[6]}
    assert {-1.5 * k for k in range(1, extra + 1)} <= levels
    assert bool(levels) == bool(extra)
    rough = toolpath.generate_rough(heights, SIZE, SIZE, STOCK, ROUGH, MACHINE)
    left = cut(rough.moves, ROUGH["dia"])
    if depth > toolpath.MAX_FINISH_LOAD:
        assert max_bite(single.moves, left.copy(), FINISH["dia"]) > toolpath.MAX_FINISH_LOAD + 0.5
    assert max_bite(steps.moves, left.copy(), FINISH["dia"]) <= toolpath.MAX_FINISH_LOAD + 0.05


def test_steps_only_where_needed():
    steps = toolpath.generate_finish(slot(4.0), SIZE, SIZE, STOCK, FINISH, MACHINE, rough=ROUGH)
    single = toolpath.generate_finish(slot(4.0), SIZE, SIZE, STOCK, FINISH, MACHINE)
    extra = steps.moves[:len(steps.moves) - len(single.moves)]
    xs = [m[3] for m in extra if m[6]]
    assert xs and min(xs) > 27.0 and max(xs) < 33.0
    wide = toolpath.generate_finish(bowl(8.0), SIZE, SIZE, STOCK, FINISH, MACHINE, rough=ROUGH)
    assert wide.L == toolpath.generate_finish(bowl(8.0), SIZE, SIZE, STOCK, FINISH, MACHINE).L


def test_steps_stay_clear_of_a_clamp():
    from boardcam.relief import keepout
    zones = keepout.normalize([{"x0": 20, "y0": 20, "x1": 35, "y1": 35, "z": 5}])
    heights = slot(4.0)
    steps = toolpath.generate_finish(heights, SIZE, SIZE, STOCK, FINISH, MACHINE, keepouts=zones, rough=ROUGH)
    assert keepout.check(steps.moves, zones, FINISH["dia"] / 2.0) == []
    levels = {round(m[5], 2) for m in steps.moves if m[6]}
    assert {-1.5, -3.0, -4.0} <= levels


def test_warning_text_has_all_parameters():
    """The warning text gets all its parameters in both languages."""
    from boardcam import i18n
    left, share = toolpath.finish_load(slot(4.0), SIZE, SIZE, STOCK, ROUGH, FINISH)
    params = {"left": left, "limit": toolpath.MAX_FINISH_LOAD, "area": share * 100.0, "dia": 6.35, "count": 3}
    for lang in ("en", "ru"):
        text = i18n.t("relief.finish_load", lang, **params)
        assert "4.0" in text and "1.5" in text and "3" in text and "{" not in text
