# -*- coding: utf-8 -*-
"""Result-preview rendering for relief machining.

The preview image always covers the *whole blank* (not only the machined
rectangle), so keep-out clamp zones that lie partly or completely outside the
relief area stay visible in the result picture.  Zones are drawn as orange
hatched areas (solid orange on diagonal stripes, 50 % orange elsewhere), and
when a clearance is given a translucent yellow band is drawn around every
zone: that band is the strip the tool (cutter radius / clearance) must stay
out of.  A dark brown outline marks the zone boundaries.
"""

import numpy as np

from . import keepout


def grid_size(blank_w, blank_h, px, max_side=1200):
    """Return (rows, cols, px) for a blank preview image.

    ``px`` is the requested mm per pixel; it is increased when the longer
    blank side would need more than ``max_side`` pixels.
    """
    px = float(px)
    if not np.isfinite(px) or px <= 0.0:
        px = 1.0
    span = max(float(blank_w), float(blank_h))
    if max_side and max_side > 0 and span > 0.0 and span / px > max_side:
        px = span / float(max_side)
    rows = max(1, int(np.ceil(float(blank_h) / px)))
    cols = max(1, int(np.ceil(float(blank_w) / px)))
    return rows, cols, float(px)


def blank_heights(machined, width, height, ox, oy, blank_w, blank_h, stock,
                  max_side=1200):
    """Resample the machined relief onto a canvas covering the whole blank.

    ``machined`` is a (mh, mw) float array of heights: row 0 is the top of the
    relief (y = oy + height) and column 0 is x = ox.  Untouched blank outside
    the relief rectangle keeps the ``stock`` height.  Returns
    (canvas float32 (rows, cols), px).
    """
    arr = None
    if machined is not None:
        a = np.asarray(machined, dtype=np.float32)
        if a.ndim == 2 and a.size > 0:
            arr = a

    if arr is not None:
        mh, mw = arr.shape
        req = min(float(width) / max(mw, 1), float(height) / max(mh, 1))
    else:
        mh = mw = 0
        req = 1.0
    if not np.isfinite(req) or req <= 0.0:
        req = 1.0

    rows, cols, px = grid_size(blank_w, blank_h, req, max_side)
    canvas = np.full((rows, cols), float(stock), dtype=np.float32)

    if arr is None or width <= 0.0 or height <= 0.0:
        return canvas, px

    # Pixel centres, image row 0 at the top of the blank (y = blank_h).
    xs = (np.arange(cols, dtype=np.float64) + 0.5) * px
    ys = float(blank_h) - (np.arange(rows, dtype=np.float64) + 0.5) * px
    X = xs[None, :]
    Y = ys[:, None]

    inside = ((X >= ox) & (X <= ox + width) &
              (Y >= oy) & (Y <= oy + height))

    c = np.floor((X - ox) / width * mw).astype(np.int64)
    np.clip(c, 0, mw - 1, out=c)
    r = np.floor((oy + height - Y) / height * mh).astype(np.int64)
    np.clip(r, 0, mh - 1, out=r)

    r_idx, c_idx = np.broadcast_arrays(r, c)
    vals = arr[r_idx, c_idx]
    canvas = np.where(inside, vals, canvas).astype(np.float32)
    return canvas, px


def hillshade(z):
    """Return a grayscale hillshade (uint8) of the height array ``z``."""
    z = np.asarray(z, dtype=np.float64)
    if z.size == 0:
        return np.zeros(z.shape, dtype=np.uint8)
    if z.ndim != 2:
        z = np.atleast_2d(z)
    rows, cols = z.shape
    if rows < 2 or cols < 2:
        # np.gradient needs at least two samples per axis.
        return np.full((rows, cols), 200, dtype=np.uint8)

    gy, gx = np.gradient(z)
    light = np.array([-0.5, -0.5, 0.75], dtype=np.float64)
    light /= np.linalg.norm(light)

    nx = -gx
    ny = -gy
    shade = (nx * light[0] + ny * light[1] + light[2]) / np.sqrt(
        nx * nx + ny * ny + 1.0)

    mn = float(shade.min())
    mx = float(shade.max())
    if mx - mn < 1e-6:
        return np.full((rows, cols), 200, dtype=np.uint8)

    out = (shade - mn) / (mx - mn)
    return np.clip(np.rint(out * 255.0), 0.0, 255.0).astype(np.uint8)


def render(canvas, px, blank_h, zones, clearance=0.0):
    """Render an RGB preview of the blank with keep-out zones.

    Paint order: clearance bands first, then zone interiors (hatched orange),
    then outlines, so inside/outline always win over another zone's band.
    """
    z = np.asarray(canvas, dtype=np.float64)
    if z.ndim != 2:
        z = np.atleast_2d(z)
    rows, cols = z.shape

    gray = hillshade(z)
    base = np.repeat(gray[:, :, None], 3, axis=2).astype(np.float64)
    img = base.copy()

    zones = list(zones or [])
    if not zones or rows == 0 or cols == 0:
        return np.clip(np.rint(img), 0.0, 255.0).astype(np.uint8)

    px = float(px)
    if not np.isfinite(px) or px <= 0.0:
        px = 1.0

    X = ((np.arange(cols, dtype=np.float64) + 0.5) * px)[None, :]
    Y = (float(blank_h) - (np.arange(rows, dtype=np.float64) + 0.5) * px)[:, None]

    orange = np.array([255.0, 149.0, 0.0])
    yellow = np.array([255.0, 214.0, 10.0])
    outline_color = np.array([122.0, 59.0, 0.0])

    I = np.arange(rows)[:, None]
    J = np.arange(cols)[None, :]
    stripe = max(2, int(round(3.0 / px)))
    hatch = (((I + J) // stripe) % 2) == 0

    dists = [keepout.distance(zone, X, Y) for zone in zones]

    clearance = float(clearance or 0.0)
    if clearance > 0.0:
        band = np.zeros((rows, cols), dtype=bool)
        for d in dists:
            band |= (d > 0.0) & (d < clearance)
        if np.any(band):
            img[band] = img[band] * 0.7 + yellow * 0.3

    inside_any = np.zeros((rows, cols), dtype=bool)
    for d in dists:
        inside_any |= (d <= 0.0)
    if np.any(inside_any):
        soft = inside_any & ~hatch
        hard = inside_any & hatch
        if np.any(soft):
            # Blend from the unbanded hillshade so the interior clearly wins.
            img[soft] = base[soft] * 0.5 + orange * 0.5
        if np.any(hard):
            img[hard] = orange

    outline = np.zeros((rows, cols), dtype=bool)
    for d in dists:
        inside = d <= 0.0
        if not np.any(inside):
            continue
        # Edge padding treats missing neighbours as inside, so a zone that
        # touches the image border gets no artificial outline there.
        pad = np.pad(inside, 1, mode="edge")
        core = (pad[:-2, 1:-1] & pad[2:, 1:-1] &
                pad[1:-1, :-2] & pad[1:-1, 2:])
        outline |= inside & ~core
    if np.any(outline):
        img[outline] = outline_color

    return np.clip(np.rint(img), 0.0, 255.0).astype(np.uint8)


def machined_preview(machined, width, height, ox, oy, blank_w, blank_h, stock,
                     zones, clearance=0.0, max_side=1200):
    """Render the full-blank preview of a machined relief with keep-out zones."""
    canvas, px = blank_heights(
        machined, width, height, ox, oy, blank_w, blank_h, stock,
        max_side=max_side)
    return render(canvas, px, blank_h, zones, clearance=clearance)
