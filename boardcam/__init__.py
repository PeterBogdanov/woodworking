# -*- coding: utf-8 -*-
"""boardcam — CAM-библиотека для деревянных изделий под 3-осевой фрезер.

Форма приходит из OpenSCAD (Customizer + семантическое описание в echo),
библиотека выбирает фрезы, строит траектории, проверяет их и пишет G-code
для Redline RTS-2. См. DESIGN.md.
"""

import os
import subprocess

VERSION = "4.2.0"   # SemVer: MAJOR.MINOR.PATCH — меняется осознанно при релизе


def build_id():
    """Уникальный id сборки из git: короткий хэш ('-dirty', если есть правки)."""
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.check_output(
            ["git", "describe", "--tags", "--always", "--dirty"],
            cwd=root, stderr=subprocess.DEVNULL).decode("utf-8").strip()
        return out
    except Exception:
        return ""


def full_version():
    """Полная версия для показа: '4.2.0+abc1234' (или '4.2.0', если git недоступен)."""
    b = build_id()
    return "%s+%s" % (VERSION, b) if b else VERSION
