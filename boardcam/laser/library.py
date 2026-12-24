# -*- coding: utf-8 -*-
"""data/laser.json: loading and validation. A file of the same name in the data root replaces the shipped one."""

import json
import math
import os

from .. import i18n

OPS = ("cut", "line", "fill", "grid")


class LaserError(ValueError):
    """A request or a data file that cannot be used: i18n key and parameters."""

    def __init__(self, code, params=None):
        self.code, self.params = code, dict(params or {})
        super().__init__(i18n.t(code, i18n.DEFAULT_LANG, **self.params))


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _problem(doc):
    """Name of the first bad field or None."""
    if not isinstance(doc, dict):
        return "{}"
    if not isinstance(doc.get("module"), dict) or not isinstance(doc["module"].get("name"), str):
        return "module.name"
    s_max, s_aim = doc.get("s_max"), doc.get("s_aim")
    if type(s_max) is not int or s_max <= 0:
        return "s_max"
    if type(s_aim) is not int or not 0 <= s_aim <= s_max:
        return "s_aim"
    for key in ("focus_gap", "min_gap", "head_clearance"):
        if not is_num(doc.get(key)) or doc[key] < 0:
            return key
    modes = doc.get("modes")
    if not isinstance(modes, list) or not modes:
        return "modes"
    for m in modes:
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not isinstance(m.get("title"), str):
            return "modes.id"
        spot = m.get("spot")
        if not (isinstance(spot, list) and len(spot) == 2 and all(is_num(v) and v > 0 for v in spot)):
            return "modes.spot"
        if not is_num(m.get("watts")) or m["watts"] <= 0:
            return "modes.watts"
        if "kerf" in m and not (is_num(m["kerf"]) and 0 <= m["kerf"] <= 2):
            return "modes.kerf"
    ids = {m["id"] for m in modes}
    presets = doc.get("presets")
    if not isinstance(presets, list):
        return "presets"
    seen = set()
    for p in presets:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or p["id"] in seen:
            return "presets.id"
        seen.add(p["id"])
        for key, ok in (("title", isinstance(p.get("title"), str)), ("op", p.get("op") in OPS[:3]),
                        ("mode", p.get("mode") in ids), ("power", is_num(p.get("power")) and 0 < p["power"] <= 100),
                        ("speed", is_num(p.get("speed")) and p["speed"] > 0),
                        ("passes", type(p.get("passes")) is int and p["passes"] > 0),
                        ("thickness", p.get("thickness") is None or is_num(p["thickness"])),
                        ("verified", isinstance(p.get("verified"), bool)),
                        ("source", isinstance(p.get("source"), str) and bool(p["source"].strip()))):
            if not ok:
                return "presets.%s.%s" % (p["id"], key)
    return None


def load(data_dir, user_dir=None):
    path = os.path.join(user_dir, "laser.json") if user_dir else ""
    if not os.path.isfile(path):
        path = os.path.join(data_dir, "laser.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise LaserError("errors.laser.data", {"field": str(e)})
    bad = _problem(doc)
    if bad:
        raise LaserError("errors.laser.data", {"field": bad})
    return doc


def by_id(items, wanted):
    return next((x for x in items if x["id"] == wanted), None)


def mode_kerf(mode):
    """-> (kerf in mm, measured). Without a measured kerf it is the mean of the two sides of the spot."""
    if "kerf" in mode:
        return float(mode["kerf"]), True
    return sum(mode["spot"]) / 2.0, False
