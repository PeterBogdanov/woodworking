# -*- coding: utf-8 -*-
"""Файл задания jobs/<name>.json (DESIGN.md §6.2): набор параметров + материал + фрезы."""

import json
import os
import re

from .. import i18n

_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


class JobError(ValueError):
    """Ошибка валидации задания: несёт i18n-ключ и параметры (не готовый текст)."""

    def __init__(self, code, params=None):
        self.code = code
        self.params = dict(params) if params else None
        super().__init__(i18n.t(code, i18n.DEFAULT_LANG, **(self.params or {})))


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
    if not _NAME.match(str(out["name"])):
        raise JobError("errors.job.bad_name", {"name": out["name"]})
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
