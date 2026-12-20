# -*- coding: utf-8 -*-
"""Keep-out zone clamping for relief toolpaths (machine mm, Z=0 at stock top)."""

import numpy as np


def normalize(zones):
    """Return a copied list of zones with defaults applied."""
    out = []
    for i, zone in enumerate(zones or [], 1):
        item = dict(zone)
        item["kind"] = item.get("kind") or "rect"
        item["z"] = float(item.get("z") or 0.0)
        item["id"] = item.get("id") or ("zone%d" % i)
        out.append(item)
    return out


def distance(zone, x, y):
    """Distance from broadcast points to the zone area: 0 inside/on, else gap to boundary."""
    xa, ya = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
    kind = zone.get("kind") or "rect"

    if kind == "rect":
        dx = np.maximum(np.maximum(zone["x0"] - xa, 0.0), xa - zone["x1"])
        dy = np.maximum(np.maximum(zone["y0"] - ya, 0.0), ya - zone["y1"])
        return np.hypot(dx, dy)

    if kind == "circle":
        return np.maximum(np.hypot(xa - zone["cx"], ya - zone["cy"]) - zone["r"], 0.0)

    if kind == "polygon":
        pts = np.asarray(zone["points"], dtype=float)
        inside = np.zeros(xa.shape, dtype=bool)
        best = np.full(xa.shape, np.inf)
        for i in range(len(pts)):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % len(pts)]

            # Even-odd ray casting, vectorized over points.
            cond = (ay > ya) != (by > ya)
            dy_edge = by - ay
            safe = np.where(cond, dy_edge, 1.0)
            xint = ax + (bx - ax) * (ya - ay) / safe
            inside ^= cond & (xa < xint)

            # Distance to the edge segment.
            vx, vy = bx - ax, by - ay
            wx, wy = xa - ax, ya - ay
            len2 = vx * vx + vy * vy
            if len2 == 0.0:
                d = np.hypot(wx, wy)
            else:
                t = np.clip((wx * vx + wy * vy) / len2, 0.0, 1.0)
                d = np.hypot(wx - t * vx, wy - t * vy)
            best = np.minimum(best, d)
        return np.where(inside, 0.0, best)

    return np.full(xa.shape, np.inf)


def blocked(zones, x, y, radius):
    """True where any zone is closer than radius to the broadcast points."""
    xa, ya = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
    out = np.zeros(xa.shape, dtype=bool)
    for zone in zones or []:
        out |= distance(zone, xa, ya) < (radius + 1e-9)
    return out


def max_height(zones):
    """Highest keep-out clamp height, 0.0 when there are no zones."""
    zs = normalize(zones)
    return max((zone["z"] for zone in zs), default=0.0)


def check(moves, zones, radius, samples_per_mm=2.0):
    """Return at most one keep-out violation error per zone, at the first bad sample."""
    zs = normalize(zones)
    if not zs:
        return []

    errors = []
    for zone in zs:
        zone_z = zone["z"]
        for mv in moves or []:
            x0, y0, z0, x1, y1, z1 = mv[:6]
            # A pure vertical lift cannot create a new collision (its start point
            # was reached by the previous move), and the first move of a program
            # starts from the fictitious GCode origin (0, 0, 0): skip both.
            if abs(x1 - x0) < 1e-9 and abs(y1 - y0) < 1e-9 and z1 >= z0:
                continue
            length = float(np.hypot(x1 - x0, y1 - y0))
            n = max(2, int(np.ceil(length * samples_per_mm)) + 1)
            t = np.linspace(0.0, 1.0, n)
            xs = x0 + (x1 - x0) * t
            ys = y0 + (y1 - y0) * t
            zsamp = z0 + (z1 - z0) * t

            d = distance(zone, xs, ys)
            viol = (d < radius - 1e-6) & (zsamp < zone_z - 1e-6)
            if np.any(viol):
                i = int(np.argmax(viol))
                errors.append({
                    "code": "relief.keepout",
                    "params": {
                        "id": zone["id"],
                        "x": round(float(xs[i]), 3),
                        "y": round(float(ys[i]), 3),
                        "z": round(float(zsamp[i]), 3),
                    },
                })
                break
    return errors
