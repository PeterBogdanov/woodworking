"""Original dragon test picture for Photo To Relief: white = high, black = deep.

Regenerate: python3 tests/fixtures/make_dragon.py tests/fixtures/dragon.png
"""
import math
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 480, 360


def layer(draw_fn, blur, height):
    m = Image.new("L", (W, H), 0)
    draw_fn(ImageDraw.Draw(m))
    a = np.asarray(m, dtype=np.float32) / 255.0
    dome = np.asarray(m.filter(ImageFilter.GaussianBlur(blur)), dtype=np.float32) / 255.0
    return a * (0.35 + 0.65 * dome) * height


def curve(pts, n=40):
    """Catmull-Rom through pts."""
    out = []
    p = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(p) - 2):
        for k in range(n):
            t = k / n
            out.append(tuple(0.5 * ((2 * p[i][j]) + (-p[i - 1][j] + p[i + 1][j]) * t
                     + (2 * p[i - 1][j] - 5 * p[i][j] + 4 * p[i + 1][j] - p[i + 2][j]) * t * t
                     + (-p[i - 1][j] + 3 * p[i][j] - 3 * p[i + 1][j] + p[i + 2][j]) * t ** 3)
                     for j in range(2)))
    out.append(pts[-1])
    return out


def thick(d, pts, w0, w1):
    c = curve(pts)
    for i, (x, y) in enumerate(c):
        r = w0 + (w1 - w0) * i / (len(c) - 1)
        d.ellipse([x - r, y - r, x + r, y + r], fill=255)


spine = [(70, 300), (130, 290), (200, 250), (250, 225), (300, 215), (345, 180), (360, 130), (385, 95)]


def body(d):
    d.ellipse([175, 190, 320, 275], fill=255)                       # torso
    thick(d, spine[4:], 30, 17)                                      # neck
    thick(d, spine[:5], 4, 32)                                       # tail


def head(d):
    d.polygon([(370, 75), (420, 72), (455, 92), (452, 104), (410, 116), (372, 118)], fill=255)
    d.ellipse([360, 70, 405, 122], fill=255)


def horns(d):
    thick(d, [(378, 80), (360, 55), (338, 42)], 7, 2)
    thick(d, [(392, 76), (384, 48), (368, 28)], 7, 2)


def wing(d):
    root = [(235, 215), (290, 205)]
    tips = [(150, 60), (205, 40), (265, 50), (310, 95)]
    d.polygon([root[0], (175, 110), tips[0], (195, 120), tips[1], (240, 120), tips[2],
               (285, 140), tips[3], root[1]], fill=255)


def ribs(d):
    for t in [(150, 60), (205, 40), (265, 50), (310, 95)]:
        thick(d, [(262, 205), t], 6, 2)


def legs(d):
    thick(d, [(210, 255), (200, 290), (215, 318)], 15, 8)
    thick(d, [(290, 255), (300, 292), (318, 316)], 15, 8)
    for x in (205, 215, 225, 310, 320, 330):
        d.ellipse([x - 5, 312, x + 5, 326], fill=255)


def spikes(d):
    c = curve(spine)
    for i in range(30, len(c) - 20, 18):
        x, y = c[i]
        x2, y2 = c[min(i + 2, len(c) - 1)]
        nx, ny = (y - y2), (x2 - x)
        L = math.hypot(nx, ny) or 1
        nx, ny = nx / L, ny / L
        if ny > 0:
            nx, ny = -nx, -ny
        d.polygon([(x - 6 * ny, y + 6 * nx), (x + 16 * nx, y + 16 * ny), (x + 6 * ny, y - 6 * nx)], fill=255)


def tail_tip(d):
    d.polygon([(70, 300), (35, 280), (20, 305), (35, 325)], fill=255)


def eye(d):
    d.ellipse([398, 84, 412, 96], fill=255)


z = np.zeros((H, W), np.float32)
z = np.maximum(z, layer(wing, 10, 0.45))
z = np.maximum(z, layer(ribs, 3, 0.6))
z = np.maximum(z, layer(tail_tip, 6, 0.6))
z = np.maximum(z, layer(spikes, 3, 0.7))
z = np.maximum(z, layer(legs, 8, 0.8))
z = np.maximum(z, layer(body, 22, 1.0))
z = np.maximum(z, layer(horns, 3, 0.85))
z = np.maximum(z, layer(head, 12, 0.95))
z = np.where(layer(eye, 2, 1.0) > 0, z * 0.55, z)                  # eye socket
z = np.asarray(Image.fromarray((z * 255).clip(0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.2)))
Image.fromarray(z).save(sys.argv[1])
