# -*- coding: utf-8 -*-
"""Фото → 16-битная карта высот (heightmap).

Превращает JPG/PNG (bytes) в numpy-массив uint16 формы (H, W), где ярче = выше.
Основной путь (depth_anything) подключается на втором этапе; сейчас работает
luminance-фолбэк: яркость + кривая контраста + размытие + кроп краёв.
"""

import io

import numpy as np
from PIL import Image, ImageFilter


def compute_heightmap(data, contrast=1.0, invert=False, blur=0.0, edge_crop=0, backend="auto"):
    """bytes (JPG/PNG) → карта высот uint16 (H, W), ярче = выше.

    backend: "auto" | "luminance" | "depth_anything".
    "auto" и "luminance" сейчас одинаковы (luminance-путь);
    "depth_anything" — второй этап (модель ещё не установлена).
    """
    if backend in ("auto", "luminance"):
        return _luminance(data, contrast, invert, blur, edge_crop)
    if backend == "depth_anything":
        raise NotImplementedError("depth_anything backend is not installed yet")
    raise ValueError("unknown backend: %r" % (backend,))


def _luminance(data, contrast, invert, blur, edge_crop):
    """Luminance-путь: яркость → кривая контраста → размытие → инверсия → кроп."""
    img = Image.open(io.BytesIO(data)).convert("L")
    a = np.asarray(img, dtype=np.float32) / 255.0

    if blur and blur > 0:
        blurred = Image.fromarray((a * 255.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
        a = np.asarray(blurred, dtype=np.float32) / 255.0

    a = 0.5 + (a - 0.5) * float(contrast)
    a = np.clip(a, 0.0, 1.0)

    if invert:
        a = 1.0 - a

    if edge_crop and edge_crop > 0:
        c = min(int(edge_crop), a.shape[0] // 2, a.shape[1] // 2)
        a = a[c:a.shape[0] - c, c:a.shape[1] - c]

    return (a * 65535.0 + 0.5).astype(np.uint16)


def main():
    import argparse

    p = argparse.ArgumentParser(description="Фото → 16-битная карта высот (heightmap).")
    p.add_argument("input", help="входное изображение JPG/PNG")
    p.add_argument("--out", help="выходной 16-битный PNG")
    p.add_argument("--contrast", type=float, default=1.0, help="усиление кривой яркости (1.0)")
    p.add_argument("--invert", action="store_true", help="инверсия высот")
    p.add_argument("--blur", type=float, default=0.0, help="радиус гауссова размытия, px (0)")
    p.add_argument("--edge-crop", type=int, default=0, help="кроп пикселей с каждой стороны (0)")
    args = p.parse_args()

    with open(args.input, "rb") as f:
        data = f.read()

    result = compute_heightmap(data, contrast=args.contrast, invert=args.invert,
                               blur=args.blur, edge_crop=args.edge_crop)

    if args.out:
        Image.fromarray(result).save(args.out)
        print("Сохранено: %s" % args.out)
    else:
        print("Shape: %s, dtype: %s, min: %d, max: %d"
              % (result.shape, result.dtype, result.min(), result.max()))


if __name__ == "__main__":
    main()
