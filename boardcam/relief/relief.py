# -*- coding: utf-8 -*-
"""Карта высот → физический рельеф (высоты в мм + бинарный STL для предпросмотра)."""

import struct

import numpy as np


def heights_mm(heightmap, max_depth, stock_thickness):
    """heightmap (H,W) uint16/float → высоты рельефа в мм (float32, HxW).

    Ярче = выше: v=1 → z=stock_thickness (нет среза), v=0 → z=stock_thickness-max_depth.
    """
    v = np.asarray(heightmap, dtype=np.float32)
    if v.size > 0 and float(v.max()) > 1.0:      # 16-бит (0..65535)
        v = v / 65535.0
    v = np.clip(v, 0.0, 1.0)
    z = float(stock_thickness) - (1.0 - v) * float(max_depth)
    return z.astype(np.float32)


def relief_stl(heightmap, width_mm, height_mm, max_depth, stock_thickness, max_cells=256, origin=(0.0, 0.0, 0.0)):
    """bytes бинарного STL: замкнутый солид (верх=рельеф, дно плоское, 4 вертикальных борта).

    Строка 0 карты лежит на y=0. origin - где стоит угол дна (x=0, y=0, z=0).
    Для сетки STL карта прореживается до ≤ max_cells по большей стороне.
    """
    hm = np.asarray(heightmap, dtype=np.float32)
    if hm.size > 0 and float(hm.max()) > 1.0:
        hm = hm / 65535.0
    hm = np.clip(hm, 0.0, 1.0)

    step = max(1, int(np.ceil(max(hm.shape) / float(max_cells))))
    hm = hm[::step, ::step]
    H, W = hm.shape
    z = (float(stock_thickness) - (1.0 - hm) * float(max_depth)).astype(np.float32)

    x = np.linspace(0.0, float(width_mm), W, dtype=np.float32)
    y = np.linspace(0.0, float(height_mm), H, dtype=np.float32)
    X, Y = np.meshgrid(x, y)                        # (H, W)

    top = np.stack([X, Y, z], axis=-1).reshape(-1, 3)
    bottom = np.stack([X, Y, np.zeros_like(X)], axis=-1).reshape(-1, 3)
    V = np.concatenate([top, bottom], axis=0) + np.asarray(origin, dtype=np.float32)      # (2*H*W, 3)
    NB = H * W

    tris = []

    def push(a, b, c, desired):
        p0, p1, p2 = V[a], V[b], V[c]
        n = np.cross(p1 - p0, p2 - p0)
        if desired is not None and float(np.dot(n, desired)) < 0.0:
            p1, p2 = p2, p1
            n = -n
        n = n / (np.linalg.norm(n) + 1e-12)
        tris.append((n.astype(np.float32), p0.astype(np.float32),
                     p1.astype(np.float32), p2.astype(np.float32)))

    # верх (нормаль +Z) и дно (нормаль -Z)
    for i in range(H - 1):
        for j in range(W - 1):
            a = i * W + j
            b = i * W + j + 1
            c = (i + 1) * W + j + 1
            d = (i + 1) * W + j
            push(a, b, c, (0.0, 0.0, 1.0))
            push(a, c, d, (0.0, 0.0, 1.0))
            push(a + NB, c + NB, b + NB, (0.0, 0.0, -1.0))
            push(a + NB, d + NB, c + NB, (0.0, 0.0, -1.0))

    # борта
    def wall(a_top, b_top, desired):
        for a, b in zip(a_top, b_top):
            push(a, a + NB, b + NB, desired)
            push(a, b + NB, b, desired)

    wall(list(range(0, W - 1)), list(range(1, W)), (0.0, -1.0, 0.0))               # y=0
    wall([(H - 1) * W + j for j in range(W - 1)],
         [(H - 1) * W + j for j in range(1, W)], (0.0, 1.0, 0.0))                 # y=height
    wall([i * W for i in range(H - 1)], [i * W for i in range(1, H)], (-1.0, 0.0, 0.0))   # x=0
    wall([i * W + (W - 1) for i in range(H - 1)],
         [i * W + (W - 1) for i in range(1, H)], (1.0, 0.0, 0.0))                 # x=width

    # бинарная упаковка: 80-байтный заголовок + uint32 кол-во + по 50 байт на треугольник
    out = bytearray(80)
    out += struct.pack('<I', len(tris))
    for n, p0, p1, p2 in tris:
        for v in (n, p0, p1, p2):
            out += struct.pack('<3f', float(v[0]), float(v[1]), float(v[2]))
        out += struct.pack('<H', 0)
    return bytes(out)
