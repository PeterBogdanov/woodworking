# -*- coding: utf-8 -*-
"""Импорт формы из фото/скана: обводка контура (OpenCV) + размеры (локальная LLM).

Результат — текст .scad по контракту boardcam (как shapes/leaf.scad): контур
обводится по рисунку, размеры либо задаются явно, либо их читает локальная
vision-модель Ollama. Форма получается без карманов, если не попросить обратное,
то есть годится для простого вырезания по контуру.
"""

from .trace import SketchSpec, call_llm_for_spec, generate_scad, trace_sketch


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
          with_pocket=False, use_llm=True, out_dir=None, lang=None):
    """-> (scad_code, spec, trace_result, assumptions)."""
    spec = SketchSpec()
    assumptions = []

    explicit_size = parse_size(size)
    explicit_thickness = float(thickness) if thickness not in (None, "") else None
    explicit_depth = float(pocket_depth) if pocket_depth not in (None, "") else None

    if explicit_size:
        spec.size_mm = explicit_size
    if explicit_thickness is not None:
        spec.thickness_mm = explicit_thickness
    if explicit_depth is not None:
        spec.pocket_depth_mm = explicit_depth

    # Без явного габарита размеры читает локальная модель; она же подсказывает поворот.
    if explicit_size is None and use_llm:
        try:
            llm = call_llm_for_spec(image_path, backend="ollama", lang=lang)
            spec.size_mm = list(llm.size_mm)
            spec.rotate_deg = int(llm.rotate_deg or 0)
            if explicit_thickness is None:
                spec.thickness_mm = float(llm.thickness_mm)
            if explicit_depth is None:
                spec.pocket_depth_mm = float(llm.pocket_depth_mm)
            assumptions = list(llm.assumptions or [])
        except Exception as e:            # LLM необязательна — работаем на умолчаниях
            assumptions = ["LLM недоступна: %s" % e]

    result = trace_sketch(image_path, spec, out_dir=out_dir, debug=False, lang=lang)
    if not result.outline_pts:
        raise ValueError("контур не найден")
    if not with_pocket:
        result.pocket_pts = []

    code = generate_scad(result, spec)
    code = code.replace('["shape", "traced_sketch"]', '["shape", "%s"]' % name)
    return code, spec, result, assumptions
