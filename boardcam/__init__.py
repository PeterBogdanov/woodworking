# -*- coding: utf-8 -*-
"""boardcam — CAM-библиотека для деревянных изделий под 3-осевой фрезер.

Форма приходит из OpenSCAD (Customizer + семантическое описание в echo),
библиотека выбирает фрезы, строит траектории, проверяет их и пишет G-code
для Redline RTS-2. См. DESIGN.md.
"""

import os
import re
import subprocess

VERSION = "4.5.0"   # SemVer: MAJOR.MINOR.PATCH — меняется осознанно при релизе


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD_FILE = os.path.join(_ROOT, "BUILD_ID")    # written by packaging/build.py: a package has no git data


def _describe():
    """git describe для корня проекта ('' - git недоступен)."""
    try:
        return subprocess.check_output(
            ["git", "describe", "--tags", "--long", "--always", "--dirty"],
            cwd=_ROOT, stderr=subprocess.DEVNULL).decode("utf-8").strip()
    except Exception:
        return ""


def build_id():
    """Id сборки: '' на теге этой версии, иначе хэш коммита; '.dirty' - есть незакоммиченные правки."""
    if os.path.isfile(BUILD_FILE):
        with open(BUILD_FILE, encoding="utf-8") as f:
            return f.read().strip()
    m = re.match(r"^(?:(.+)-(\d+)-g)?([0-9a-f]+)(-dirty)?$", _describe())
    if not m:
        return ""
    tag, ahead, commit, dirty = m.groups()
    if tag == "v" + VERSION and ahead == "0" and not dirty:
        return ""
    return commit + (".dirty" if dirty else "")


def full_version():
    """Версия для показа: '4.5.0' для релиза, '4.5.0+abc1234' для сборки между релизами."""
    b = build_id()
    return "%s+%s" % (VERSION, b) if b else VERSION
