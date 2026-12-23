# -*- coding: utf-8 -*-
"""Карта работы (job_sheet.md): что положить на станок, в каком порядке, чем и с каким нулём."""

from .. import VERSION, full_version, i18n


def job_sheet(design, plan, files, verdict, ctx, lang=None, parts=None):
    """parts - детали листа (словари для строки sheet.part_line); без них на заготовке одна деталь по центру."""
    verdict_text = i18n.t("report.verdict." + verdict, lang)
    ok_text = i18n.t("report.verdict.ok", lang)
    L = []
    L.append(i18n.t("sheet.title", lang, job=(ctx.get("job") or "%s / %s" % (design.shape, design.source.get("preset")))))
    L.append("")
    L.append(i18n.t("sheet.meta", lang, version=full_version(), osc=ctx.get("openscad_version", "?"),
                    stamp=ctx.get("stamp"), verdict=verdict_text))
    L.append("")
    b = design.blank
    L.append(i18n.t("sheet.blank_header", lang))
    L.append("")
    L.append(i18n.t("sheet.blank_parts" if parts else "sheet.blank", lang, x=b.size_x, y=b.size_y, z=b.thick, n=len(parts or ())))
    L.append("- %s." % ctx["zero"])
    if not parts:
        L.append(i18n.t("sheet.center", lang,
                        x=b.size_x / 2.0 if b.origin == "corner" else 0.0,
                        y=b.size_y / 2.0 if b.origin == "corner" else 0.0))
    for p in parts or ():
        L.append(i18n.t("sheet.part_line", lang, **p))
    if not parts and design.outline.kind == "circle":
        L.append(i18n.t("sheet.part_circle", lang, dia=design.outline.dia, thick=design.thick))
    elif not parts:
        x0, y0, x1, y1 = design.outline.bbox()
        L.append(i18n.t("sheet.part_polygon", lang, w=x1 - x0, h=y1 - y0, thick=design.thick))
    L.append(i18n.t("sheet.material", lang, material=ctx.get("material", "-")))
    L.append("")
    L.append(i18n.t("sheet.tool_header", lang))
    L.append("")
    L.append(i18n.t("sheet.tool_table_header", lang))
    L.append("|---|---|---|---|---|---|")
    order = ("surface", "rough", "finish", "rest", "clear", "engrave", "plug", "profile", "groove", "roundover")
    for role in sorted(plan.tools, key=lambda r: (order.index(r.partition("_")[0]), r)):     # rough_2 - вторая черновая листа
        t = plan.tools[role]
        if t:
            L.append("| %s | %s | %.2f | %d | ~%.1f | %.0f / %.0f / %.0f |" % (
                role, t["name"], t["dia"], t["rpm"], t.get("dial", 0), t["feed"], t["plunge"], t["ramp"]))
    L.append("")
    L.append(i18n.t("sheet.order_header", lang))
    L.append("")
    full_title = next((op.title for op in plan.ops if op.kind == "profile"), None)
    single = plan.programs == "single"
    if single:
        L.append(i18n.t("sheet.toolset_setup", lang))
        L.append("")
    n = 0
    for fn, g, tool, title, side, minutes in files:
        n += 1
        note = ""
        name = "T%d %s" % (tool["num"], tool["name"]) if single else tool["name"]
        if fn.startswith("00"):
            note = i18n.t("sheet.note_after_flatten", lang)
        if side.startswith("plug"):
            note = i18n.t("sheet.note_plug", lang)
        if side == "bottom":
            note = i18n.t("sheet.note_flip", lang, tabs=plan.cfg.tabs, tab_len=plan.cfg.tab_len)
        elif title == full_title and plan.profile.get("mode") == "full":
            note = i18n.t("sheet.note_full", lang, tabs=plan.cfg.tabs, tab_len=plan.cfg.tab_len)
        L.append(i18n.t("sheet.step", lang, n=n, fn=fn, tool=name, minutes=minutes, note=note))
    for p in plan.inlays:
        L.append("")
        L.append(i18n.t("sheet.inlay", lang, n=p.n, x=p.blank.size_x, y=p.blank.size_y, z=p.blank.thick, saw=p.saw,
                        copies=len((plan.layout or {}).get("offsets") or [0])))
    L.append("")
    L.append(i18n.t("sheet.notes_header", lang))
    L.append("")
    notes = [m for m in plan.notes] + [m for m in design.messages if m.level != "error"]
    if not notes:
        L.append(i18n.t("sheet.no_notes", lang))
    for m in notes:
        L.append("- %s" % m.resolved(lang))
    L.append("")
    L.append(i18n.t("sheet.report_hint", lang, verdict=ok_text))
    return "\n".join(L) + "\n"
