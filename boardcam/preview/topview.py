# -*- coding: utf-8 -*-
"""Плоское превью сверху (SVG): заготовка, контур, карманы, траектории по ролям."""

from .. import VERSION, full_version, i18n
from xml.sax.saxutils import quoteattr, escape

COLORS = {'rough': '#ff3b30', 'finish': '#0a84ff', 'profile': '#22a04a', 'groove': '#b060d0', 'rest': '#ff9500', 'clear': '#7a5cff', 'engrave': '#d02090', 'surface': '#999'}


def topview_svg(design, pockets, paths, scale=1.7, title=None, lang=None, keepouts=None, clearance=None,
                parts=None):
    """pockets - карманы CAM (с .rings); paths - [(роль, [(x,y),...]), ...];
    parts - [(подпись, контур)] листа с разными деталями: рисуются вместо контура дизайна."""
    blank = design.blank
    W = blank.size_x * scale + 120
    H = blank.size_y * scale + 120
    cx, cy = W / 2.0 + 10, H / 2.0 + 10
    x0, y0, x1, y1 = design.outline.bbox()

    def T(p):
        return (cx + p[0] * scale, cy - p[1] * scale)

    # data-mm-*: where blank-corner machine X0 Y0 lies in svg units and svg units per mm,
    # so the UI can overlay editable keep-out zones (they use blank-corner coords).
    o = ['<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f"'
         ' data-mm-x0="%.2f" data-mm-y0="%.2f" data-mm-k="%g" data-part="%g %g %g" data-blank="%g %g %g">'
         % (W, H, W, H, cx - blank.size_x / 2.0 * scale, cy + blank.size_y / 2.0 * scale, scale,
            round(x1 - x0, 1), round(y1 - y0, 1), design.thick, blank.size_x, blank.size_y, blank.thick),
         '<rect width="100%" height="100%" fill="#f7f2e8"/>']
    o.append('<defs><marker id="ax-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#d00"/></marker></defs>')
    bx, by = blank.size_x / 2.0, blank.size_y / 2.0
    o.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#999" stroke-dasharray="6,4"/>'
             % (cx - bx * scale, cy - by * scale, 2 * bx * scale, 2 * by * scale))


    if parts:
        for _, ring in parts:
            d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in ring) + " Z"
            o.append('<path d="%s" class="part" fill="#c9a271" stroke="#8a6a42" stroke-width="1.5"/>' % d)
    elif design.outline.kind == 'circle':
        o.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="#c9a271" stroke="#8a6a42" stroke-width="1.5"/>'
                 % (cx, cy, design.outline.dia / 2 * scale))
    else:
        d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in design.outline.region.outer) + " Z"
        o.append('<path d="%s" fill="#c9a271" stroke="#8a6a42" stroke-width="1.5"/>' % d)
    if blank.origin == 'corner':
        o.append('<circle cx="%.1f" cy="%.1f" r="5" fill="#d00"/>' % (cx - bx * scale, cy + by * scale))
        o.append('<text x="%.1f" y="%.1f" font-family="monospace" font-size="12" fill="#d00">%s</text>'
                 % (cx - bx * scale + 8, cy + by * scale + 16, i18n.t("preview.origin_label", lang)))

    for pk in pockets:
        d = " ".join("M " + " L ".join("%.2f,%.2f" % T(p) for p in ring) + " Z" for ring in pk.rings)
        o.append('<path d="%s" fill="#a97e4c" stroke="#6f5127" stroke-width="1" fill-rule="evenodd"/>' % d)
    for e in getattr(design, "engravings", ()):
        d = " ".join("M " + " L ".join("%.2f,%.2f" % T(p) for p in ring) + " Z" for r in e.regions for ring in r.rings())
        if d:
            o.append('<path d="%s" class="engrave" fill="#5a3a16" fill-rule="evenodd"/>' % d)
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
            # Label centred above the zone, clear of the X0Y0 marker in the corner
            pts = [T(p) for p in ring]
            tx = sum(p[0] for p in pts) / len(pts)
            ty = min(p[1] for p in pts) - 4
            o.append('<text x="%.2f" y="%.2f" font-family="monospace" font-size="10" fill="#7a3b00" text-anchor="middle">%s z=%.0f</text>' % (tx, ty, escape(zid), z))
        o.append('</g>')
    for kind, pts in paths:
        if len(pts) < 2:
            continue
        step = max(1, len(pts) // 3000)
        d = "M " + " L ".join("%.2f,%.2f" % T(p) for p in pts[::step])
        o.append('<path d="%s" fill="none" stroke="%s" stroke-width="0.5" opacity="0.8"/>' % (d, COLORS.get(kind, '#000')))

    for label, ring in parts or ():
        x, y = T(((min(p[0] for p in ring) + max(p[0] for p in ring)) / 2.0, (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2.0))
        o.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="monospace" font-size="14" font-weight="bold" fill="#222" '
                 'stroke="#fff" stroke-width="3" paint-order="stroke">%s</text>' % (x, y, escape(label)))

    # Machine axis arrows on top: X to the right, Y away from the operator
    if blank.origin == 'corner':
        ox, oy = cx - bx * scale, cy + by * scale
    else:
        ox, oy = cx, cy
    o.append('<g id="axes">')
    o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#d00" stroke-width="1.5" marker-end="url(#ax-arrow)"/>' % (ox, oy, ox + 40, oy))
    o.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#d00" stroke-width="1.5" marker-end="url(#ax-arrow)"/>' % (ox, oy, ox, oy - 40))
    o.append('<text x="%.1f" y="%.1f" font-family="monospace" font-size="12" font-weight="bold" fill="#d00">X</text>' % (ox + 46, oy + 4))
    o.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="monospace" font-size="12" font-weight="bold" fill="#d00">Y</text>' % (ox - 4, oy - 46))
    o.append('</g>')

    operator_text = "\u2193 " + i18n.t("preview.operator", lang)
    o.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-family="monospace" font-size="11" fill="#666">%s</text>' % (cx, cy + by * scale + 34, escape(operator_text)))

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
    for _, _, letters in plan.engravings:
        for chains in letters:
            paths.extend(('engrave', [(x, y) for x, y, _ in c]) for c in chains)
    for floors in getattr(plan, "floors", {}).values():
        paths.extend(('clear', line) for f in floors for line in f.lines)
    return paths
