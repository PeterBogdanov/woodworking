# -*- coding: utf-8 -*-
"""Библиотека: фрезы, материалы, станок (data/*.json). Загрузка, проверка, CRUD.

Записи хранятся словарями - так их отдаёт API и редактирует страница.
"""

import json
import os

from .. import i18n

TOOL_TYPES = ("flat", "bowl", "ball", "vee", "surfacing", "roundover")
ROLES = ("rough", "finish", "profile", "groove", "surface", "roundover", "engrave", "clear", "rest")
TOOL_REQUIRED = ("id", "name", "type", "dia", "loc", "rpm", "rpm_max", "feed", "plunge", "ramp",
                 "stepover", "doc", "roles")
TOOL_NUMERIC = ("dia", "loc", "rpm", "rpm_max", "feed", "plunge", "ramp", "stepover", "doc",
                "corner_r", "shank", "feed_contour", "angle", "flutes", "oal")
MATERIAL_REQUIRED = ("id", "title", "feed_scale", "rpm", "dial")
MACHINE_REQUIRED = ("field", "z_safe", "z_link", "tabs", "profile_extra")


class LibraryError(ValueError):
    pass


def _err(code, **params):
    """Ошибка библиотеки как i18n-ключ + параметры (резолвится на месте или фронтом)."""
    return {"code": code, "params": params}


def localized(rec, field, lang=None):
    """Text field of a record in the given language: <field>_<lang>, else the base field."""
    return rec.get("%s_%s" % (field, lang or i18n.DEFAULT_LANG)) or rec.get(field)


