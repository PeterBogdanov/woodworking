# -*- coding: utf-8 -*-
"""Плоское превью сверху (SVG): заготовка, контур, карманы, траектории по ролям."""

from .. import VERSION, full_version, i18n
from xml.sax.saxutils import quoteattr, escape

COLORS = {'rough': '#ff3b30', 'finish': '#0a84ff', 'profile': '#22a04a', 'groove': '#b060d0', 'surface': '#999'}


def topview_svg(design, pockets, paths, scale=1.7, title=None, lang=None, keepouts=None, clearance=None):
    """pockets - карманы CAM (с .rings); paths - [(роль, [(x,y),...]), ...]."""
    blank = design.blank
    W = blank.size_x * scale + 120
    H = blank.size_y * scale + 120
    cx, cy = W / 2.0 + 10, H / 2.0 + 10

    def T(p):
        return (cx + p[0] * scale, cy - p[1] * scale)

    o = ['<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f">' % (W, H, W, H),
         '<rect width="100%" height="100%" fill="#f7f2e8"/>']
    bx, by = blank.size_x / 2.0, blank.size_y / 2.0
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#999" stroke-dasharray="6,4"/>'
             % (cx - bx * scale, cy - by * scale, 2 * bx * scale, 2 * by * scale))
    if design.outline.kind == 'circle':
        o.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="#c9a271" stroke="#8a6a42" stroke-width="1.5"/>'
                 % (cx, cy, design.outline.dia / 2 * scale))
    else:
        d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in design.outline.region.outer) + " Z"
        o.append('<path d="%s" fill="#c9a271" stroke="#8a6a42" stroke-width="1.5"/>' % d)
    if blank.origin == 'corner':
        o.append('<circle cx="%.1f" cy="%.1f" r="5" fill="#d00"/>' % (cx - bx * scale, cy + by * scale))
        o.append('<text x="%.1f" y="%.1f" font-family="monospace" font-size="12" fill="#d00">%s</text>'
                 % (cx - bx * scale + 8, cy + by * scale - 8, i18n.t("preview.origin_label", lang)))
    for pk in pockets:
        d = " ".join("M " + " L ".join("%.2f,%.2f" % T(p) for p in ring) + " Z" for ring in pk.rings)
        o.append('<path d="%s" fill="#a97e4c" stroke="#6f5127" stroke-width="1" fill-rule="evenodd"/>' % d)
    if clearance:
        path, half_width_mm = clearance
        band_w = 2 * half_width_mm * scale
        d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in path) + " Z"
        o.append('<g id="keepout-clearance"><path d="%s" fill="none" stroke="#ff9500" stroke-opacity="0.18" stroke-width="%.1f" stroke-linejoin="round"/></g>' % (d, band_w))
    if keepouts:
        o.append('<defs><pattern id="ko-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#ff9500" stroke-width="2"/></pattern></defs>')
        o.append('<g id="keepouts">')
        for zone in keepouts:
            ring = zone["ring"]
            status = zone.get("status")
            zid = str(zone.get("id", ""))
            z = float(zone.get("z", 0.0))
            d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in ring) + " Z"
            if status in ("over_part", "over_profile"):
                style = 'fill="#ff3b30" fill-opacity="0.55" stroke="#cc0000" stroke-width="1.5"'
            else:
                style = 'fill="url(#ko-hatch)" stroke="#ff9500" stroke-width="1.2"'
            o.append('<path d="%s" class="ko ko-%s" data-id=%s %s/>' % (d, status or "unknown", quoteattr(zid), style))
            # Calculate centroid
            x_coords = [p[0] for p in ring]
            y_coords = [p[1] for p in ring]
            mx = sum(x_coords) / len(x_coords)
            my = sum(y_coords) / len(y_coords)
            tx, ty = T((mx, my))
            o.append('<text x="%.2f" y="%.2f" font-family="monospace" font-size="10" fill="#7a3b00" text-anchor="middle">%s z=%.0f</text>' % (tx, ty, escape(zid), z))
        o.append('</g>')
    for kind, pts in paths:
        if len(pts) < 2:
            continue
        step = max(1, len(pts) // 3000)
        d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in pts[::step])
        o.append('<path d="%s" fill="none" stroke="%s" stroke-width="0.5" opacity="0.8"/>' % (d, COLORS.get(kind, '#000')))
    o.append('<text x="14" y="22" font-family="monospace" font-size="13" fill="#222">%s</text>'
             % i18n.t("preview.title", lang, version=full_version(),
                      title=title or "%s / %s" % (design.shape, design.source.get("preset") or "")))
    y = 40
    for role, col in COLORS.items():
        if any(k == role for k, _ in paths):
            o.append('<text x="14" y="%d" font-family="monospace" font-size="11" fill="%s">%s</text>' % (y, col, role))
            y += 15
    if keepouts:
        o.append('<text x="14" y="%d" font-family="monospace" font-size="11" fill="#ff9500">%s</text>' % (y, i18n.t("preview.keepout_label", lang)))
    o.append('</svg>')
    return "\n".join(o)


def preview_paths(plan, pockets, design, cfg):
    """Траектории для превью: дуги растра и обходы - каждая отдельной линией."""
    from ..geometry.polyline import arc_points
    paths = []
    tr, tf = plan.tools.get('rough'), plan.tools.get('finish')
    for pk in pockets:
        if tr:
            for pl in pk.plan_raster(tr['dia'] / 2, cfg.wall_allow, tr['stepover']).paths(0.05):
                paths.append(('rough', pl))
        if tf:
            for pl in pk.plan_raster(tf['dia'] / 2, 0.0, tf['stepover']).paths(0.05):
                paths.append(('finish', pl))
            for run in pk.contour_runs(tf['dia'] / 2.0)[0]:
                paths.append(('finish', run))
    return paths
