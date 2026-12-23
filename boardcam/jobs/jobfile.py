# -*- coding: utf-8 -*-
"""Файл задания jobs/<name>.json (DESIGN.md §6.2): набор параметров + материал + фрезы."""

import json
import os
import re
import math
import unicodedata

from .. import i18n

_NAME = re.compile(r"[A-Za-z0-9_.\-]{1,64}\Z")         # фигура: имя файла OpenSCAD
_JOB = re.compile(r"[\w.\-]{1,64}\Z")                  # задание: буквы любого языка

_ART = re.compile(r"^\w[\w.\-]{0,95}\.(svg|dxf)\Z")      # рисунок в папке artwork


class JobError(ValueError):
    """Ошибка валидации задания: несёт i18n-ключ и параметры (не готовый текст)."""

    def __init__(self, code, params=None):
        self.code = code
        self.params = dict(params) if params else None
        super().__init__(i18n.t(code, i18n.DEFAULT_LANG, **(self.params or {})))


def job_name(name):
    """Имя задания в одной записи: «й» из двух знаков и из одного - то же имя. Негодное имя -> None."""
    name = unicodedata.normalize("NFC", str(name))
    return name if _JOB.match(name) else None


def _validate_keepouts(kos):
    if not isinstance(kos, list):
        raise JobError("errors.job.keepouts")
    ids = set()
    for i, item in enumerate(kos):
        if not isinstance(item, dict):
            raise JobError("errors.job.keepout", {"n": i + 1, "why": "object"})
        item_id = item.get("id")
        if item_id is not None:
            if not isinstance(item_id, str) or not item_id:
                raise JobError("errors.job.keepout", {"n": i + 1, "why": "id"})
            if item_id in ids:
                raise JobError("errors.job.keepout", {"n": i + 1, "why": "id"})
            ids.add(item_id)
        kind = item.get("kind", "rect")
        if kind not in ("rect", "circle", "polygon"):
            raise JobError("errors.job.keepout", {"n": i + 1, "why": "kind"})
        def _check_number(val, name):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise JobError("errors.job.keepout", {"n": i + 1, "why": name})
        if kind == "rect":
            for coord in ("x0", "y0", "x1", "y1"):
                _check_number(item.get(coord), "rect")
            x0, y0, x1, y1 = item["x0"], item["y0"], item["x1"], item["y1"]
            if x1 <= x0 or y1 <= y0:
                raise JobError("errors.job.keepout", {"n": i + 1, "why": "rect"})
        elif kind == "circle":
            for coord in ("cx", "cy", "r"):
                _check_number(item.get(coord), "circle")
            r = item["r"]
            if r <= 0:
                raise JobError("errors.job.keepout", {"n": i + 1, "why": "circle"})
        elif kind == "polygon":
            points = item.get("points")
            if not isinstance(points, list) or len(points) < 3:
                raise JobError("errors.job.keepout", {"n": i + 1, "why": "polygon"})
            for j, pt in enumerate(points):
                if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                    raise JobError("errors.job.keepout", {"n": i + 1, "why": "polygon"})
                _check_number(pt[0], "polygon")
                _check_number(pt[1], "polygon")
        z = item.get("z")
        if z is not None:
            _check_number(z, "z")
            if z < 0:
                raise JobError("errors.job.keepout", {"n": i + 1, "why": "z"})


def _validate_engrave(items):
    """options.engrave: [{text | file, size, x, y, angle, font, depth}]; x, y - от центра детали,
    depth - предел глубины: шире него дно плоское."""
    if not isinstance(items, list) or len(items) > 20:
        raise JobError("errors.job.engrave")
    for i, item in enumerate(items):
        def bad(why):
            raise JobError("errors.job.engrave_item", {"n": i + 1, "why": why})
        if not isinstance(item, dict):
            bad("object")
        text = item.get("text")
        if "file" in item:
            if text is not None or not isinstance(item["file"], str) or not _ART.match(item["file"]):
                bad("file")
        elif not isinstance(text, str) or not text.strip() or len(text) > 200:
            bad("text")
        for key, lo, hi in (("size", 3.0, 500.0), ("x", -2000.0, 2000.0), ("y", -2000.0, 2000.0),
                            ("angle", -360.0, 360.0)):
            v = item.get(key, None if key == "size" else 0.0)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                bad(key)
        depth = item.get("depth")
        if depth is not None and (isinstance(depth, bool) or not isinstance(depth, (int, float)) or not 0.5 <= depth <= 20.0):
            bad("depth")
        if not isinstance(item.get("inlay", False), bool):
            bad("inlay")
        font = item.get("font")
        if font is not None and (not isinstance(font, str) or len(font) > 120):
            bad("font")


