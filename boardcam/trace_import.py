# -*- coding: utf-8 -*-
"""Импорт формы из фото/скана: обводка контура (OpenCV).

Результат — текст .scad по контракту boardcam (как shapes/leaf.scad): контур
обводится по рисунку, размеры задаёт пользователь; незаданные берутся по умолчанию,
и об этом говорится в ответе. Фото никуда не отправляется. Форма получается без карманов, если не попросить обратное,
то есть годится для простого вырезания по контуру.
"""

from shapely.geometry import Polygon

from . import i18n
from .trace import TIP_R, SketchSpec, generate_scad, pocket_radius, rounded, trace_sketch

NOTCH_R, POCKET_NOTCH_R = 5.0, 3.0      # notch_r и скругление выемок кармана в шаблоне .scad
CROP_MARGIN = 0.05                      # больше 3 % края, которые трассировщик не читает
LIMITS = {"size": (20.0, 800.0), "thickness": (3.0, 100.0), "pocket_depth": (0.5, 95.0)}


def parse_size(text):
    """'200x260' -> [200.0, 260.0]. Одно число -> квадрат. Пусто -> None."""
    if text is None:
        return None
    s = str(text).strip().lower().replace("х", "x").replace("*", "x").replace(" ", "")
    if not s:
        return None
    if "x" in s:
        a, b = s.split("x", 1)
        return [float(a), float(b)]
    v = float(s)
    return [v, v]


def build(image_path, name, size=None, thickness=None, pocket_depth=None,
          with_pocket=False, out_dir=None, lang=None):
    """-> (scad_code, spec, trace_result, notes); notes: [(ключ i18n, параметры)]."""
    spec = SketchSpec()
    notes = []

    explicit_size = parse_size(size)
    explicit_thickness = float(thickness) if thickness not in (None, "") else None
    explicit_depth = float(pocket_depth) if pocket_depth not in (None, "") else None

    if explicit_size:
        spec.size_mm = explicit_size
    else:
        notes.append(("import.defaultSize", {"w": spec.size_mm[0], "h": spec.size_mm[1]}))
    if explicit_thickness is not None:
        spec.thickness_mm = explicit_thickness
    if explicit_depth is not None:
        spec.pocket_depth_mm = explicit_depth

    result = trace_sketch(image_path, spec, out_dir=out_dir, debug=False, lang=lang)
    if not result.outline_pts:
        raise ValueError("контур не найден")
    if not with_pocket:
        result.pocket_pts = []

    code = generate_scad(result, spec)
    code = code.replace('["shape", "traced_sketch"]', '["shape", "%s"]' % name)
    return code, spec, result, notes


def trace_photo(image_path, name, size, thickness, pocket_depth, rotate=0, with_pocket=True, cropped=False,
                outer=False, out_dir=None, lang=None):
    """Обводка для вкладки эскиза: контур поверх фото и форма точно заданного размера.

    size: [x, y], 0 - сторона берётся из пропорций рисунка. -> (scad_code или None, dict для страницы).
    Контуры в пикселях повёрнутого фото, уже со скруглениями из .scad: так, как вырежет фреза.
    """
    spec = SketchSpec(rotate_deg=int(rotate), size_mm=list(size), thickness_mm=thickness, pocket_depth_mm=pocket_depth,
                      stretch=True, outer=outer, margin=CROP_MARGIN if cropped else 0.0)
    res = trace_sketch(image_path, spec, out_dir=out_dir, lang=lang)
    if not res.outline_pts:
        raise ValueError("; ".join(res.errors))
    # Без кармана предупреждения о нём не нужны
    found = bool(res.pocket_pts)
    warnings = list(res.warnings)
    if not with_pocket:
        res.pocket_pts = []
        about = i18n.t("trace.warn.pocket_not_found", lang), i18n.t("trace.warn.pocket_fallback", lang)
        warnings = [w for w in warnings if w not in about]

    # Сглаживание съедает доли миллиметра, а форма выходит ровно заданного размера: приводим точки к нему
    fx = spec.size_mm[0] / res.metrics["outline_width_mm"]
    fy = spec.size_mm[1] / res.metrics["outline_height_mm"]
    res.outline_pts, res.pocket_pts = ([[round(x * fx, 3), round(y * fy, 3)] for x, y in pts]
                                       for pts in (res.outline_pts, res.pocket_pts))
    res.metrics.update(outline_width_mm=spec.size_mm[0], outline_height_mm=spec.size_mm[1])
    kx, ky, x0, y0 = res.to_px
    kx, ky = kx / fx, ky / fy
    to_photo = lambda pts: [[round(x0 + x * kx, 1), round(y0 - y * ky, 1)] for x, y in pts]     # noqa: E731
    cut = rounded(res.outline_pts, TIP_R, NOTCH_R)
    pocket, wall = [], None
    if res.pocket_pts:
        pocket = rounded(res.pocket_pts, pocket_radius(res.pocket_pts)[0], POCKET_NOTCH_R)
        wall = round(Polygon(cut).exterior.distance(Polygon(pocket)), 1)
        if not Polygon(cut).contains(Polygon(pocket)):
            wall = 0.0
    bx0, by0, bx1, by1 = Polygon(cut).bounds
    code = generate_scad(res, spec).replace('["shape", "traced_sketch"]', '["shape", "%s"]' % name)
    return code, {"image": res.image_px, "outline": to_photo(cut), "pocket": to_photo(pocket) if pocket else [],
                  "pocket_found": found, "outer_found": res.outer_found, "size": spec.size_mm, "cut_size": [round(bx1 - bx0, 1), round(by1 - by0, 1)],
                  "drawn_ratio": round(ky / kx, 3), "wall": wall, "warnings": warnings, "errors": res.errors}
