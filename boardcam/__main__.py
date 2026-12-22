# -*- coding: utf-8 -*-
"""Командная строка boardcam.

  python3 -m boardcam doctor
  python3 -m boardcam build <shape> [--preset NAME] [--set k=v ...]
  python3 -m boardcam plan jobs/<job>.json
  python3 -m boardcam generate jobs/<job>.json [--out DIR] [--no-heightmap]
  python3 -m boardcam library list [tools|materials|machine]
  python3 -m boardcam library add tools '<json>'   |  remove tools <id>
  python3 -m boardcam sweep <shape> [--samples N]
  python3 -m boardcam serve [port]
"""

import argparse
import json
import os
import sys
import time

from . import VERSION, full_version
from . import i18n
from .jobs import run as runmod


def _root(args):
    return os.path.abspath(args.root) if args.root else runmod.project_root()


def _lib(root):
    from .library import store
    return store.load(os.path.join(root, "data"))


def cmd_doctor(args, lang=None):
    from .scad import runner
    root = _root(args)
    print(i18n.t("cli.banner", lang, version=full_version(), python=sys.version.split()[0]))
    print(i18n.t("cli.project_root", lang, root=root))
    p = runner.find_openscad()
    if not p:
        print(i18n.t("cli.openscad_missing", lang, hint=runner.MISSING_TEXT))
        rc = 1
    else:
        osc = runner.OpenScad(p)
        manifold = i18n.t("cli.manifold_yes", lang) if osc.manifold else i18n.t("cli.manifold_no", lang)
        print(i18n.t("cli.openscad_found", lang, path=p, version=osc.version, manifold=manifold))
        rc = 0
    try:
        lib = _lib(root)
        print(i18n.t("cli.library_summary", lang,
                     tools=len(lib.tools), materials=len(lib.materials), machine=lib.machine.get("name")))
    except Exception as e:
        print(i18n.t("cli.library_error", lang, error=e))
        rc = 1
    shapes = [f[:-5] for f in sorted(os.listdir(os.path.join(root, "shapes"))) if f.endswith(".scad")]
    print(i18n.t("cli.shapes", lang, shapes=", ".join(shapes) or i18n.t("common.none", lang)))
    for s in shapes:
        sets = runner.read_presets(os.path.join(root, "shapes", s + ".json"))
        print(i18n.t("cli.presets", lang, shape=s,
                     sets=", ".join(sorted(sets)) or i18n.t("common.none", lang)))
    return rc


def _overrides(pairs, lang=None):
    out = {}
    for kv in pairs or []:
        if "=" not in kv:
            raise SystemExit(i18n.t("cli.set_expects", lang, kv=kv))
        k, v = kv.split("=", 1)
        try:
            v = json.loads(v)
        except ValueError:
            pass
        out[k] = v
    return out


def cmd_build(args, lang=None):
    root = _root(args)
    t0 = time.time()
    if args.stl:
        from .design.from_mesh import from_mesh
        design = from_mesh(args.stl, pitch=args.pitch, library=_lib(root))
        res = None
        print(i18n.t("cli.build_stl", lang, stl=args.stl, seconds=time.time() - t0))
    else:
        design, res = runmod.build_design(root, args.shape, args.preset, _overrides(args.set, lang),
                                          want_stl=not args.no_stl)
        suffix = i18n.t("cli.cache_suffix", lang) if res.cached else ""
        print(i18n.t("cli.build_shape", lang, shape=design.shape, preset=args.preset or "-",
                     seconds=time.time() - t0, suffix=suffix))
    outline = (i18n.t("cli.outline_circle", lang, dia=design.outline.dia)
               if design.outline.kind == "circle" else i18n.t("cli.outline_polygon", lang))
    print(i18n.t("cli.blank_row", lang, size_x=design.blank.size_x, size_y=design.blank.size_y,
                 blank_thick=design.blank.thick, thick=design.thick, outline=outline))
    for p in design.pockets:
        print(i18n.t("cli.pocket_row", lang, count=len(p.regions), id=p.id, regions=len(p.regions),
                     area=p.area / 100.0, depth=p.depth, r=p.floor_fillet_r))
    for g in design.grooves:
        print(i18n.t("cli.groove_row", lang, id=g.id, depth=g.depth, r=g.tool_corner_r))
    for k, v in design.derived.items():
        print("  %s = %s" % (k, v))
    for m in design.messages:
        print("  [%s] %s: %s" % (m.level, m.code, m.resolved(lang)))
    if res is not None and res.stl_path:
        size = os.path.getsize(res.stl_path)
        print(i18n.t("cli.stl_row", lang, count=size, path=res.stl_path, bytes=size))
    if args.json:
        from .design import io
        io.dump(design, args.json)
        print("  design.json -> %s" % args.json)
    return 1 if design.errors() else 0


def _print_plan(plan, lang=None):
    if plan.ok:
        print(i18n.t("cli.plan_ok", lang))
        for role, t in plan.tools.items():
            print("  %-8s %s  - %s" % (role, t["id"], plan.reasons.get(role, "")))
        for op in plan.ops:
            print(i18n.t("cli.plan_file", lang, filename=op.filename))
    else:
        print(i18n.t("cli.plan_refused", lang))
        for m in plan.refusals:
            print("  - [%s] %s" % (m.code, m.resolved(lang)))
    for m in plan.notes:
        print("  * %s" % m.resolved(lang))


