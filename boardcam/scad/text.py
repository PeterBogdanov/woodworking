# -*- coding: utf-8 -*-
"""Текст -> плоские области через OpenSCAD text(): шрифты системы, кернинг, кириллица."""

import hashlib
import json
import os
import re
import subprocess

from .. import i18n
from ..geometry.polyline import simplify_ring
from ..geometry.region import Region
from .runner import OpenScad, OpenScadError
from .svg import SvgError, load_regions

DEFAULT_FONT = "Liberation Sans:style=Bold"      # поставляется вместе с OpenSCAD
LINE_STEP = 1.6                                  # шаг строк в высотах букв
_FAMILY = re.compile(r'boardcam_font = "((?:[^"\\]|\\.)*)"')


def _literal(s):
    """Строковый литерал OpenSCAD: управляющие символы убраны, кавычки экранированы."""
    s = "".join(c for c in s if c >= " ")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def script(text, font, size, angle):
    lines = text.split("\n")
    out = ["f = %s;" % _literal(font), "echo(boardcam_font=fontmetrics(size=10, font=f).font.family);",
           "rotate(%r) {" % float(angle)]
    for i, line in enumerate(lines):
        y = ((len(lines) - 1) / 2.0 - i) * LINE_STEP * size
        out.append('translate([0, %r]) text(%s, size=%r, font=f, halign="center", valign="center", $fn=64);'
                   % (y, _literal(line), float(size)))
    out.append("}")
    return "\n".join(out) + "\n"


def text_regions(text, size, cache_dir, font=None, angle=0.0, openscad=None, lang=None):
    """-> ([Region] вокруг (0, 0), семейство, которое OpenSCAD взял на самом деле)."""
    src = script(text, font or DEFAULT_FONT, size, angle)
    base = os.path.join(cache_dir, "text-" + hashlib.sha256(src.encode("utf-8")).hexdigest()[:24])
    svg, meta = base + ".svg", base + ".json"
    if not os.path.isfile(meta):
        osc = openscad or OpenScad(lang=lang)
        os.makedirs(cache_dir, exist_ok=True)
        with open(base + ".scad", "w", encoding="utf-8") as f:
            f.write(src)
        p = subprocess.run([osc.path, "-o", svg, base + ".scad"], capture_output=True, text=True)
        log = (p.stdout or "") + (p.stderr or "")
        empty = "empty" in log.lower() or "not a 2d object" in log.lower()
        if p.returncode != 0 and not empty:
            raise OpenScadError(i18n.t("errors.scad.render_failed", lang, ref="text", tail=log.strip()[-300:]))
        m = _FAMILY.search(log)
        with open(meta, "w", encoding="utf-8") as f:
            json.dump({"family": m.group(1) if m else None, "empty": empty}, f)
    with open(meta, encoding="utf-8") as f:
        info = json.load(f)
    if info["empty"]:
        return [], info["family"]
    try:
        regions = load_regions(svg, lang)
    except SvgError as e:
        raise OpenScadError(i18n.t("errors.scad.svg_parse", lang, file=os.path.basename(svg), err=str(e)))
    return [Region(simplify_ring(r.outer, 0.005), [simplify_ring(h, 0.005) for h in r.holes])
            for r in regions if r.area > 0.01], info["family"]