def _num(rec, key, what, errors, required):
    if key not in rec:
        if required:
            errors.append(_err("errors.library.missing_field", what=what, field=key))
        return
    v = rec[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errors.append(_err("errors.library.not_number", what=what, field=key, value=v))
    elif v < 0:
        errors.append(_err("errors.library.negative", what=what, field=key))


def validate_tool(rec):
    errors = []
    what = "фреза %r" % rec.get("id", "?")
    for k in TOOL_REQUIRED:
        if k not in rec:
            errors.append(_err("errors.library.missing_field", what=what, field=k))
    if errors:
        return errors
    if not isinstance(rec["id"], str) or not rec["id"].strip():
        errors.append(_err("errors.library.tool_empty_id"))
    if rec["type"] not in TOOL_TYPES:
        errors.append(_err("errors.library.bad_type", what=what, value=rec["type"],
                           allowed="/".join(TOOL_TYPES)))
    for k in TOOL_NUMERIC:
        _num(rec, k, what, errors, required=(k in TOOL_REQUIRED))
    if not isinstance(rec["roles"], list) or not rec["roles"]:
        errors.append(_err("errors.library.roles_list", what=what))
    else:
        for r in rec["roles"]:
            if r not in ROLES:
                errors.append(_err("errors.library.bad_role", what=what, role=r,
                                   allowed="/".join(ROLES)))
    if not errors:
        if rec["type"] == "bowl" and not rec.get("corner_r"):
            errors.append(_err("errors.library.bowl_corner_r", what=what))
        if rec["type"] == "ball" and not rec.get("corner_r"):
            errors.append(_err("errors.library.ball_corner_r", what=what))
        if rec["type"] == "roundover" and not rec.get("corner_r"):
            errors.append(_err("errors.library.roundover_corner_r", what=what))
        if rec["type"] == "vee" and not rec.get("angle"):
            errors.append(_err("errors.library.vee_angle", what=what))
        if "engrave" in rec["roles"] and (rec["type"] != "vee" or rec.get("corner_r")):
            errors.append(_err("errors.library.engrave_vee", what=what))
        if ("clear" in rec["roles"] or "rest" in rec["roles"]) and (rec["type"] != "flat" or rec["stepover"] <= 0):
            errors.append(_err("errors.library.clear_flat", what=what))
        if "angle" in rec and not (0 < rec["angle"] < 180):
            errors.append(_err("errors.library.angle_range", what=what, value=rec["angle"]))
        if "flutes" in rec and (rec["flutes"] < 1 or int(rec["flutes"]) != rec["flutes"]):
            errors.append(_err("errors.library.flutes_int", what=what, value=rec["flutes"]))
        if rec.get("corner_r", 0) > rec["dia"] / 2.0 + 1e-6:
            errors.append(_err("errors.library.corner_r_too_big", what=what))
        if rec["rpm"] > rec["rpm_max"]:
            errors.append(_err("errors.library.rpm_over_max", what=what, rpm=rec["rpm"],
                               rpm_max=rec["rpm_max"]))
        if rec["doc"] <= 0:
            errors.append(_err("errors.library.doc_positive", what=what))
        if ("rough" in rec["roles"] or "finish" in rec["roles"]) and rec["stepover"] <= 0:
            errors.append(_err("errors.library.stepover_positive", what=what))
    return errors


def validate_material(rec):
    errors = []
    what = "материал %r" % rec.get("id", "?")
    for k in MATERIAL_REQUIRED:
        if k not in rec:
            errors.append(_err("errors.library.missing_field", what=what, field=k))
    if errors:
        return errors
    for k in ("feed_scale", "rpm", "dial"):
        _num(rec, k, what, errors, True)
    if "janka" in rec and rec["janka"] is not None:
        _num(rec, "janka", what, errors, False)
    if not errors and not (0.2 <= rec["feed_scale"] <= 3.0):
        errors.append(_err("errors.library.feed_scale_range", what=what, value=rec["feed_scale"]))
    return errors


def active_router(machine):
    """Запись выбранного роутера {id, name, dial}.

    machine["router"] - id из machine["routers"]. Старый формат без списка:
    machine["router"] - название, machine["dial"] - шкала.
    """
    m = machine or {}
    rid = m.get("router")
    for r in m.get("routers") or ():
        if r.get("id") == rid:
            return r
    return {"id": None, "name": rid or "?", "dial": m.get("dial") or {}}


def dial_for(machine, rpm):
    """Положение диска (1..6) выбранного роутера для оборотов rpm.

    Шкала - таблица points [[диск, об/мин], ...] с линейной интерполяцией
    либо прямая rpm = k*диск + b.
    """
    d = active_router(machine).get("dial") or {}
    pts = d.get("points")
    if pts:
        if rpm <= pts[0][1]:
            return float(pts[0][0])
        for (d0, r0), (d1, r1) in zip(pts, pts[1:]):
            if rpm <= r1:
                return d0 + (d1 - d0) * (rpm - r0) / float(r1 - r0)
        return float(pts[-1][0])
    k, b = float(d.get("k", 5000.0)), float(d.get("b", 2000.0))
    return max(1.0, min(6.0, (rpm - b) / k))


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _valid_dial(d):
    if not isinstance(d, dict):
        return False
    if "points" not in d:
        return _is_num(d.get("k")) and d["k"] > 0 and _is_num(d.get("b"))
    pts = d["points"]
    return (isinstance(pts, list) and len(pts) >= 2
            and all(isinstance(p, list) and len(p) == 2 and all(_is_num(x) for x in p) for p in pts)
            and all(p[0] < q[0] and p[1] < q[1] for p, q in zip(pts, pts[1:])))


def _validate_routers(rec):
    routers = rec["routers"]
    if not isinstance(routers, list) or not all(isinstance(r, dict) for r in routers):
        return [_err("errors.library.routers_list")]
    errors = [_err("errors.library.router_record", id=str(r.get("id") or "?"))
              for r in routers if not (r.get("id") and r.get("name") and _valid_dial(r.get("dial")))]
    ids = [r.get("id") for r in routers]
    if len(set(map(str, ids))) != len(ids):
        errors.append(_err("errors.library.routers_list"))
    if rec.get("router") not in ids:
        errors.append(_err("errors.library.router_unknown", id=str(rec.get("router"))))
    return errors


def validate_machine(rec):
    errors = []
    what = "станок"
    for k in MACHINE_REQUIRED:
        if k not in rec:
            errors.append(_err("errors.library.missing_field", what=what, field=k))
    if errors:
        return errors
    f = rec["field"]
    if not (isinstance(f, list) and len(f) == 2 and all(isinstance(x, (int, float)) for x in f)):
        errors.append(_err("errors.library.machine_field"))
    for k in ("z_safe", "z_link", "profile_extra"):
        _num(rec, k, what, errors, True)
    t = rec["tabs"]
    for k in ("count", "len", "h", "ramp"):
        if k not in t:
            errors.append(_err("errors.library.machine_tabs_field", field=k))
    motion = rec.get("motion", {})
    if not isinstance(motion, dict):
        errors.append(_err("errors.library.machine_motion"))
    else:
        for k in ("accel_xy", "accel_z", "rapid_xy", "rapid_z", "corner"):
            if k in motion and not (_is_num(motion[k]) and motion[k] > 0):
                errors.append(_err("errors.library.machine_motion"))
                break
    if "routers" in rec:
        errors += _validate_routers(rec)
    return errors


def validate_clamp(rec):
    """Заготовка прижима: rect с size [X, Y] или circle с r; z - высота над заготовкой."""
    errors = []
    what = "clamp %r" % rec.get("id", "?")
    for k in ("id", "title", "kind", "z"):
        if rec.get(k) in (None, ""):
            errors.append(_err("errors.library.missing_field", what=what, field=k))
    if errors:
        return errors
    size = rec.get("size")
    if rec["kind"] == "rect":
        ok = isinstance(size, list) and len(size) == 2 and all(_is_num(v) and v > 0 for v in size)
    else:
        ok = rec["kind"] == "circle" and _is_num(rec.get("r")) and rec["r"] > 0
    if not ok:
        errors.append(_err("errors.library.clamp_size", id=str(rec["id"])))
    if not _is_num(rec["z"]) or rec["z"] < 0:
        errors.append(_err("errors.library.clamp_z", id=str(rec["id"])))
    return errors


class Library(object):
    def __init__(self, tools, materials, machine, data_dir=None, clamps=None, shipped_dir=None):
        self.tools = list(tools)
        self.materials = list(materials)
        self.machine = dict(machine)
        self.data_dir = data_dir
        self.shipped_dir = shipped_dir      # read-only originals when data_dir is a separate user directory
        # весь документ clamps.json: note и schema сохраняются при записи
        self.clamps_doc = dict(clamps or {"schema": 1})
        self.clamps = list(self.clamps_doc.get("clamps") or [])

    def validate(self):
        errors = []
        ids = set()
        for t in self.tools:
            errors += validate_tool(t)
            if t.get("id") in ids:
                errors.append(_err("errors.library.duplicate_tool", id=t["id"]))
            ids.add(t.get("id"))
        ids = set()
        refs = 0
        for m in self.materials:
            errors += validate_material(m)
            if m.get("id") in ids:
                errors.append(_err("errors.library.duplicate_material", id=m["id"]))
            ids.add(m.get("id"))
            refs += 1 if m.get("reference") else 0
        if self.materials and refs != 1:
            errors.append(_err("errors.library.reference_count", count=refs))
        errors += validate_machine(self.machine)
        ids = set()
        for c in self.clamps:
            errors += validate_clamp(c)
            if c.get("id") in ids:
                errors.append(_err("errors.library.duplicate_clamp", id=str(c["id"])))
            ids.add(c.get("id"))
        return errors

    def tool(self, tid):
        for t in self.tools:
            if t["id"] == tid:
                return t
        return None

    def material(self, mid):
        for m in self.materials:
            if m["id"] == mid:
                return m
        return None

    def reference_material(self):
        for m in self.materials:
            if m.get("reference"):
                return m
        return self.materials[0] if self.materials else None

    def tools_for(self, role, tool_type=None):
        return [t for t in self.tools if role in t.get("roles", ())
                and (tool_type is None or t["type"] == tool_type)]

    def dial_for(self, rpm):
        return dial_for(self.machine, rpm)

    def scaled_tool(self, tool, material):
        """Копия записи фрезы с подачами под материал и оборотами не выше паспортных."""
        t = dict(tool)
        s = float(material.get("feed_scale", 1.0))
        for k in ("feed", "plunge", "ramp", "feed_contour"):
            if k in t:
                t[k] = float(t[k]) * s
        t["rpm"] = int(min(float(material.get("rpm", t["rpm"])), float(t["rpm_max"])))
        t["dial"] = self.dial_for(t["rpm"])
        t["material"] = material["id"]
        return t


def _resolve(errors):
    """Список dict-ошибок -> список резолвленных строк (en, для ValueError-сообщения)."""
    return [i18n.t(e["code"], None, **e.get("params", {})) for e in errors]


def load(data_dir, user_dir=None):
    """user_dir: where edited files are saved; a file there replaces the one from data_dir."""
    def find(name):
        own = os.path.join(user_dir, name) if user_dir else ""
        return own if os.path.isfile(own) else os.path.join(data_dir, name)

    def rd(name):
        p = find(name)
        if not os.path.isfile(p):
            raise LibraryError(i18n.t("errors.library.file_missing", None, path=p))
        with open(p, encoding="utf-8") as f:
            try:
                return json.load(f)
            except ValueError as e:
                raise LibraryError(i18n.t("errors.library.not_json", None, path=p, err=str(e)))
    lib = Library(rd("tools.json"), rd("materials.json"), rd("machine.json"), user_dir or data_dir,
                  rd("clamps.json") if os.path.isfile(find("clamps.json")) else None,
                  shipped_dir=data_dir if user_dir else None)
    errors = lib.validate()
    if errors:
        raise LibraryError(i18n.t("errors.library.heading", None, dir=user_dir or data_dir)
                           + "\n  " + "\n  ".join(_resolve(errors)))
    return lib


def _same_as_shipped(lib, name, obj):
    if not lib.shipped_dir:
        return False
    try:
        with open(os.path.join(lib.shipped_dir, name), encoding="utf-8") as f:
            return json.load(f) == obj
    except (OSError, ValueError):
        return False


def save(lib, data_dir=None):
    data_dir = data_dir or lib.data_dir
    errors = lib.validate()
    if errors:
        raise LibraryError("\n".join(_resolve(errors)))
    files = [("tools.json", lib.tools), ("materials.json", lib.materials), ("machine.json", lib.machine)]
    if lib.clamps or any(os.path.isfile(os.path.join(d, "clamps.json")) for d in (data_dir, lib.shipped_dir) if d):
        files.append(("clamps.json", dict(lib.clamps_doc, clamps=lib.clamps)))
    os.makedirs(data_dir, exist_ok=True)
    for name, obj in files:
        p = os.path.join(data_dir, name)
        # an untouched file is not copied, so it keeps following application updates
        if not os.path.isfile(p) and _same_as_shipped(lib, name, obj):
            continue
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, p)


