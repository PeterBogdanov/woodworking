# -*- coding: utf-8 -*-
"""Торцовка (surfacing/facing) прямоугольной заготовки.

Генерирует G-code растра строками (змейка) для выравнивания поверхности.

Запуск:
  python3 -m boardcam.surface --width 200 --height 300 --depth 2 --step 0.5
  python3 -m boardcam.surface --width 200 --height 300 --depth 2 --tool t1 --out out/face.nc

Параметры:
  --width   мм  — ширина заготовки (ось X)        [обязательно]
  --height  мм  — длина заготовки  (ось Y)        [обязательно]
  --depth   мм  — сколько срезать                 [обязательно]
  --step    мм  — глубина за один проход  (0.5)
  --overlap доля от диаметра, перекрытие строк (0.4)
  --tool    id  — фреза из data/tools.json (если не задан — первая с ролью surface)
  --out     путь к .nc файлу  (out/surface.nc)
"""

import argparse
import json
import math
import os
import sys

from . import i18n
from .cam.gcode import GCode
from .post.masso import render
from .jobs.run import project_root


# ── Загрузка данных ──────────────────────────────────────────────────────────

def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def _load_tools(root):
    raw = _load_json(os.path.join(root, "data", "tools.json"), [])
    # файл может быть списком или {"tools": [...]}
    if isinstance(raw, dict):
        return raw.get("tools", [])
    return raw if isinstance(raw, list) else []


def _load_machine(root):
    return _load_json(os.path.join(root, "data", "machine.json"), {})


def _get_tool(tools, tool_id, lang=None):
    if not tools:
        # заглушка когда библиотека пустая
        return {"id": "dummy", "name": "12mm flat endmill",
                "dia": 12.0, "shank": 12.0,
                "rpm": 18000, "feed": 2000, "plunge": 500, "ramp": 800}
    if not tool_id:
        surface = [t for t in tools if "surface" in t.get("roles", [])]
        return (surface or tools)[0]
    for t in tools:
        if t.get("id") == tool_id:
            return t
    sys.exit(i18n.t("cli.surface.tool_not_found", lang, tool=tool_id))


# ── Простой объект-заглушка чтобы masso.render мог читать blank.size_x ──────

class _Blank:
    def __init__(self, w, h, thick):
        self.size_x = w
        self.size_y = h
        self.thick  = thick
        self.origin = "corner"


# ── Генерация G-code ─────────────────────────────────────────────────────────

def generate(width, height, depth, step, overlap, tool, machine, lang=None):
    """Возвращает объект GCode с телом торцовки."""
    dia    = float(tool["dia"])
    feed   = float(tool["feed"])
    plunge = float(tool["plunge"])

    z_safe = float(machine.get("z_safe", 5.0))
    z_link = float(machine.get("z_link", 3.0))

    row_step = dia * (1.0 - overlap)        # шаг строки по Y
    n_layers = math.ceil(depth / step)      # кол-во слоёв
    n_rows = math.ceil(height / row_step) + 1

    g = GCode()
    g.c("( " + i18n.t("gcode.surface.header", lang, w=width, h=height, d=depth, dia=dia) + " )")
    layers = i18n.t("gcode.surface.layers", lang, count=n_layers, n=n_layers)
    rows = i18n.t("gcode.surface.rows", lang, count=n_rows, n=n_rows)
    g.c("( " + i18n.t("gcode.surface.layers_rows", lang, layers=layers, step=step,
                      rows=rows, row_step=row_step) + " )")

    # Поднять перед началом
    g.go(z=z_safe, move="G0")

    for layer in range(n_layers):
        z = -step * (layer + 1)
        # не глубже заданной глубины
        if z < -depth:
            z = -depth

        g.c("( --- " + i18n.t("gcode.surface.layer", lang, layer=layer + 1, n=n_layers, z=z) + " --- )")

        # Строки: Y от 0 до height с шагом row_step, + финальная строка на Y=height
        y_values = []
        y = 0.0
        while y <= height + 1e-6:
            y_values.append(min(y, height))
            y += row_step
        if not y_values or abs(y_values[-1] - height) > 1e-6:
            y_values.append(height)

        for row_idx, y in enumerate(y_values):
            # Змейка: чётные слева направо, нечётные справа налево
            if row_idx % 2 == 0:
                x_start, x_end = 0.0, width
            else:
                x_start, x_end = width, 0.0

            # Позиционирование: подъём → рапид → опускание
            g.go(z=z_safe, move="G0")
            g.go(x=x_start, y=y, move="G0")
            g.go(z=z, f=plunge)          # врезание

            # Рабочий ход по X
            g.go(x=x_end, y=y, f=feed)

    # Финал
    g.go(z=z_safe, move="G0")
    g.go(x=0.0, y=0.0, move="G0")
    g.c("M05")
    g.c("M30")

    return g, z_safe


