# -*- coding: utf-8 -*-
"""Design turned by a quarter turn and moved: parts laid out on a common sheet.

The geometry is turned before planning, so every rule and check sees the real part.
A quarter turn counter-clockwise is exact: (x, y) -> (-y, x)."""

import numpy as np

from ..geometry.region import Region
from .model import Design, Engraving, Groove, Hole, Outline, Pocket


def turn(p, angle):
    """Point p = (x, y, ...) turned about the origin; angle is a multiple of 90 degrees."""
    x, y = p[0], p[1]
    k = int(round(angle / 90.0))
    if abs(angle - 90.0 * k) > 1e-9:
        raise ValueError("angle must be a multiple of 90, got %r" % (angle,))
    x, y = ((x, y), (-y, x), (-x, -y), (y, -x))[k % 4]
    return (x, y) + tuple(p[2:])


class _Move(object):
    def __init__(self, angle, dx=0.0, dy=0.0):
        self.angle, self.dx, self.dy = angle, dx, dy

    def point(self, p):
        x, y = turn(p, self.angle)
        return (x + self.dx, y + self.dy)

    def ring(self, ring):
        return [self.point(p) for p in ring]

    def region(self, r):
        return Region(self.ring(r.outer), [self.ring(h) for h in r.holes])

    def pocket(self, p, prefix=""):
        return Pocket(prefix + p.id, [self.region(r) for r in p.regions], p.depth, p.floor_fillet_r, p.ref)

    def hole(self, h, prefix=""):
        return Hole(prefix + h.id, self.point(h.center), h.dia, h.through, h.depth)

    def groove(self, g, prefix="", sag=0.01):
        if g.kind == "circle" and not (self.dx or self.dy):
            return Groove(prefix + g.id, "circle", g.dia, None, g.depth, g.tool_corner_r)
        return Groove(prefix + g.id, "polygon", None, self.ring(g.centerline(sag)), g.depth, g.tool_corner_r)

    def engraving(self, e, prefix=""):
        return Engraving(prefix + e.id, e.text, [self.region(r) for r in e.regions], e.font, e.family, e.file, e.notes,
                         e.depth, e.inlay)


def on_blank(design, blank, angle=0):
    """The same part turned by angle, planned on another blank. The origin stays the origin of the part."""
    m = _Move(angle)
    outline = design.outline
    if outline.kind == "polygon":
        outline = Outline("polygon", region=m.region(outline.region))
    return Design(design.shape, design.variant, blank, design.thick, outline,
                  [m.pocket(p) for p in design.pockets], [m.hole(h) for h in design.holes],
                  [m.groove(g) for g in design.grooves], design.derived, design.messages, design.source,
                  design.schema, design.units, [m.engraving(e) for e in design.engravings])


def features_at(design, dx, dy, prefix=""):
    """Pockets, holes, grooves and engravings of a part moved by (dx, dy); ids get the prefix."""
    m = _Move(0, dx, dy)
    return ([m.pocket(p, prefix) for p in design.pockets], [m.hole(h, prefix) for h in design.holes],
            [m.groove(g, prefix) for g in design.grooves], [m.engraving(e, prefix) for e in design.engravings])


def triangles(tris, angle=0, dx=0.0, dy=0.0, shift=(0.0, 0.0, 0.0)):
    """STL triangles -> array (n, 3, 3): shift is taken off first (a mesh that is not centred), then turned and moved."""
    x, y, z = np.moveaxis(np.asarray(tris, float).reshape(-1, 3, 3), 2, 0)
    x, y = turn((x - shift[0], y - shift[1]), angle)
    return np.stack([x + dx, y + dy, z - shift[2]], axis=2)