def _validate_inlay(o):
    """options.inlay: {glue, saw, thick} - зазор под клей, просвет под пилу, толщина заготовки вставки, мм."""
    limits = {"glue": (0.0, 3.0), "saw": (0.5, 10.0), "thick": (5.0, 60.0)}
    if not isinstance(o, dict):
        raise JobError("errors.job.inlay", {"why": "object"})
    for k, v in o.items():
        if k not in limits or isinstance(v, bool) or not isinstance(v, (int, float)) or not limits[k][0] <= v <= limits[k][1]:
            raise JobError("errors.job.inlay", {"why": k})


def validate_job(j, name=None):
    if not isinstance(j, dict):
        raise JobError("errors.job.not_object")
    out = {
        "schema": j.get("schema", 1),
        "name": j.get("name") or name or "job",
        "shape": j.get("shape"),
        "mesh": j.get("mesh"),
        "preset": j.get("preset"),
        "overrides": j.get("overrides") or {},
        "material": j.get("material"),
        "tools": j.get("tools") or {},
        "options": j.get("options") or {},
        "notes": j.get("notes") or "",
    }
    if out["schema"] != 1:
        raise JobError("errors.job.bad_schema", {"schema": out["schema"]})
    if out["mesh"]:
        if not isinstance(out["mesh"], str) or ".." in out["mesh"].split("/") or out["mesh"].startswith("/"):
            raise JobError("errors.job.mesh_path")
    elif not out["shape"] or not _NAME.match(str(out["shape"])):
        raise JobError("errors.job.no_shape")
    name = job_name(out["name"])
    if name is None:
        raise JobError("errors.job.bad_name", {"name": out["name"]})
    out["name"] = name
    if out["preset"] is not None and not isinstance(out["preset"], str):
        raise JobError("errors.job.preset")
    if not isinstance(out["overrides"], dict) or not isinstance(out["tools"], dict) or not isinstance(out["options"], dict):
        raise JobError("errors.job.fields")
    for k, v in out["tools"].items():
        if v is not None and not isinstance(v, str):
            raise JobError("errors.job.tool_id", {"key": k})
    if out["options"].get("flatten", "auto") not in ("auto", "on", "off"):
        raise JobError("errors.job.flatten")
    if out["options"].get("profile_mode", "auto") not in ("auto", "full", "flip"):
        raise JobError("errors.job.profile_mode")
    if out["options"].get("roundover", "off") not in ("off", "outer", "pockets", "holes", "all"):
        raise JobError("errors.job.roundover")
    cnt = out["options"].get("count", 1)
    if isinstance(cnt, float) and cnt.is_integer():
        cnt = int(cnt)
        out["options"]["count"] = cnt
    if isinstance(cnt, bool) or not isinstance(cnt, int) or cnt < 1 or cnt > 99:
        raise JobError("errors.job.count", {"count": cnt})
    if "gap" in out["options"]:
        g = out["options"]["gap"]
        if isinstance(g, bool) or not isinstance(g, (int, float)) or g < 0:
            raise JobError("errors.job.gap", {"gap": g})
    if out["options"].get("roughing", "raster") not in ("raster", "adaptive"):
        raise JobError("errors.job.roughing")
    if out["options"].get("rest", "off") not in ("off", "on"):
        raise JobError("errors.job.rest")
    if out["options"].get("keepout_profile", "stop") not in ("stop", "bridge"):
        raise JobError("errors.job.keepout_profile")
    if out["options"].get("programs", "separate") not in ("separate", "single"):
        raise JobError("errors.job.programs")
    if "engrave" in out["options"]:
        _validate_engrave(out["options"]["engrave"])
    if "inlay" in out["options"]:
        _validate_inlay(out["options"]["inlay"])
    if "keepouts" in out["options"]:
        _validate_keepouts(out["options"]["keepouts"])
    return out


def load_job(path):
    with open(path, encoding="utf-8") as f:
        try:
            j = json.load(f)
        except ValueError as e:
            raise JobError("errors.job.not_json", {"path": path, "err": str(e)})
    return validate_job(j, os.path.splitext(os.path.basename(path))[0])


def save_job(job, jobs_dir):
    job = validate_job(job)
    p = os.path.join(jobs_dir, job["name"] + ".json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, p)
    return p


def list_jobs(jobs_dir):
    out = []
    if not os.path.isdir(jobs_dir):
        return out
    for fn in sorted(os.listdir(jobs_dir)):
        if fn.endswith(".json"):
            try:
                out.append(load_job(os.path.join(jobs_dir, fn)))
            except JobError as e:
                out.append({"name": fn[:-5], "error": {"code": e.code, "params": e.params or {}}})
    return out