def surface_preview_svg(width, height, segs, tool, lang=None):
    """SVG-превью торцовки: заготовка + траектория фрезы (режущие ходы)."""
    w = float(width)
    h = float(height)
    scale = min(760.0 / max(w, 1.0), 520.0 / max(h, 1.0))
    scale = max(scale, 0.02)
    pad = 30.0
    W = w * scale + 2 * pad
    H = h * scale + 2 * pad

    def T(x, y):
        return (pad + x * scale, pad + (h - y) * scale)

    o = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f">' % (W, H, W, H),
        '<rect width="100%" height="100%" fill="#f7f2e8"/>',
        '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="#999" stroke-dasharray="6,4"/>'
        % (pad, pad, w * scale, h * scale),
    ]
    d = []
    for (x0, y0), (x1, y1) in segs:
        px0, py0 = T(x0, y0)
        px1, py1 = T(x1, y1)
        d.append("M%.2f,%.2f L%.2f,%.2f" % (px0, py0, px1, py1))
    if d:
        o.append('<path d="%s" fill="none" stroke="#888" stroke-width="1.2" opacity="0.85"/>' % " ".join(d))
    o.append('<text x="12" y="20" font-family="monospace" font-size="13" fill="#222">'
             + i18n.t("preview.surface.title", lang, name=tool.get("name", ""),
                      dia=float(tool.get("dia", 0.0)), count=len(d), n=len(d))
             + '</text>')
    o.append('<text x="12" y="38" font-family="monospace" font-size="11" fill="#666">'
             + i18n.t("preview.surface.origin", lang) + '</text>')
    o.append('</svg>')
    return "\n".join(o)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    lang = i18n.resolve_lang(env_lang=os.environ.get("LANG"))
    p = argparse.ArgumentParser(
        description="Генерация G-code торцовки прямоугольной заготовки",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--width",   type=float, required=True, help="Ширина заготовки, мм (X)")
    p.add_argument("--height",  type=float, required=True, help="Длина заготовки, мм (Y)")
    p.add_argument("--depth",   type=float, required=True, help="Сколько срезать, мм")
    p.add_argument("--step",    type=float, default=0.5,   help="Глубина за проход, мм (0.5)")
    p.add_argument("--overlap", type=float, default=0.4,   help="Перекрытие строк 0..1 (0.4)")
    p.add_argument("--tool",    type=str,   default=None,  help="ID фрезы из data/tools.json")
    p.add_argument("--out",     type=str,   default="out/surface.nc", help="Выходной .nc файл")
    args = p.parse_args()

    root    = project_root()
    tools   = _load_tools(root)
    machine = _load_machine(root)
    tool    = _get_tool(tools, args.tool, lang)

    print(i18n.t("cli.surface.tool", lang, name=tool["name"], dia=tool["dia"],
                 feed=tool["feed"], plunge=tool["plunge"]))
    print(i18n.t("cli.surface.blank", lang, w=args.width, h=args.height,
                 d=args.depth, step=args.step))

    gcode, z_safe = generate(
        width=args.width, height=args.height,
        depth=args.depth, step=args.step,
        overlap=args.overlap, tool=tool, machine=machine, lang=lang,
    )

    blank = _Blank(args.width, args.height, args.depth)
    ctx = {
        "z_safe":   z_safe,
        "blank":    blank,
        "machine":  machine,
        "shape":    "surface",
        "preset":   None,
        "job":      "surface",
        "stamp":    "-",
        "zero":     i18n.t("machine.zero_corner", lang),
        "whole_blank": True,
        "openscad_version": "-",
        "material": "-",
    }

    title = i18n.t("surface.title", lang, w=args.width, h=args.height, d=args.depth)
    nc_text = render(title, tool, ctx, gcode, lang=lang)

    out = args.out
    if not os.path.isabs(out):
        out = os.path.join(root, out)
    os.makedirs(os.path.dirname(out), exist_ok=True)

    with open(out, "w", encoding="utf-8") as f:
        f.write(nc_text)

    lines = nc_text.count("\n")
    print(i18n.t("cli.surface.written", lang, count=lines, out=out, lines=lines))

    svg_out = os.path.splitext(out)[0] + ".preview.svg"
    with open(svg_out, "w", encoding="utf-8") as f:
        f.write(surface_preview_svg(args.width, args.height, gcode.segs, tool, lang=lang))
    print(i18n.t("cli.surface.preview", lang, path=svg_out))


if __name__ == "__main__":
    main()
