# -*- coding: utf-8 -*-
"""Маленький локальный сервер: JSON API + статическая страница ui/.

Слушает только 127.0.0.1. Однопоточный: генерация - блокирующий запрос (решение
из PLAN.md board_v3). Ошибки уходят клиенту как JSON {"error": ...} без трейсбека.

  GET  /                          страница ui/index.html ({{VERSION}} подставляется)
  GET  /ui/<file>                 статика из ui/
  GET  /api/doctor                OpenSCAD, версия, фигуры, наборы
  GET  /api/library               {tools, materials, machine, clamps, dials}
  POST /api/library/tools         запись фрезы (добавить/заменить)      -> {ok, errors}
  POST /api/library/materials     запись материала
  POST /api/library/machine       весь объект станка
  DELETE /api/library/<kind>/<id> удалить (отказ, если запись используется заданием)
  GET  /api/shapes                [{name, presets, params}]
  GET  /api/jobs, /api/jobs/<name>; POST /api/jobs (сохранить); DELETE /api/jobs/<name>
  POST /api/plan                  тело = задание -> {design, plan}
  POST /api/clamps                тело = задание -> состояние каждого прижима (selection.clamps), без подбора фрез
  POST /api/generate              тело = задание -> {ok, verdict, report, files, run}
  POST /api/sheet/layout          {name, parts: [{job, count}], blank: [x, y, z], gap, rotate, programs, keepouts}
                                  -> {placed, left, total, used, blank, gap, border}: разные задания на одной заготовке
  POST /api/sheet/generate        то же тело -> раскладка и ответ как у /api/generate
  POST /api/surface               торцовка   -> прогон out/surface/<stamp>
  POST /api/relief                рельеф из фото -> прогон out/relief/<stamp>
  GET  /api/laser                 лазер: data/laser.json и пределы полей
  POST /api/laser                 рез, линии, заливка, тестовая сетка -> прогон out/laser/<stamp>; preview: true -
                                  только картинка; при ошибках проверки ok = false и ничего не записано
  GET  /api/runs                  список прогонов (новые первыми); kind = relief | surface у прогонов без задания,
                                  preview - адрес картинки прогона или null
  GET  /api/runs/<job>/<stamp>    design.json прогона
  GET  /runs/<job>/<stamp>/<file> файлы прогона (nc/*.nc, report.txt, job_sheet.md, preview.svg или preview.png,
                                  model.stl, machined.bin, design.json, run.zip)
  GET  /api/preview.svg?shape=&preset=&<param>=...   быстрый вид сверху без траекторий
  GET  /api/thumb.svg?job= | ?shape=&preset= | ?art=  миниатюра задания, фигуры или рисунка гравировки (из кэша);
                                  422 thumb.notBuilt {why} - нарисовать нечего
  GET  /api/section?shape=&preset=&<param>=...&section_y=   разрез заготовки вдоль X (preview.section)
"""

import http.server
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
import unicodedata
import urllib.parse

def _load_env_fallback():
    for fpath in [os.path.expanduser("~/.zshrc"), os.path.expanduser("~/.bashrc")]:
        if os.path.exists(fpath):
            try:
                with open(fpath, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("export DEEPSEEK_API_KEY=") and not os.getenv("DEEPSEEK_API_KEY"):
                            v = line.split("=", 1)[1].strip("'\" ")
                            os.environ["DEEPSEEK_API_KEY"] = v
            except Exception:
                pass

_load_env_fallback()

from . import VERSION, full_version
from . import i18n, paths
from .design.model import Message
from .library import store
from .jobs import jobfile
from .jobs import run as runmod

SAFE = re.compile(r"[A-Za-z0-9_.\-]{1,80}\Z")
PART = re.compile(r"[\w.\-]{1,80}\Z")      # часть адреса: имя задания может быть на любом языке
RUN_FILES = re.compile(r"^(nc/[A-Za-z0-9_.\-]+\.nc|report\.txt|job_sheet\.md|preview\.(?:svg|png)|model\.stl|machined\.bin|design\.json|run\.zip)$")
UI_EXT = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}
FILE_TYPES = {".nc": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8",
              ".svg": "image/svg+xml", ".png": "image/png", ".stl": "application/octet-stream", ".bin": "application/octet-stream",
              ".json": "application/json; charset=utf-8", ".zip": "application/zip"}


def _decode_image(s):
    import base64
    if not isinstance(s, str):
        return None
    payload = s.split(",", 1)[1] if s.startswith("data:") else s
    if not payload:
        return None
    try:
        return base64.b64decode(payload)
    except Exception:
        return None


def _png(arr):
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def _b64(data):
    import base64
    return base64.b64encode(data).decode("ascii")


def _hillshade_b64(heights):
    import base64
    import io
    import numpy as np
    from PIL import Image
    z = np.asarray(heights, dtype=np.float32)
    if z.size == 0:
        return ""
    gy, gx = np.gradient(z)
    L = np.array([-0.5, -0.5, 0.75], dtype=np.float32)
    L = L / np.linalg.norm(L)
    nx = -gx
    ny = -gy
    nz = np.float32(1.0)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    shade = (nx * L[0] + ny * L[1] + nz * L[2]) / norm
    shade = (shade - shade.min()) / (shade.max() - shade.min() + 1e-9)
    arr = (shade * 255.0).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class ApiError(Exception):
    def __init__(self, status, code, params=None):
        Exception.__init__(self, code)
        self.status = status          # HTTP-статус
        self.code = code              # i18n-ключ
        self.params = dict(params) if params else {}


def _code_state():
    """Files of the program as they are on the disk now."""
    top, out = os.path.dirname(os.path.abspath(__file__)), []
    for d, _dirs, names in os.walk(top):
        for fn in names:
            if fn.endswith(".py"):
                st = os.stat(os.path.join(d, fn))
                out.append((os.path.join(d, fn), st.st_mtime_ns, st.st_size))
    return sorted(out)


