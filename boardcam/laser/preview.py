# -*- coding: utf-8 -*-
"""Picture of a laser program: burnt lines by kind, moves with the beam off, travel, clamps."""

import math
from xml.sax.saxutils import escape, quoteattr

import shapely

from .. import i18n
from .lint import zone_gap, zone_shape

COLORS = {"cut": "#d11a1a", "line": "#7a3b00", "fill": "#5a3a16", "label": "#0a5bd0"}
MAX_FILL = 6000             # moves of a fill that are drawn


def picture(moves, chains, width, height, thick, module, zones=(), title="", lang=None):
    """data-mm-x0, data-mm-y0, data-mm-k: where X0 Y0 of the blank lies and units per mm, as in preview.topview."""
    k = max(min(760.0 / width, 520.0 / height), 0.02)
    pad, head = 30.0, 50.0
    W, H = width * k + 2 * pad, height * k + head + pad

    def T(x, y):
        return "%.2f,%.2f" % (pad + x * k, head + (height - y) * k)

    o = ['<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f" data-mm-x0="%.2f"'
         ' data-mm-y0="%.2f" data-mm-k="%g" data-blank="%g %g %g">' % (W, H, W, H, pad, head + height * k, k, width, height, thick),
         '<rect width="100%" height="100%" fill="#f7f2e8"/>',
         '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#ead9bd" stroke="#999" stroke-dasharray="6,4"/>'
         % (pad, head, width * k, height * k)]

    burnt, off, travel = {}, [], []
    ends = [start for _, start in chains[1:]] + [len(moves)]
    fill = sum(end - start for (kind, start), end in zip(chains, ends) if kind == "fill")
    stride, row = int(math.ceil(fill / float(MAX_FILL))) or 1, 0
    for (kind, start), end in zip(chains, ends):
        if kind == "fill":
            row += 1
            if row % stride:
                continue
        last = None
        for i in range(start, end):
            x0, y0, x1, y1, s, feed = moves[i]
            if feed is None:
                if i:                                # the first move starts from an unknown place
                    travel.append("M%s L%s" % (T(x0, y0), T(x1, y1)))
                last = None
                continue
            path = burnt.setdefault(kind, []) if s else off
            path.append(("L%s" % T(x1, y1)) if last is path else "M%s L%s" % (T(x0, y0), T(x1, y1)))
            last = path
    for name, path, style in ([("travel", travel, 'stroke="#8aa0b8" stroke-width="0.6" stroke-dasharray="4,4"'),
                               ("off", off, 'stroke="#1ca0c8" stroke-width="0.8" opacity="0.4"')]
                              + [(kind, d, 'stroke="%s" stroke-width="1.1"' % COLORS[kind]) for kind, d in burnt.items()]):
        if path:
            o.append('<path class="laser-%s" d="%s" fill="none" %s/>' % (name, " ".join(path), style))
    if zones:
        o.append('<defs><pattern id="ko-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 '<line x1="0" y1="0" x2="0" y2="6" stroke="#ff9500" stroke-width="2"/></pattern></defs><g id="keepouts">')
        for zone in zones:
            area = zone_shape(zone)
            for geom, style in ((area.buffer(zone_gap(zone, module)), 'fill="#ff9500" fill-opacity="0.10"'),
                                (area, 'fill="url(#ko-hatch)" stroke="#ff9500" stroke-width="1.2"')):
                for p in shapely.get_parts(geom):
                    if p.geom_type == "Polygon":
                        o.append('<path d="M %s Z" data-id=%s %s/>' % (" L ".join(T(*c) for c in p.exterior.coords[:-1]),
                                                                       quoteattr(str(zone["id"])), style))
        o.append("</g>")
    legend = i18n.t("laser.preview.legend", lang)
    for y, size, color, text in ((20, 13, "#222", title), (38, 11, "#666", legend)):
        size = min(size, (W - 24) / (0.62 * max(len(text), 1)))
        o.append('<text x="12" y="%d" font-family="monospace" font-size="%.1f" fill="%s">%s</text>' % (y, size, color, escape(text)))
    o.append("</svg>")
    return "\n".join(o)