def cmd_plan(args, lang=None):
    from .jobs.jobfile import load_job
    from .selection import rules
    root = _root(args)
    lib = _lib(root)
    job = load_job(args.job)
    design, _stl = runmod.design_for_job(job, root, lib, want_stl=False)
    plan = rules.plan(design, lib, job.get("material"), job.get("tools"), job.get("options"), lang=lang)
    _print_plan(plan, lang)
    return 0 if plan.ok else 2


def cmd_generate(args, lang=None):
    from .jobs.jobfile import load_job
    root = _root(args)
    lib = _lib(root)
    job = load_job(args.job)
    t0 = time.time()
    design, plan, res = runmod.run_job(job, root, lib, out_root=args.out, heightmap=not args.no_heightmap,
                                       lang=lang)
    if res is None:
        _print_plan(plan, lang)
        return 2
    print(res.report)
    print(i18n.t("cli.run_dir", lang, dir=res.dir, seconds=time.time() - t0))
    return 0 if res.ok else 1


def cmd_library(args, lang=None):
    from .library import store
    root = _root(args)
    lib = _lib(root)
    if args.action == "list":
        what = args.what or "all"
        if what in ("tools", "all"):
            for t in lib.tools:
                print(i18n.t("cli.tool_row", lang, id=t["id"], type=t["type"], dia=t["dia"],
                             corner_r=t.get("corner_r", 0), loc=t["loc"], roles=",".join(t["roles"])))
        if what in ("materials", "all"):
            for m in lib.materials:
                print(i18n.t("cli.material_row", lang, id=m["id"], title=store.localized(m, "title", lang),
                             feed_scale=m["feed_scale"], rpm=m["rpm"], dial=round(lib.dial_for(m["rpm"]), 1),
                             reference=i18n.t("cli.material_reference", lang) if m.get("reference") else ""))
        if what in ("machine", "all"):
            print(json.dumps(lib.machine, ensure_ascii=False, indent=1))
        return 0
    if args.action == "add":
        rec = json.loads(args.what)
        errors = store.upsert(lib, args.kind, rec)
    elif args.action == "remove":
        from .jobs.dirs import user_jobs_dir
        errors = store.remove(lib, args.kind, args.what, [user_jobs_dir(), os.path.join(root, "jobs")])
    else:
        raise SystemExit("library: list | add <kind> <json> | remove <kind> <id>")
    if errors:
        for e in errors:
            print(i18n.t(e["code"], lang, **e.get("params", {})))
        return 1
    store.save(lib)
    print(i18n.t("cli.library_saved", lang))
    return 0


def cmd_sweep(args, lang=None):
    from .sweep import sweep
    root = _root(args)
    return sweep(root, args.shape, _lib(root), samples=args.samples, material=args.material,
                 budget=args.budget, lang=lang)


def cmd_serve(args, lang=None):
    from .server import serve
    port = getattr(args, "opt_port", None) or getattr(args, "port", None) or 8000
    return serve(_root(args), port)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="boardcam", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="корень проекта (где shapes/, data/, jobs/, out/)")
    ap.add_argument("--port", dest="opt_port", type=int, help="порт сервера (по умолчанию 8000)")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("doctor")
    b = sub.add_parser("build")
    b.add_argument("shape", nargs="?")
    b.add_argument("--stl", help="восстановить дизайн из STL вместо фигуры OpenSCAD")
    b.add_argument("--pitch", type=float, default=0.5, help="шаг карты высот для --stl, мм")
    b.add_argument("--preset")
    b.add_argument("--set", action="append", metavar="k=v")
    b.add_argument("--json")
    b.add_argument("--no-stl", action="store_true")
    p = sub.add_parser("plan")
    p.add_argument("job")
    g = sub.add_parser("generate")
    g.add_argument("job")
    g.add_argument("--out")
    g.add_argument("--no-heightmap", action="store_true")
    l = sub.add_parser("library")
    l.add_argument("action", choices=["list", "add", "remove"])
    l.add_argument("kind", nargs="?")
    l.add_argument("what", nargs="?")
    s = sub.add_parser("sweep")
    s.add_argument("shape")
    s.add_argument("--samples", type=int, default=40)
    s.add_argument("--material")
    s.add_argument("--budget", type=float, default=2.0, help="секунд на построение одного варианта")
    v = sub.add_parser("serve")
    v.add_argument("port", nargs="?", type=int, default=8000)
    v.add_argument("--port", dest="opt_port", type=int, help="порт сервера (по умолчанию 8000)")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0
    if args.cmd == "library" and args.action == "list":
        args.what = args.kind
    lang = i18n.resolve_lang(env_lang=os.environ.get("LANG"))
    return {"doctor": cmd_doctor, "build": cmd_build, "plan": cmd_plan, "generate": cmd_generate,
            "library": cmd_library, "sweep": cmd_sweep, "serve": cmd_serve}[args.cmd](args, lang)


if __name__ == "__main__":
    sys.exit(main())
