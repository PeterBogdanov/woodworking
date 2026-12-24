# -*- coding: utf-8 -*-
"""boardcam.photo — фото без метаданных перед отправкой наружу.

Телефон пишет в файл координаты съёмки, время и модель камеры. Копируются только
пиксели, поэтому не остаётся ни EXIF, ни XMP, ни комментариев.
"""

import base64
import io


def strip_metadata(data: bytes) -> bytes:
    """Байты картинки -> JPEG только из пикселей, уже повёрнутый по EXIF.

    ValueError, если картинка не читается: непроверенный файл отправлять нельзя.
    """
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(data)) as src:
            img = ImageOps.exif_transpose(src).convert("RGBA")
    except Exception as e:
        raise ValueError(str(e)) from e
    clean = Image.new("RGB", img.size, "white")
    clean.paste(img, mask=img.getchannel("A"))
    buf = io.BytesIO()
    clean.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def clean_jpeg_b64(data: bytes) -> str:
    return base64.b64encode(strip_metadata(data)).decode("ascii")
