# -*- coding: utf-8 -*-
"""Время программы с учётом ускорений: разгон, торможение перед углами, быстрые ходы.

Скорость на стыке отрезков ограничена как у контроллеров с junction deviation: чем острее угол,
тем медленнее. Дальше проход назад и вперёд по списку, чтобы хватало пути на торможение и разгон.
Числа станка - блок motion в data/machine.json."""

import numpy as np


class Machine:
    """Ускорения (мм/с2) и быстрые ходы (мм/мин) станка."""

    def __init__(self, machine):
        motion = {}
        if machine is not None:
            motion = machine.get("motion", {}) or {}
        self.accel_xy = float(motion.get("accel_xy", 500.0))
        self.accel_z = float(motion.get("accel_z", 250.0))
        self.rapid_xy = float(motion.get("rapid_xy", 10000.0))
        self.rapid_z = float(motion.get("rapid_z", 3000.0))
        self.corner = float(motion.get("corner", 0.05))


def durations(moves, feeds, m):
    """Время каждого перемещения, с. moves - из GCode.moves, feeds - подачи в мм/мин, None = быстрый ход."""
    n = len(moves)
    if n != len(feeds):
        raise ValueError("moves and feeds must have the same length")
    if n == 0:
        return np.empty(0, dtype=np.float64)

    if isinstance(m, dict):
        m = Machine(m)

    arr = np.asarray(moves, dtype=np.float64)
    d = arr[:, 3:6] - arr[:, 0:3]
    length = np.sqrt(np.einsum("ij,ij->i", d, d))
    moving = length > 0.0
    count = int(np.count_nonzero(moving))
    if count == 0:
        return np.zeros(n, dtype=np.float64)

    d = d[moving]
    length = length[moving]
    unit = d / length[:, None]
    ux = unit[:, 0]
    uy = unit[:, 1]
    uz = unit[:, 2]
    sxy = np.sqrt(ux * ux + uy * uy)
    az = np.abs(uz)

    acc_xy = m.accel_xy
    acc_z = m.accel_z
    rapid_xy_s = m.rapid_xy / 60.0
    rapid_z_s = m.rapid_z / 60.0
    corner = m.corner

    acc_xy_lim = np.full(count, np.inf, dtype=np.float64)
    mask_xy = sxy > 0.0
    acc_xy_lim[mask_xy] = acc_xy / sxy[mask_xy]

    acc_z_lim = np.full(count, np.inf, dtype=np.float64)
    mask_z = az > 0.0
    acc_z_lim[mask_z] = acc_z / az[mask_z]
    accel = np.minimum(acc_xy_lim, acc_z_lim)

    v_xy_cap = np.full(count, np.inf, dtype=np.float64)
    v_xy_cap[mask_xy] = rapid_xy_s / sxy[mask_xy]

    v_z_cap = np.full(count, np.inf, dtype=np.float64)
    v_z_cap[mask_z] = rapid_z_s / az[mask_z]
    v_cap = np.minimum(v_xy_cap, v_z_cap)

    feed_obj = np.asarray(feeds, dtype=object)[moving]
    rapid = np.equal(feed_obj, None)
    feed_speed = np.full(count, np.inf, dtype=np.float64)
    nonrapid = ~rapid
    if np.any(nonrapid):
        feed_speed[nonrapid] = feed_obj[nonrapid].astype(np.float64) / 60.0

    target = np.minimum(feed_speed, v_cap)
    target_sq = target * target

    v2 = np.zeros(count + 1, dtype=np.float64)
    if count > 1:
        dot = np.einsum("ij,ij->i", unit[:-1], unit[1:])
        dot = np.clip(dot, -1.0, 1.0)
        # cos_theta = -dot, so sin_half = sqrt(0.5 * (1 + dot))
        sin_half = np.sqrt(np.maximum(0.0, 0.5 * (1.0 + dot)))
        denom = 1.0 - sin_half
        limit = np.full(count - 1, np.inf, dtype=np.float64)
        ok = denom > 1e-12
        a_joint = np.minimum(accel[:-1], accel[1:])
        limit[ok] = (
            a_joint[ok] * corner * sin_half[ok] / denom[ok]
        )
        v2[1:-1] = np.minimum(
            limit, np.minimum(target_sq[:-1], target_sq[1:])
        )

    v2_list = v2.tolist()
    a_list = accel.tolist()
    l_list = length.tolist()

    # Backward pass.
    for i in range(count - 1, -1, -1):
        cap = v2_list[i + 1] + 2.0 * a_list[i] * l_list[i]
        if v2_list[i] > cap:
            v2_list[i] = cap

    # Forward pass.
    for i in range(count):
        cap = v2_list[i] + 2.0 * a_list[i] * l_list[i]
        if v2_list[i + 1] > cap:
            v2_list[i + 1] = cap

    v2 = np.asarray(v2_list, dtype=np.float64)
    v0_sq = v2[:-1]
    v1_sq = v2[1:]
    v0 = np.sqrt(np.maximum(v0_sq, 0.0))
    v1 = np.sqrt(np.maximum(v1_sq, 0.0))

    d_acc = (target_sq - v0_sq) / (2.0 * accel)
    d_dec = (target_sq - v1_sq) / (2.0 * accel)
    d_cruise = length - d_acc - d_dec

    v_safe = np.where(target > 0.0, target, 1.0)
    t_trap = (
        (target - v0) / accel
        + (target - v1) / accel
        + d_cruise / v_safe
    )

    v_peak_sq = accel * length + 0.5 * (v0_sq + v1_sq)
    v_peak = np.sqrt(np.maximum(v_peak_sq, 0.0))
    t_tri = (2.0 * v_peak - v0 - v1) / accel

    times = np.where(d_cruise >= 0.0, t_trap, t_tri)
    zero_target = target <= 0.0
    if np.any(zero_target):
        times[zero_target] = np.inf

    out = np.zeros(n, dtype=np.float64)
    out[moving] = times
    return out


def total(moves, feeds, m):
    """Время всех перемещений, с."""
    return float(np.sum(durations(moves, feeds, m), dtype=np.float64))