def make_handler(root, user_jobs_dir=None):
    """user_jobs_dir: where user jobs are saved; default $BOARDCAM_JOBS_DIR or ~/boardcam-data/jobs.
    <root>/jobs holds the read-only example jobs. Runs, new shapes and library edits go to the data root,
    see paths.py."""
    from .design.artwork import ArtworkError
    from .jobs.dirs import JobDirs, save_artwork, user_art_dir, user_jobs_dir as _default_user_dir
    from .preview.thumbs import ThumbError, Thumbs
    ui_dir = os.path.join(root, "ui")
    out_dir = paths.out_dir(root)
    jobs = JobDirs(os.path.join(root, "jobs"), user_jobs_dir or _default_user_dir())
    art_dir = user_art_dir(jobs.user)
    thumbs = Thumbs(root, jobs, art_dir)
    shapes_dir = paths.shapes_dir(root)     # new and edited shapes; read through paths.shape_file()
    openscad = []                           # the program found by the first /api/section
    started = _code_state()                 # the page is read from the disk, the code of the server is not

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "boardcam/" + full_version()

        def log_message(self, *a):
            pass

        # ---------------------------------------------------------------- helpers
        def _send(self, code, ctype, body, extra=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False))

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 30 * 1024 * 1024:
                raise ApiError(413, "errors.http.body_too_large")
            raw = self.rfile.read(n) if n else b""
            if not raw:
                return {}
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError as e:
                raise ApiError(400, "errors.http.body_not_json", {"err": str(e)})

        def _route(self, method):
            parsed = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
            path = parsed.path
            # сначала делим, потом раскрываем %XX: «%2F» не станет разделителем
            parts = [unicodedata.normalize("NFC", urllib.parse.unquote(p)) for p in path.split("/") if p]
            self.lang = i18n.resolve_lang(self.headers.get("Accept-Language"), q)
            try:
                if any(p in (".", "..") or not PART.match(p) for p in parts):
                    raise ApiError(404, "errors.http.not_found")
                self._dispatch(method, path, parts, q)
            except ApiError as e:
                self._json({"error": {"code": e.code, "params": e.params}}, e.status)
            except ArtworkError as e:
                self._json({"error": {"code": e.code, "params": e.params}}, 400)
            except Exception as e:      # noqa: BLE001 - любую ошибку показываем клиенту кодом
                print("[boardcam.server] %s %s: %s" % (method, self.path, e), file=sys.stderr)
                traceback.print_exc()
                self._json({"error": {"code": "errors.api.internal", "params": {"msg": str(e)}}}, 500)

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_DELETE(self):
            self._route("DELETE")

        # ---------------------------------------------------------------- routes
        def _dispatch(self, method, path, parts, q):
            if method == "GET" and (path == "/" or path == "/index.html"):
                return self._page()
            if method == "GET" and len(parts) == 2 and parts[0] == "ui":
                return self._static(os.path.join(ui_dir, parts[1]), UI_EXT)
            if method == "GET" and parts[:2] == ["api", "doctor"]:
                return self._json(self._doctor())
            if method == "GET" and parts == ["api", "locales"]:
                return self._locales()
            if method == "GET" and len(parts) == 2 and parts[0] == "locales":
                return self._locale_file(parts[1])
            if parts[:2] == ["api", "library"]:
                return self._library(method, parts[2:])
            if method == "GET" and parts == ["api", "shapes"]:
                return self._json(self._shapes())
            if method == "GET" and parts == ["api", "shapes", "mtime"]:
                return self._shapes_mtime(q)
            if method == "GET" and parts == ["api", "sketch", "models"]:
                return self._sketch_models()
            if method == "POST" and parts == ["api", "sketch", "process"]:
                return self._sketch_process()
            if method == "POST" and parts == ["api", "sketch", "read"]:
                return self._sketch_read()
            if method == "POST" and parts == ["api", "sketch", "trace"]:
                return self._sketch_trace()
            if method == "POST" and parts == ["api", "sketch", "open"]:
                return self._sketch_open()
            if method == "POST" and parts == ["api", "shapes", "import"]:
                return self._shape_import()
            if method == "POST" and parts == ["api", "artwork"]:
                return self._artwork()
            if parts[:2] == ["api", "jobs"]:
                return self._jobs(method, parts[2:])
            if method == "POST" and parts == ["api", "plan"]:
                return self._plan()
            if method == "POST" and parts == ["api", "clamps"]:
                return self._clamps()
            if method == "POST" and parts == ["api", "generate"]:
                return self._generate()
            if method == "POST" and parts in (["api", "sheet", "layout"], ["api", "sheet", "generate"]):
                return self._sheet(parts[2] == "generate")
            if method == "POST" and parts == ["api", "surface"]:
                return self._surface()
            if method == "POST" and parts == ["api", "runs", "delete"]:
                return self._runs_delete()
            if method == "GET" and parts[:2] == ["api", "runs"]:
                return self._runs(parts[2:])
            if method == "GET" and parts[:1] == ["runs"] and len(parts) in (4, 5):
                return self._run_file(parts[1:])
            if method == "GET" and parts == ["api", "preview.svg"]:
                return self._preview(q)
            if method == "GET" and parts == ["api", "thumb.svg"]:
                return self._thumb(q)
            if method == "GET" and parts == ["api", "section"]:
                return self._section(q)
            if method == "POST" and parts == ["api", "relief"]:
                return self._relief()
            if method in ("GET", "POST") and parts == ["api", "laser"]:
                return self._laser(method)
            raise ApiError(404, "errors.http.not_found")

        def _page(self):
            p = os.path.join(ui_dir, "index.html")
            if not os.path.isfile(p):
                raise ApiError(404, "errors.http.not_found")
            with io.open(p, encoding="utf-8") as f:
                page = f.read().replace("{{VERSION}}", full_version())
            self._send(200, "text/html; charset=utf-8", page)

        def _static(self, full, types):
            ext = os.path.splitext(full)[1].lower()
            if ext not in types or not os.path.isfile(full):
                raise ApiError(404, "errors.http.not_found")
            with open(full, "rb") as f:
                self._send(200, types[ext], f.read())

        def _lib(self):
            return store.load(*paths.library_dirs(root))

        def _locales(self):
            return self._json({"languages": [{"code": c, "name": n} for c, n in i18n.available_languages()]})

        def _locale_file(self, fn):
            if not SAFE.match(fn) or not fn.endswith(".json"):
                raise ApiError(404, "errors.http.not_found")
            p = os.path.join(i18n.LOCALES_DIR, fn)
            if not os.path.isfile(p):
                raise ApiError(404, "errors.http.not_found")
            with open(p, "rb") as f:
                self._send(200, "application/json; charset=utf-8", f.read())

        def _doctor(self):
            from .scad import runner
            p = runner.find_openscad()
            osc = None
            if p:
                try:
                    o = runner.OpenScad(p)
                    osc = {"path": p, "version": o.version, "manifold": o.manifold}
                except Exception as e:  # noqa: BLE001
                    osc = {"path": p, "error": str(e)}
            lib_err = None
            try:
                self._lib()
            except Exception as e:  # noqa: BLE001
                lib_err = str(e)
            return {"version": full_version(), "restart": _code_state() != started, "openscad": osc, "openscad_missing": None if osc else runner.MISSING_TEXT,
                    "library_error": lib_err, "shapes": self._shapes(), "root": root}

        def _shapes(self):
            from .scad import runner
            from .sweep import shape_params
            out = []
            for name in paths.shape_names(root):
                full_p = paths.shape_file(root, name)
                try:
                    mtime = os.path.getmtime(full_p)
                except OSError:
                    mtime = 0
                params = shape_params(full_p)
                out.append({"name": name, "file": "shapes/" + name + ".scad",
                            "mtime": mtime,
                            "presets": runner.read_presets(full_p[:-5] + ".json"),
                            "params": params})
            return out

        def _shapes_mtime(self, q):
            from . import sketch
            if "name" in q:
                name = q["name"].strip()
                if not SAFE.match(name):
                    raise ApiError(400, "errors.shape.invalid_name")
                p = paths.shape_file(root, name)
                info = sketch.get_shape_info(name, os.path.dirname(p))
                if q.get("code") == "1" and info.get("exists"):
                    try:
                        with io.open(p, encoding="utf-8") as f:
                            info["code"] = f.read()
                    except Exception as e:
                        info["code_error"] = str(e)
                return self._json(info)
            m = {}
            for name in paths.shape_names(root):
                try:
                    m[name] = os.path.getmtime(paths.shape_file(root, name))
                except OSError:
                    pass
            return self._json({"shapes": m})

        def _sketch_models(self):
            from . import sketch
            return self._json(sketch.get_available_models(sketch.api_keys()))

        def _sketch_process(self):
            from . import sketch
            b = self._body()
            img = b.get("image")
            if not img:
                raise ApiError(400, "errors.sketch.no_image")
            name = (b.get("name") or ("sketch_" + time.strftime("%Y%m%d_%H%M%S"))).strip()
            if not SAFE.match(name):
                raise ApiError(400, "errors.shape.invalid_chars")
            if not b.get("overwrite") and os.path.exists(paths.shape_file(root, name)):
                raise ApiError(409, "errors.sketch.exists", {"name": name})
            open_scad = bool(b.get("open_scad", True))
            prompt = b.get("prompt")
            try:
                raw_code = sketch.call_vision(img, prompt, b.get("model"), sketch.api_keys(), self.lang)
            except Exception as e:
                raise ApiError(500, "errors.sketch.recognition", {"err": str(e)})

            code = sketch.clean_scad_code(raw_code)
            os.makedirs(shapes_dir, exist_ok=True)
            scad_path = os.path.join(shapes_dir, name + ".scad")
            with io.open(scad_path, "w", encoding="utf-8") as f:
                f.write(code + "\n")

            json_path = os.path.join(shapes_dir, name + ".json")
            if not os.path.isfile(json_path):
                with io.open(json_path, "w", encoding="utf-8") as f:
                    f.write("{}\n")

            scad_opened = False
            if open_scad:
                scad_opened = sketch.open_in_openscad(scad_path)

            st = os.stat(scad_path)
            return self._json({
                "ok": True,
                "name": name,
                "file": "shapes/" + name + ".scad",
                "code": code,
                "mtime": st.st_mtime,
                "openscad_opened": scad_opened
            })

        def _sketch_read(self):
            """Размеры с фото эскиза; единственный запрос вкладки, который отправляет фото наружу."""
            from . import sketch
            b = self._body()
            if not isinstance(b.get("image"), str) or not b["image"]:
                raise ApiError(400, "errors.sketch.no_image")
            try:
                return self._json(sketch.read_sizes(b["image"], b.get("model"), sketch.api_keys(), self.lang))
            except Exception as e:          # noqa: BLE001 - причину показываем клиенту
                raise ApiError(502, "errors.sketch.recognition", {"err": str(e)})

        def _sketch_trace(self):
            """Обводка эскиза на этом компьютере; с save - ещё и запись формы."""
            import base64
            from . import trace_import
            b = self._body()
            if not isinstance(b.get("image"), str) or not b["image"]:
                raise ApiError(400, "errors.sketch.no_image")

            def number(field, value, optional=False):
                lo, hi = trace_import.LIMITS[field]
                if optional and value in (None, "", 0):
                    return 0.0
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
                    raise ApiError(400, "errors.sketch.number_" + field, {"min": lo, "max": hi})
                return float(value)

            size = b.get("size")
            if not isinstance(size, list) or len(size) != 2:
                size = [None, None]
            size = [number("size", v, optional=True) for v in size]
            if not any(size):
                number("size", None)
            thick, pocket = number("thickness", b.get("thickness")), bool(b.get("pocket", True))
            depth = number("pocket_depth", b.get("pocket_depth")) if pocket else 12.0
            rotate = b.get("rotate", 0)
            if rotate not in (0, 90, 180, 270):
                raise ApiError(400, "errors.sketch.rotate")
            name = str(b.get("name") or "sketch").strip()
            if not SAFE.match(name):
                raise ApiError(400, "errors.shape.invalid_chars")
            target = os.path.join(shapes_dir, name + ".scad")
            if b.get("save") and not b.get("overwrite") and os.path.exists(paths.shape_file(root, name)):
                raise ApiError(409, "errors.sketch.exists", {"name": name})

            fd, tmp = tempfile.mkstemp(suffix=".jpg")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(base64.b64decode(b["image"].split(",", 1)[-1]))
                code, seen = trace_import.trace_photo(
                    tmp, name, size, thick, depth, rotate, pocket, bool(b.get("cropped")), bool(b.get("outer")),
                    out_dir=os.path.join(out_dir, "trace"), lang=self.lang)
            except Exception as e:          # noqa: BLE001 - причину показываем клиенту
                raise ApiError(400, "errors.shape.trace_failed", {"err": str(e)})
            finally:
                os.unlink(tmp)
            if seen["pocket"] and depth > thick - 3:
                seen["errors"].append(i18n.t("errors.sketch.too_deep", self.lang, depth=depth, thick=thick))
            if b.get("save"):
                if seen["errors"]:
                    raise ApiError(400, "errors.shape.trace_failed", {"err": "; ".join(seen["errors"])})
                self._write_shape(name, code)
                seen.update(name=name, file="shapes/" + name + ".scad", code=code, mtime=os.path.getmtime(target))
            return self._json(seen)

        def _shape_import(self):
            """Фото/скан рисунка -> shapes/<имя>.scad (обводка OpenCV)."""
            from . import trace_import
            b = self._body()
            img = b.get("image")
            if not img:
                raise ApiError(400, "errors.shape.no_image")
            name = (b.get("name") or ("shape_" + time.strftime("%Y%m%d_%H%M%S"))).strip()
            if not SAFE.match(name):
                raise ApiError(400, "errors.shape.invalid_chars")
            raw = img.split(",", 1)[1] if "," in str(img) else str(img)
            try:
                import base64
                data = base64.b64decode(raw)
            except Exception:
                raise ApiError(400, "errors.shape.no_image")
            if os.path.splitext(str(b.get("filename") or ""))[1].lower() in (".svg", ".dxf"):
                return self._drawing_import(b, name, data)
            ext = ".png" if data[:4] == b"\x89PNG" else ".jpg"
            fd, tmp = tempfile.mkstemp(suffix=ext)
            try:
                os.write(fd, data)
                os.close(fd)
                code, spec, res, notes = trace_import.build(
                    tmp, name, size=b.get("size"), thickness=b.get("thickness"),
                    pocket_depth=b.get("pocket_depth"), with_pocket=bool(b.get("pocket")),
                    out_dir=os.path.join(out_dir, "trace"),
                    lang=self.lang)
            except Exception as e:          # noqa: BLE001 - причину показываем клиенту
                raise ApiError(400, "errors.shape.trace_failed", {"err": str(e)})
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            self._write_shape(name, code)
            return self._json({"ok": True, "name": name, "file": "shapes/" + name + ".scad",
                               "size": res.size_mm, "points": len(res.outline_pts),
                               "pocket": bool(res.pocket_pts), "assumptions": [],
                               "notes": [{"code": c, "params": dict(p)} for c, p in notes]})

        def _write_shape(self, name, code):
            os.makedirs(shapes_dir, exist_ok=True)
            with io.open(os.path.join(shapes_dir, name + ".scad"), "w", encoding="utf-8") as f:
                f.write(code + "\n")
            json_path = os.path.join(shapes_dir, name + ".json")
            if not os.path.isfile(json_path):
                with io.open(json_path, "w", encoding="utf-8") as f:
                    f.write("{}\n")

        def _drawing_import(self, b, name, data):
            """SVG или DXF -> shapes/<имя>.scad: самый большой контур - край, внутри него карманы."""
            from .design import artwork, drawing
            from .trace_import import parse_size
            num = lambda k: float(b[k]) if b.get(k) not in (None, "") else None     # noqa: E731
            try:
                code, info = drawing.build(data, str(b["filename"]), name, size=parse_size(b.get("size")),
                                           thickness=num("thickness"), pocket_depth=num("pocket_depth"),
                                           with_pocket=bool(b.get("pocket")))
            except (artwork.ArtworkError, drawing.DrawingError) as e:
                raise ApiError(400, "errors.shape.drawing", {"why": i18n.t(e.code, self.lang, **e.params)})
            except (TypeError, ValueError, OverflowError) as e:
                raise ApiError(400, "errors.shape.drawing", {"why": str(e)})
            self._write_shape(name, code)
            return self._json({"ok": True, "name": name, "file": "shapes/" + name + ".scad", "size": info["size"],
                               "points": info["points"], "pocket": info["pockets"] > 0, "pockets": info["pockets"],
                               "skipped": info["skipped"], "assumptions": [],
                               "notes": [{"code": c, "params": dict(p, name=str(b["filename"]))} for c, p in info["notes"]]})

        def _artwork(self):
            """SVG или DXF {name, data: base64} -> папка рисунков; в ответе размер и что не прочиталось."""
            import base64
            from .design import artwork
            b = self._body()
            name, raw = b.get("name"), b.get("data")
            if not isinstance(name, str) or not isinstance(raw, str):
                raise ApiError(400, "errors.art.type", {"name": str(name)[:80]})
            try:
                data = base64.b64decode(raw.split(",", 1)[-1])
            except ValueError as e:
                raise ApiError(400, "errors.art.read", {"err": str(e)})
            geom, notes = artwork.parse(data, name)
            x0, y0, x1, y1 = geom.bounds
            return self._json({"file": save_artwork(name, data, art_dir), "width": round(x1 - x0, 2),
                               "height": round(y1 - y0, 2),
                               "notes": [{"code": c, "params": dict(p, name=name)} for c, p in notes]})

        def _sketch_open(self):
            from . import sketch
            b = self._body()
            name = (b.get("name") or "").strip()
            if not SAFE.match(name):
                raise ApiError(400, "errors.shape.invalid_name")
            p = paths.editable_shape(root, name)
            if not os.path.isfile(p):
                raise ApiError(404, "errors.shape.not_found")
            opened = sketch.open_in_openscad(p)
            return self._json({"ok": True, "opened": opened})

        def _library(self, method, rest):
            lib = self._lib()
            if method == "GET" and not rest:
                return self._json({"tools": lib.tools, "materials": lib.materials, "machine": lib.machine,
                                   "clamps": lib.clamps,
                                   "dials": {m["id"]: round(lib.dial_for(m["rpm"]), 1) for m in lib.materials}})
            if method == "POST" and len(rest) == 1 and rest[0] in ("tools", "materials", "clamps"):
                errors = store.upsert(lib, rest[0], self._body())
                if not errors:
                    store.save(lib)
                return self._json({"ok": not errors, "errors": errors})
            if method == "POST" and rest == ["machine"]:
                m = self._body()
                errors = store.validate_machine(m)
                if not errors:
                    lib.machine = m
                    store.save(lib)
                return self._json({"ok": not errors, "errors": errors})
            if method == "DELETE" and len(rest) == 2 and rest[0] in ("tools", "materials", "clamps"):
                errors = store.remove(lib, rest[0], rest[1], jobs.dirs())
                if not errors:
                    store.save(lib)
                return self._json({"ok": not errors, "errors": errors})
            raise ApiError(404, "errors.http.not_found")

        def _jobs(self, method, rest):
            if method == "GET" and not rest:
                return self._json(jobs.list())
            if method == "GET" and len(rest) == 1:
                p = jobs.find(rest[0])
                if p is None:
                    raise ApiError(404, "errors.http.not_found")
                return self._json(jobfile.load_job(p))
            if method == "POST" and not rest:
                try:
                    job = jobfile.validate_job(self._body())
                except jobfile.JobError as e:
                    raise ApiError(400, e.code, e.params)
                jobs.save(job)
                return self._json({"ok": True, "name": job["name"]})
            if method == "DELETE" and len(rest) == 1:
                try:
                    removed = jobs.delete(rest[0])
                except jobfile.JobError as e:
                    raise ApiError(403, e.code, e.params)
                if not removed:
                    raise ApiError(404, "errors.http.not_found")
                return self._json({"ok": True})
            raise ApiError(404, "errors.http.not_found")

        def _job_from_body(self):
            body = self._body()
            if set(body.keys()) <= {"name"} and body.get("name"):
                p = jobs.find(str(body["name"]))
                if p is None:
                    raise ApiError(404, "errors.http.not_found")
                return jobfile.load_job(p)
            try:
                return jobfile.validate_job(body)
            except jobfile.JobError as e:
                raise ApiError(400, e.code, e.params)

        def _plan(self):
            from .selection import rules
            job = self._job_from_body()
            lib = self._lib()
            design, _stl = runmod.design_for_job(job, root, lib, want_stl=False, art_dir=art_dir)
            plan = rules.plan(design, lib, job.get("material"), job.get("tools"), job.get("options"), lang=self.lang)
            d = design.to_dict()
            d.pop("outline", None)
            d.pop("engravings", None)
            d["pockets"] = [{"id": p.id, "area_cm2": round(p.area / 100.0, 1), "depth": p.depth,
                             "floor_fillet_r": p.floor_fillet_r, "parts": len(p.regions)} for p in design.pockets]
            return self._json({"design": d, "plan": plan.to_dict()})

        def _clamps(self):
            from .selection import clamps
            job = self._job_from_body()
            lib = self._lib()
            design, _stl = runmod.design_for_job(job, root, lib, want_stl=False, art_dir=art_dir)
            return self._json(clamps.check(design, lib, job.get("material"), job.get("tools"), job.get("options"),
                                           lang=self.lang))

        def _generate(self):
            job = self._job_from_body()
            lib = self._lib()
            design, plan, res = runmod.run_job(job, root, lib, lang=self.lang, art_dir=art_dir)
            if res is None:
                return self._json({"ok": False, "refused": True, "plan": plan.to_dict(),
                                   "design_messages": [m.to_dict() for m in design.messages]})
            return self._json(dict(self._run_answer(job["name"], res), plan=plan.to_dict()))

        def _run_answer(self, name, res):
            base = "/runs/%s/%s/" % (name, res.stamp)
            files = [dict(f, url=base + "nc/" + f["name"]) for f in res.files]
            return {"ok": res.ok, "verdict": res.verdict, "report": res.report, "files": files,
                    "run": {"job": name, "stamp": res.stamp, "url": base}}

        def _sheet(self, generate):
            from .jobs import sheet as sheetmod
            try:
                request = sheetmod.validate(self._body())
                if not generate:
                    sheet = sheetmod.lay_out(sheetmod.prepare(request, jobs, root, self._lib(), self.lang, art_dir=art_dir))
                    return self._json(sheet.to_dict())
                sheet, res = sheetmod.run_sheet(request, jobs, root, self._lib(), lang=self.lang, art_dir=art_dir)
            except (sheetmod.SheetError, jobfile.JobError) as e:
                raise ApiError(400, e.code, e.params)
            if res is None:
                left = Message("error", "errors.sheet.fit", params={"list": sheetmod.listed(sheet.left)})
                return self._json(dict(sheet.to_dict(), ok=False, refused=True, plan={"refusals": [left.to_dict()], "notes": []}))
            return self._json(dict(sheet.to_dict(), **self._run_answer(request["name"], res)))

        def _surface(self):
            from .jobs import direct
            from .surface import generate, _Blank, surface_preview_svg
            from .post.redline import render
            t_start = time.time()
            body = self._body()
            try:
                width = float(body.get("width", 200.0))
                height = float(body.get("height", 200.0))
                depth = float(body.get("depth", 1.0))
                step = float(body.get("step", 0.5))
                overlap = float(body.get("overlap", 0.4))
            except (ValueError, TypeError) as e:
                raise ApiError(400, "errors.surface.bad_params", {"err": str(e)})
            kos_raw = body.get("keepouts") or []
            try:
                jobfile._validate_keepouts(kos_raw)
            except jobfile.JobError as e:
                raise ApiError(400, e.code, e.params)
            from .relief import keepout
            kos = keepout.normalize(kos_raw)

            lib = self._lib()
            tools = lib.tools
            tool_id = body.get("tool")
            tool = None
            if tool_id:
                for t in tools:
                    if t.get("id") == tool_id:
                        tool = t
                        break
            if not tool:
                surf_tools = [t for t in tools if "surface" in t.get("roles", [])]
                tool = surf_tools[0] if surf_tools else (tools[0] if tools else None)
            if not tool:
                tool = {"id": "dummy", "name": "12mm flat endmill", "dia": 12.0, "shank": 12.0,
                        "rpm": 18000, "feed": 2000, "plunge": 500, "ramp": 800}

            machine = lib.machine
            gcode, z_safe = generate(width, height, depth, step, overlap, tool, machine, lang=self.lang,
                                     keepouts=kos)
            errors = keepout.check(gcode.moves[1:], kos, float(tool["dia"]) / 2.0)
            warnings = []
            if kos and z_safe > float(machine.get("z_safe", 5.0)) + 1e-9:
                warnings.append({"code": "relief.keepout_z", "params": {"z": z_safe}})
            if kos:
                warnings.append({"code": "surface.keepoutUncut", "params": {"n": len(kos)}})
            svg = surface_preview_svg(width, height, gcode.segs, tool, lang=self.lang, keepouts=kos)
            stamp = runmod.free_stamp(os.path.join(out_dir, "surface"))
            blank = _Blank(width, height, depth)        # the thickness is not asked: the layer that is cut off
            ctx = {
                "z_safe": z_safe,
                "blank": blank,
                "machine": machine,
                "shape": "surface",
                "preset": None,
                "job": "surface",
                "stamp": stamp,
                "zero": i18n.t("machine.zero_corner", self.lang),
                "whole_blank": True,
                "openscad_version": "-",
                "material": "-",
            }
            title = i18n.t("surface.title", self.lang, w=width, h=height, d=depth)
            nc_text = render(title, tool, ctx, gcode, lang=self.lang)

            facts = [i18n.t("surface.report.area", self.lang, w=width, h=height,
                            zero=i18n.t("report.product.zero_corner", self.lang)),
                     i18n.t("surface.report.cut", self.lang, d=depth, step=step, overlap=overlap * 100.0)]
            if kos:
                facts.append(i18n.t("runs.report.zones", self.lang, n=len(kos)))
            res = direct.save("surface", out_dir, stamp, blank, facts, [direct.Program("surface", tool, title, gcode, nc_text)],
                              svg, machine, errors, warnings, t_start, lang=self.lang)
            answer = self._run_answer("surface", res)

            preview_lines = nc_text.splitlines()[:60]
            return self._json(dict(answer, **{
                # ok = the request succeeded; safe/verdict = the program may run on the machine.
                "ok": True,
                "safe": res.ok,
                "filename": res.files[0]["name"],
                "lines": len(nc_text.splitlines()),
                "size_bytes": len(nc_text.encode("utf-8")),
                "tool": tool["name"],
                "keepouts": len(kos),
                "warnings": warnings,
                "errors": errors,
                "preview_svg": svg,
                "download_url": answer["files"][0]["url"],
                "preview": "\n".join(preview_lines)
            }))

        def _relief(self):
            from .post.redline import render as post_render
            import numpy as np

            from .jobs import direct
            from .relief import depth, keepout, relief as relmod, simulate, toolpath
            from .relief import preview as relpreview
            from .relief.validate import validate
            from .surface import _Blank

            t_start = time.time()
            b = self._body()
            raw = _decode_image(b.get("image"))
            if not raw:
                raise ApiError(400, "errors.relief.no_image")

            def num(key, default):
                try:
                    return float(b.get(key, default))
                except (TypeError, ValueError):
                    raise ApiError(400, "errors.relief.bad_params", {"k": key})

            width = num("width", 200.0)
            height = num("height", 200.0)
            max_depth = num("max_depth", 5.0)
            stock_thickness = num("stock_thickness", 20.0)
            contrast = num("contrast", 1.0)
            blur = num("blur", 0.0)
            edge_crop = int(num("edge_crop", 0))
            invert = bool(b.get("invert", False))
            # Blank (stock) size and relief placement on it; defaults: blank = relief.
            blank_w = num("blank_width", width)
            blank_h = num("blank_height", height)
            ox = num("offset_x", 0.0)
            oy = num("offset_y", 0.0)
            if min(width, height, blank_w, blank_h) <= 0:
                raise ApiError(400, "errors.relief.bad_params", {"k": "width"})
            if (ox < -1e-6 or oy < -1e-6 or ox + width > blank_w + 1e-6
                    or oy + height > blank_h + 1e-6):
                raise ApiError(400, "errors.relief.outside_blank",
                               {"w": width, "h": height, "x": ox, "y": oy,
                                "bw": blank_w, "bh": blank_h})
            kos_raw = b.get("keepouts") or []
            try:
                jobfile._validate_keepouts(kos_raw)
            except jobfile.JobError as e:
                raise ApiError(400, e.code, e.params)
            kos = keepout.normalize(kos_raw)
            try:
                raster_angle = toolpath.normalize_raster_angle(b.get("raster_angle", 0))
            except ValueError:
                raise ApiError(400, "errors.relief.bad_params", {"k": "raster_angle"})

            lib = self._lib()

            def post_tool(rec, params):
                t = dict(rec)
                t["rpm"] = int(params["rpm"])
                t["feed"] = params["feed"]
                t["plunge"] = params["plunge"]
                t["ramp"] = rec.get("ramp") or params["plunge"]
                t["dia"] = params["dia"]
                t["dial"] = lib.dial_for(params["rpm"])
                t["name"] = rec.get("name") or rec.get("title") or rec.get("id")
                return t

            def resolve_tool(spec, role, allowance=0.5):
                """spec (dict со строкой id) → (params, rec): параметры фрезы + запись.

                Фрезы берутся из библиотеки; id — spec["tool"] или сама строка.
                Если id не задан/не найден — фреза по роли (первая подходящая,
                иначе любая). Без фрез в библиотеке — ошибка.
                """
                tid = None
                if isinstance(spec, str):
                    tid = spec
                elif isinstance(spec, dict):
                    tid = spec.get("tool")
                    if "allowance" in spec:
                        try:
                            allowance = float(spec["allowance"])
                        except (TypeError, ValueError):
                            pass
                rec = lib.tool(str(tid)) if tid else None
                if tid and rec is None:
                    raise ApiError(400, "errors.relief.tool_not_found", {"id": str(tid)})
                if rec is None:
                    cands = lib.tools_for(role) or lib.tools
                    if role == "finish":
                        cands = toolpath.rank_finish_tools(cands)
                    rec = cands[0] if cands else None
                if rec is None:
                    raise ApiError(400, "errors.relief.no_tools")
                return toolpath.tool_params(rec, role, allowance), rec

            rough, rough_rec = resolve_tool(b.get("rough"), "rough", allowance=0.5)
            finish, finish_rec = resolve_tool(b.get("finish"), "finish")

            machine = dict(lib.machine or {})
            notes = []
            if str(finish.get("type") or "").lower() != "ball":
                notes.append({"code": "relief.finish_not_ball",
                              "params": {"tool": finish_rec.get("name") or finish_rec.get("id"),
                                         "type": finish.get("type"), "dia": float(finish["dia"])}})
            if kos:
                z_need = keepout.max_height(kos) + 2.0
                if z_need > float(machine.get("z_safe", 9.0)):
                    machine["z_safe"] = z_need
                    notes.append({"code": "relief.keepout_z", "params": {"z": z_need}})

            def ctx_for(stamp):
                return {
                    "z_safe": float(machine.get("z_safe", 9.0)),
                    "blank": _Blank(blank_w, blank_h, stock_thickness),
                    "machine": machine,
                    "shape": "relief",
                    "preset": None,
                    "job": "relief",
                    "stamp": stamp,
                    "zero": i18n.t("machine.zero_corner", self.lang),
                    "whole_blank": True,
                    "openscad_version": "-",
                    "material": "-",
                }

            hm = depth.compute_heightmap(raw, contrast=contrast, invert=invert,
                                         blur=blur, edge_crop=edge_crop)
            if hm.size == 0:
                raise ApiError(400, "errors.relief.empty")
            heights = relmod.heights_mm(hm, max_depth, stock_thickness)
            # Row 0 of the map is the far edge of the blank, as in the toolpaths; the origin is that of every run.
            stl = relmod.relief_stl(hm[::-1], width, height, max_depth, stock_thickness,
                                    origin=(ox - blank_w / 2.0, oy - blank_h / 2.0, -stock_thickness))

            finish_dia = float(finish_rec.get("dia") or finish.get("dia"))
            machined = simulate.machined_heights(heights, finish_dia, width, height,
                                                tool_type=finish.get("type", "flat"),
                                                tool_angle=finish.get("angle"))
            if kos:
                # Zones stay uncut: show them as stock top in the preview.
                mh, mw = machined.shape
                gx = ox + width * np.arange(mw) / float(max(mw - 1, 1))
                gy = oy + height * (1.0 - np.arange(mh) / float(max(mh - 1, 1)))
                mask = keepout.blocked(kos, gx[None, :], gy[:, None], finish_dia / 2.0)
                machined = np.where(mask, np.float32(stock_thickness), machined)

            left, share = toolpath.finish_load(heights, width, height, stock_thickness, rough, finish,
                                               ox=ox, oy=oy, keepouts=kos)
            if left > toolpath.MAX_FINISH_LOAD:
                notes.append({"code": "relief.finish_load",
                              "params": {"left": left, "limit": toolpath.MAX_FINISH_LOAD,
                                         "area": share * 100.0, "dia": float(rough["dia"]),
                                         "count": int(math.ceil(left / toolpath.MAX_FINISH_LOAD - 1e-3))}})

            place = {"ox": ox, "oy": oy, "keepouts": kos}
            rough_g = toolpath.generate_rough(heights, width, height, stock_thickness, rough, machine, **place)
            finish_g = toolpath.generate_finish(heights, width, height, stock_thickness, finish, machine,
                                                raster_angle=raster_angle, rough=rough, **place)
            v = validate(rough_g.moves + finish_g.moves, blank_w, blank_h, max_depth, rough)
            v["warnings"] = notes + v["warnings"]
            v["errors"] += keepout.check(rough_g.moves, kos, float(rough.get("dia", 6.35)) / 2.0)
            v["errors"] += keepout.check(finish_g.moves, kos, finish_dia / 2.0)

            rough_g.c("M05")
            rough_g.c("M30")
            finish_g.c("M05")
            finish_g.c("M30")

            def tool_name(rec):
                return rec.get("title") or rec.get("name") or rec.get("id")

            stamp = runmod.free_stamp(os.path.join(out_dir, "relief"))
            title_r = "relief %gx%g depth %g - ROUGH" % (width, height, max_depth)
            title_f = "relief %gx%g depth %g - FINISH" % (width, height, max_depth)
            rough_tool = post_tool(rough_rec, rough)
            finish_tool = post_tool(finish_rec, finish)
            rough_nc = post_render(title_r, rough_tool, ctx_for(stamp), rough_g, lang=self.lang)
            finish_nc = post_render(title_f, finish_tool, ctx_for(stamp), finish_g, lang=self.lang)

            depth_png = _b64(_png((hm // 257).astype("uint8")))
            relief_png = _hillshade_b64(heights)
            # Whole-blank preview: clamp zones outside the relief stay visible,
            # the band marks the strip the larger tool stays out of.
            clearance = max(float(rough.get("dia") or 0.0), finish_dia) / 2.0
            machined_png = _png(relpreview.machined_preview(
                machined, width, height, ox, oy, blank_w, blank_h,
                stock_thickness, kos, clearance=clearance))

            facts = [i18n.t("report.product.blank", self.lang, x=blank_w, y=blank_h, z=stock_thickness,
                            zero=i18n.t("report.product.zero_corner", self.lang)),
                     i18n.t("relief.report.place", self.lang, w=width, h=height, x=ox, y=oy, d=max_depth)]
            if kos:
                facts.append(i18n.t("runs.report.zones", self.lang, n=len(kos)))
            programs = [direct.Program("rough", rough_tool, title_r, rough_g, rough_nc),
                        direct.Program("finish", finish_tool, title_f, finish_g, finish_nc)]
            res = direct.save("relief", out_dir, stamp, _Blank(blank_w, blank_h, stock_thickness), facts, programs, machined_png,
                              machine, v["errors"], v["warnings"], t_start, stl=stl, lang=self.lang)
            answer = self._run_answer("relief", res)

            return self._json(dict(answer, **{
                # ok = the request succeeded; safe/verdict = the program may run on the machine.
                "ok": True,
                "safe": res.ok,
                "depth_png": depth_png,
                "relief_png": relief_png,
                "machined_png": _b64(machined_png),
                "summary": {
                    "width": width,
                    "height": height,
                    "max_depth": max_depth,
                    "stock_thickness": stock_thickness,
                    "blank_width": blank_w,
                    "blank_height": blank_h,
                    "offset_x": ox,
                    "offset_y": oy,
                    "keepouts": len(kos),
                    "rough_tool": tool_name(rough_rec),
                    "finish_tool": tool_name(finish_rec),
                    "finish_dia": round(finish_dia, 2),
                    "raster_angle": raster_angle,
                    "detail_mm": round(finish_dia, 2),
                    "est_time_min": round(sum(p.minutes for p in programs), 1),
                    "rough_rpm": rough_tool["rpm"],
                    "finish_rpm": finish_tool["rpm"],
                    "rough_dial": round(float(rough_tool["dial"]), 1),
                    "finish_dial": round(float(finish_tool["dial"]), 1),
                    "nc_lines": rough_nc.count("\n") + finish_nc.count("\n"),
                    "nc_bytes": len(rough_nc.encode("utf-8")) + len(finish_nc.encode("utf-8")),
                    "stl_bytes": len(stl),
                },
                "errors": v["errors"],
                "warnings": v["warnings"],
                "download": {
                    "stl": answer["run"]["url"] + "model.stl",
                    "rough_nc": answer["files"][0]["url"],
                    "finish_nc": answer["files"][1]["url"],
                },
                "preview": "\n".join(rough_nc.splitlines()[:40]),
            }))

        def _laser(self, method):
            from .laser import plan as laserplan
            from .laser.library import LaserError
            try:
                if method == "GET":
                    return self._json(laserplan.describe(paths.library_dirs(root), self._lib().machine))
                made = laserplan.make(self._body(), root, self._lib(), art_dir, lang=self.lang)
            except LaserError as e:
                raise ApiError(400, e.code, e.params)
            run = self._run_answer("laser", made.run) if made.run else {}
            return self._json(dict(run, **made.answer))

        def _runs(self, rest):
            if not rest:
                out = []
                if os.path.isdir(out_dir):
                    for job in sorted(os.listdir(out_dir)):
                        jd = os.path.join(out_dir, job)
                        job = unicodedata.normalize("NFC", job)
                        if job.startswith(".") or not os.path.isdir(jd) or not PART.match(job):
                            continue
                        for stamp in sorted(os.listdir(jd), reverse=True):
                            meta = os.path.join(jd, stamp, "design.json")
                            if not SAFE.match(stamp) or stamp.endswith(".tmp") or not os.path.isfile(meta):
                                continue
                            try:
                                with open(meta, encoding="utf-8") as f:
                                    m = json.load(f)
                            except (OSError, ValueError):
                                continue
                            url = "/runs/%s/%s/" % (job, stamp)
                            pictures = [fn for fn in ("preview.svg", "preview.png") if os.path.isfile(os.path.join(jd, stamp, fn))]
                            out.append({"job": job, "stamp": stamp, "verdict": m.get("verdict"), "ok": m.get("ok"),
                                        "files": m.get("files", []), "seconds": m.get("seconds"),
                                        "kind": m.get("kind"), "shape": (m.get("design") or {}).get("shape"),
                                        "preset": ((m.get("design") or {}).get("source") or {}).get("preset"),
                                        "url": url, "preview": url + pictures[0] if pictures else None,
                                        "has_stl": os.path.isfile(os.path.join(jd, stamp, "model.stl")),
                                        "has_heightmap": os.path.isfile(os.path.join(jd, stamp, "machined.bin"))})
                out.sort(key=lambda r: r["stamp"], reverse=True)
                return self._json(out)
            if len(rest) == 2:
                meta = os.path.join(out_dir, rest[0], rest[1], "design.json")
                if not os.path.isfile(meta):
                    raise ApiError(404, "errors.http.not_found")
                with open(meta, encoding="utf-8") as f:
                    return self._send(200, "application/json; charset=utf-8", f.read())
            raise ApiError(404, "errors.http.not_found")

        def _runs_delete(self):
            """Удалить выбранные прогоны: out/<job>/<stamp> целиком."""
            b = self._body()
            runs = b.get("runs")
            if not isinstance(runs, list) or not runs:
                raise ApiError(400, "errors.runs.nothing")
            base = os.path.realpath(out_dir)
            deleted, failed = [], []
            for it in runs:
                it = it if isinstance(it, dict) else {}
                job, stamp = str(it.get("job") or ""), str(it.get("stamp") or "")
                if not PART.match(job) or not SAFE.match(stamp) or stamp.endswith(".tmp"):
                    failed.append({"job": job, "stamp": stamp, "reason": "name"})
                    continue
                full = os.path.realpath(os.path.join(base, job, stamp))
                if not full.startswith(base + os.sep) or not os.path.isdir(full):
                    failed.append({"job": job, "stamp": stamp, "reason": "missing"})
                    continue
                try:
                    shutil.rmtree(full)
                except OSError as e:
                    # например, файл держит Dropbox/синхронизация — не врать «удалено»
                    failed.append({"job": job, "stamp": stamp, "reason": str(e)})
                    continue
                deleted.append({"job": job, "stamp": stamp})
                jd = os.path.join(base, job)
                try:
                    if os.path.isdir(jd) and not os.listdir(jd):
                        os.rmdir(jd)
                except OSError:
                    pass
            return self._json({"ok": True, "deleted": deleted, "failed": failed})

        def _run_file(self, parts):
            job, stamp = parts[0], parts[1]
            rel = "/".join(parts[2:])
            if not RUN_FILES.match(rel):
                raise ApiError(404, "errors.http.not_found")
            full = os.path.realpath(os.path.join(out_dir, job, stamp, rel))
            if not full.startswith(os.path.realpath(out_dir) + os.sep) or not os.path.isfile(full):
                raise ApiError(404, "errors.http.not_found")
            ext = os.path.splitext(full)[1].lower()
            with open(full, "rb") as f:
                data = f.read()
            extra = {}
            if ext in (".nc", ".zip"):
                extra["Content-Disposition"] = 'attachment; filename="%s"' % os.path.basename(full)
            self._send(200, FILE_TYPES.get(ext, "application/octet-stream"), data, extra)

        def _preview(self, q):
            from .preview.topview import topview_svg
            from .selection.rules import cam_pockets_for
            shape = q.pop("shape", None)
            preset = q.pop("preset", None) or None
            raw_ko = q.pop("keepouts", None)
            raw_text = q.pop("engrave", None)
            if not shape or not SAFE.match(shape):
                raise ApiError(400, "errors.preview.missing_shape")
            overrides = {k: v for k, v in q.items() if SAFE.match(k)}
            design, res = runmod.build_design(root, shape, preset, overrides, want_stl=False)
            if raw_text:
                try:
                    items = json.loads(raw_text)
                    jobfile._validate_engrave(items)
                except jobfile.JobError as e:
                    raise ApiError(400, e.code, e.params)
                except ValueError:
                    raise ApiError(400, "errors.job.engrave")
                design.engravings = runmod.build_engravings(items, root, lang=self.lang, art_dir=art_dir)
            pockets = [pk for pk, dp in cam_pockets_for(design)]
            keepouts = self._preview_keepouts(raw_ko, design.blank)
            self._send(200, "image/svg+xml", topview_svg(design, pockets, [], lang=self.lang, keepouts=keepouts))

        def _thumb(self, q):
            job, shape, art = q.get("job"), q.get("shape"), q.get("art")
            try:
                if job:
                    svg = thumbs.job(job, self._lib)
                elif shape:
                    svg = thumbs.shape(shape, q.get("preset")) if SAFE.match(shape) else None
                else:
                    svg = thumbs.art(art) if art and jobfile._ART.match(art) else None
            except ThumbError as e:
                raise ApiError(422, "thumb.notBuilt", {"why": e.reason.resolved(self.lang)})
            if svg is None:
                raise ApiError(404, "errors.http.not_found")
            self._send(200, "image/svg+xml", svg)

        def _section(self, q):
            """Разрез по тем же параметрам, что и вид сверху. Линию двигают мышью, поэтому OpenSCAD не опрашивается
            на каждый запрос: опрос версии в несколько раз дольше самого разреза."""
            from .preview.section import section
            from .scad import runner
            shape, preset, raw_y = q.pop("shape", None), q.pop("preset", None) or None, q.pop("section_y", None)
            if not shape or not SAFE.match(shape):
                raise ApiError(400, "errors.preview.missing_shape")
            try:
                y = None if raw_y is None else float(raw_y)
            except ValueError:
                y = math.nan
            if y is not None and not math.isfinite(y):
                raise ApiError(400, "drawing.badY")
            if not openscad:
                openscad.append(runner.OpenScad())
            design, _res = runmod.build_design(root, shape, preset, {k: v for k, v in q.items() if SAFE.match(k)},
                                               openscad[0], want_stl=False)
            return self._json(section(design, y))

        def _preview_keepouts(self, raw, blank):
            """Query keepouts (JSON, machine coords) -> zones in part coords, status unknown (no plan here)."""
            from .selection.rules import _keepout_ring
            if not raw:
                return None
            try:
                items = json.loads(raw)
                out = []
                for i, k in enumerate(items):
                    ring = _keepout_ring(k, blank.size_x / 2.0, blank.size_y / 2.0)
                    if ring:
                        out.append({"id": str(k.get("id") or "zone%d" % (i + 1)), "ring": ring,
                                    "z": float(k.get("z", 0.0)), "status": None})
                return out
            except (ValueError, TypeError, KeyError, AttributeError):
                raise ApiError(400, "errors.preview.bad_keepouts")

    return Handler


def serve(root, port=8000):
    handler = make_handler(root)
    httpd = http.server.HTTPServer(("127.0.0.1", port), handler)
    print("boardcam v%s: http://127.0.0.1:%d/  (Ctrl+C - стоп; корень %s)" % (full_version(), port, root))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
