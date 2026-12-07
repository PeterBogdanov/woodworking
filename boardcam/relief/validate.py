# -*- coding: utf-8 -*-
"""Проверки безопасности траекторий рельефа."""

EPS = 1e-3


def validate(moves, width_mm, height_mm, max_depth, rough=None):
    """moves: [(x0,y0,z0,x1,y1,z1,cutting)] → {"errors": [...], "warnings": [...]}.

    errors — жёсткие нарушения (выход за заготовку, рез глубже max_depth);
    warnings — мягкие (глубина за проход > 1/3 диаметра фрезы).
    Каждый элемент — {"code": ..., "params": {...}} для i18n.
    """
    errors = []
    warnings = []
    w = float(width_mm)
    h = float(height_mm)
    md = float(max_depth)

    for m in moves:
        x0, y0, z0, x1, y1, z1, cutting = m
        if (min(x0, x1) < -EPS or max(x0, x1) > w + EPS
                or min(y0, y1) < -EPS or max(y0, y1) > h + EPS):
            errors.append({"code": "relief.out_of_stock",
                           "params": {"x": max(x0, x1), "y": max(y0, y1)}})
        if cutting and z1 < -md - EPS:
            errors.append({"code": "relief.too_deep",
                           "params": {"z": z1, "max_depth": md}})

    rough = rough or {}
    stepdown = float(rough.get("stepdown", 0.0) or 0.0)
    dia = float(rough.get("dia", 0.0) or 0.0)
    if stepdown > 0.0 and dia > 0.0 and stepdown > dia / 3.0:
        warnings.append({"code": "relief.stepdown_too_big",
                         "params": {"stepdown": stepdown, "dia": dia}})

    return {"errors": errors, "warnings": warnings}
