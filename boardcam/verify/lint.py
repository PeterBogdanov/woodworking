# -*- coding: utf-8 -*-
"""Линтер готового .nc: рапиды в материале, выход за заготовку, глубина, подача.

Перенос check_nc из board_v3 (границы - из заготовки дизайна). Пороги не менять:
это сигнализация, а не настройка.
"""

import math
import os
import re
import tempfile

from .. import i18n
from ..geometry.polyline import dist_to_poly, point_inside


def _in_keepout(x, y, ko, r):
    ring = ko.get("ring_nc") or ko.get("ring_m") or ko.get("ring") or []
    if not ring:
        return False
    if point_inside((x, y), ring):
        return True
    return dist_to_poly((x, y), ring) < r


def _hits_keepout(x0, y0, z0, x1, y1, z1, ko, r):
    """Отрезок хода проходит в зоне ниже верха прижима (проверяется весь отрезок)."""
    if min(z0, z1) >= float(ko.get("z", 0.0)) + 1.0:
        return False
    ring = ko.get("ring_nc") or ko.get("ring_m") or ko.get("ring") or []
    if not ring:
        return False
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    if max(x0, x1) < min(xs) - r or min(x0, x1) > max(xs) + r or max(y0, y1) < min(ys) - r or min(y0, y1) > max(ys) + r:
        return False
    n = max(1, int(math.hypot(x1 - x0, y1 - y0)))
    return any(_in_keepout(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, ko, r) for i in range(n + 1))


def check_nc(path, blank, thick, profile_extra, z_retract, lang=None, keepouts=None, tool_radius=0.0, tool_radii=None):
    """Список проблем (пустой = OK).

    tool_radii = {номер: радиус} - для программы со сменой фрез (строки T<номер>).
    G53 G0 Z0 - подъём на верх оси Z: до следующего Z высота считается бесконечной."""
    if blank.origin == 'corner':
        lox, hix = -0.02, blank.size_x + 0.02
        loy, hiy = -0.02, blank.size_y + 0.02
    else:
        lox, hix = -blank.size_x / 2.0 - 0.02, blank.size_x / 2.0 + 0.02
        loy, hiy = -blank.size_y / 2.0 - 0.02, blank.size_y / 2.0 + 0.02
    zmin = -(thick + profile_extra + 0.5)
    x = y = 0.0
    z = z_retract
    mode = None
    feed_seen = False
    probs = []
    with open(path, encoding='utf-8') as fh:
        for ln, line in enumerate(fh, 1):
            line = line.split('(')[0].strip()
            if not line:
                continue
            if tool_radii:
                t = re.match(r'T(\d+)$', line)
                if t:
                    tool_radius = tool_radii[int(t.group(1))]
            if line == "G53 G0 Z0":
                mode, z = 0, math.inf
                continue
            m = re.match(r'G0*([013])\b', line)
            if m:
                mode = int(m.group(1))
            nx, ny, nz = x, y, z
            for ax, val in re.findall(r'([XYZF])(-?\d*\.?\d+)', line):
                v = float(val)
                if ax == 'X':
                    nx = v
                elif ax == 'Y':
                    ny = v
                elif ax == 'Z':
                    nz = v
                elif ax == 'F':
                    feed_seen = v > 0
            moved_xy = abs(nx - x) > 1e-6 or abs(ny - y) > 1e-6
            if mode == 0 and moved_xy and min(z, nz) < -0.02:
                probs.append(i18n.t("lint.g0_material", lang, ln=ln, z=min(z, nz)))
            if mode == 1 and not feed_seen:
                probs.append(i18n.t("lint.g1_no_feed", lang, ln=ln))
            if not (lox <= nx <= hix and loy <= ny <= hiy):
                probs.append(i18n.t("lint.outside", lang, ln=ln, x=nx, y=ny))
            if nz < zmin:
                probs.append(i18n.t("lint.z_too_deep", lang, ln=ln, z=nz, limit=zmin))
            if math.isfinite(nz) and nz > z_retract + 15.0:
                probs.append(i18n.t("lint.z_too_high", lang, ln=ln, z=nz))
            if keepouts and (moved_xy or nz < z):
                for ko in keepouts:
                    if _hits_keepout(x, y, z, nx, ny, nz, ko, tool_radius):
                        probs.append(i18n.t("lint.keepout", lang, ln=ln, x=nx, y=ny,
                                            id=ko.get("id", "?")))
                        break
            x, y, z = nx, ny, nz
    return probs


def selftest(blank, thick, profile_extra, z_retract):
    """Линтер обязан поймать рапид в материале и выход за край на заведомо плохом файле."""
    # своя папка на каждый вызов: несколько генераций могут идти одновременно
    with tempfile.TemporaryDirectory(prefix="boardcam-lint-") as d:
        p = os.path.join(d, "selftest.nc")
        with open(p, "w") as f:
            f.write("G21 G90\nG0 X10 Y10\nG1 Z-5 F250\nG0 X50 Y50\nG0 Z9\nG0 X99999 Y10\n")
        probs = check_nc(p, blank, thick, profile_extra, z_retract, lang="ru")
    assert any("G0 в материале" in t for t in probs), probs
    assert any("вне заготовки" in t for t in probs), probs