def upsert(lib, kind, rec):
    """Добавить или заменить запись; kind = tools | materials | clamps. Возвращает список ошибок."""
    if kind == "tools":
        errors = validate_tool(rec)
        coll = lib.tools
    elif kind == "materials":
        errors = validate_material(rec)
        coll = lib.materials
    elif kind == "clamps":
        errors = validate_clamp(rec)
        coll = lib.clamps
    else:
        return [_err("errors.library.unknown_kind", kind=kind)]
    if errors:
        return errors
    for i, r in enumerate(coll):
        if r["id"] == rec["id"]:
            coll[i] = rec
            break
    else:
        coll.append(rec)
    errors = lib.validate()
    return errors


def references_in_jobs(jobs_dir, kind, rid):
    """Какие задания ссылаются на запись (материал или фрезу).

    jobs_dir — каталог или список каталогов (пользовательские + примеры).
    """
    out = []
    dirs = [jobs_dir] if isinstance(jobs_dir, str) else list(jobs_dir or [])
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json") or fn in out:
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    j = json.load(f)
            except (OSError, ValueError):
                continue
            if kind == "materials" and j.get("material") == rid:
                out.append(fn)
            if kind == "tools" and rid in (j.get("tools") or {}).values():
                out.append(fn)
    return out


def remove(lib, kind, rid, jobs_dir=None):
    coll = {"tools": lib.tools, "materials": lib.materials, "clamps": lib.clamps}.get(kind)
    if coll is None:
        return [_err("errors.library.unknown_kind", kind=kind)]
    if not any(r["id"] == rid for r in coll):
        return [_err("errors.library.not_found", id=rid)]
    used = references_in_jobs(jobs_dir, kind, rid)
    if used:
        return [_err("errors.library.in_use", id=rid, jobs=", ".join(used))]
    coll[:] = [r for r in coll if r["id"] != rid]
    return lib.validate()
