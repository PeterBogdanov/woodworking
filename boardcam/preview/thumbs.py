# -*- coding: utf-8 -*-
"""Thumbnails for lists: the part of a job, a shape, an engraving drawing. A few KB of SVG each.

The page shows them through <img>, where its styles do not reach. So a thumbnail has no background, text or axes,
and its tones are readable on a dark and on a light panel.
"""

import collections
import hashlib
import json
import math
import os
import threading

from .. import full_version, paths
from ..design import artwork
from ..design.model import Message
from ..geometry.polyline import bbox, circle_points, simplify_ring
from ..jobs import jobfile
from ..jobs import run as runmod
from ..scad import runner

SIZE = 1000                   # longer side of the picture in its own units; coordinates are integers
LINE = 14                     # about one pixel in a box of 64
PART, POCKET, DARK = "#9a7354", "#5f422d", "#33221a"
DETAIL = (500, 250, 120, 60)  # contours keep details down to 1/500 of the size, fewer while the text is over MAX_BYTES
MAX_BYTES = 12 * 1024
KEEP = 300                    # pictures on disk; the ones not shown for the longest time go first
KEEP_FAILED = 100


class ThumbError(ValueError):
    """There is nothing to draw; reason is a design.model.Message."""

    def __init__(self, reason):
        super().__init__(reason.text)
        self.reason = reason


# ----------------------------------------------------------------- drawing ---

def _svg(box, layers):
    """box - (x0, y0, x1, y1) in mm; layers - [(rings in mm, attributes)], drawn with the even-odd rule."""
    x0, y0, x1, y1 = box
    side = max(x1 - x0, y1 - y0)
    k = SIZE / side

    def ring_path(ring, tol):
        rx0, ry0, rx1, ry1 = bbox(ring)
        if max(rx1 - rx0, ry1 - ry0) < 2 * tol:
            return ""
        pts = [(round((x - x0) * k), round((y1 - y) * k)) for x, y in simplify_ring(ring, tol, merge_eps=tol / 2)]
        steps = ["%d %d" % (b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]) if a != b]
        return "M%d %dl%sz" % (pts[0] + (" ".join(steps),)) if len(steps) > 1 else ""

    head = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="%d %d %d %d" fill-rule="evenodd" stroke-linejoin="round">' % (
        -LINE, -LINE, math.ceil((x1 - x0) * k) + 2 * LINE, math.ceil((y1 - y0) * k) + 2 * LINE)
    for detail in DETAIL:
        out = [head]
        for rings, attrs in layers:
            d = "".join(ring_path(r, side / detail) for r in rings)
            if d:
                out.append('<path d="%s" %s/>' % (d, attrs(k) if callable(attrs) else attrs))
        text = "".join(out) + "</svg>"
        if len(text) <= MAX_BYTES:
            break
    return text


def design_svg(design):
    """Top view of the part: outline, holes, pockets, grooves, engravings."""
    box = design.outline.bbox()
    sag = max(box[2] - box[0], box[3] - box[1]) / DETAIL[0]

    def circle(hole):
        return circle_points(hole.center, hole.dia / 2.0, sag)
    line = 'stroke="%s" stroke-width="%d"' % (DARK, LINE)
    layers = [([design.outline.ring(sag)] + [circle(h) for h in design.holes if h.through], 'fill="%s" %s' % (PART, line))]
    layers += [([circle(h)], 'fill="%s"' % POCKET) for h in design.holes if not h.through]
    layers += [([ring for r in p.regions for ring in r.rings()], 'fill="%s"' % POCKET) for p in design.pockets]
    for g in design.grooves:
        r = g.tool_corner_r
        half = math.sqrt(r * r - (r - g.depth) ** 2) if 0 < g.depth < r else r
        layers.append(([g.centerline(sag)], lambda k, w=2 * half:
                       'fill="none" stroke="%s" stroke-width="%d"' % (POCKET, max(LINE, round(w * k)))))
    layers += [([ring for r in e.regions for ring in r.rings()], 'fill="%s"' % DARK) for e in design.engravings]
    return _svg(box, layers)


def artwork_svg(geom, name):
    """An engraving drawing, from its parsed contours: nothing of the file itself gets into the picture."""
    regions = artwork.place(geom, 100.0)
    rings = [ring for r in regions for ring in r.rings()]
    if not rings:
        raise artwork.ArtworkError("errors.art.empty", {"name": name})
    boxes = [bbox(r) for r in rings]
    box = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
    return _svg(box, [(rings, 'fill="%s"' % PART)])


# ------------------------------------------------------------------- cache ---

def _file(path):
    """Content of a file as a part of the key; None - there is no such file."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _reason(e):
    if getattr(e, "code", None):
        return Message("error", e.code, params=getattr(e, "params", None) or {})
    lines = str(e).strip().splitlines()
    return Message("error", "error", text=lines[-1][:300] if lines else type(e).__name__)


class Thumbs(object):
    """Draws thumbnails one at a time and keeps them in <out>/.cache/thumbs/<key>.svg.

    The key covers everything the picture depends on, so an outdated picture is never found: the fields of the job
    that shape the part, the contents of its files, the program version and the OpenSCAD in use.
    Failures are remembered in memory only.
    """

    def __init__(self, root, jobs, art_dir):
        self.root, self.jobs, self.art_dir = root, jobs, art_dir
        self.dir = os.path.join(paths.out_dir(root), ".cache", "thumbs")
        self.version = full_version()
        self.failed = collections.OrderedDict()
        self.lock = threading.Lock()
        self._scad = (None, None)

    def job(self, name, library):
        """Top view of a saved job; None - there is no such job. library() - the tool library, for jobs made from a mesh."""
        path = self.jobs.find(name)
        if path is None:
            return None
        try:
            job = jobfile.load_job(path)
            lib = library() if job["mesh"] else None
        except (OSError, ValueError) as e:
            raise ThumbError(_reason(e))
        return self._design(job, lib)

    def shape(self, name, preset=None):
        """Top view of a shape with a preset or with its own defaults; None - there is no such shape."""
        if not os.path.isfile(paths.shape_file(self.root, name)):
            return None
        return self._design({"shape": name, "preset": preset}, None)

    def art(self, name):
        """An uploaded drawing; None - there is no such file."""
        path = os.path.join(self.art_dir, name)
        content = _file(path)
        if content is None:
            return None
        return self._get(["art", os.path.splitext(name)[1], content], lambda: artwork_svg(artwork.load(path)[0], name))

    def _design(self, job, lib):
        return self._get(self.design_key(job, lib), lambda: self._draw(job, lib))

    def design_key(self, job, lib):
        options = job.get("options") or {}
        engrave = options.get("engrave") or []
        key = [job.get("shape"), job.get("preset") or None, job.get("overrides") or {}, engrave,
               [_file(os.path.join(self.art_dir, e["file"])) for e in engrave if e.get("file")], self._openscad_id()]
        if job.get("mesh"):
            return key + [job["mesh"], _file(os.path.join(self.root, job["mesh"])), options.get("blank"),
                          options.get("mesh_pitch"), lib.tools if lib else None]
        scad = paths.shape_file(self.root, job["shape"])
        return key + [_file(scad), _file(scad[:-5] + ".json")]

    def _draw(self, job, lib):
        design, _ = runmod.design_for_job(job, self.root, lib, self._openscad(), want_stl=False, art_dir=self.art_dir)
        errors = design.errors()
        if errors:
            raise ThumbError(errors[0])
        return design_svg(design)

    @staticmethod
    def _openscad_id():
        path = runner.find_openscad()
        return [path, os.path.getmtime(path)] if path else None

    def _openscad(self):
        """Asking OpenSCAD for its version takes longer than drawing a small part, so it is asked once."""
        now = self._openscad_id()
        if self._scad[0] != now or not now:
            self._scad = (now, runner.OpenScad())
        return self._scad[1]

    def _get(self, key, draw):
        text = json.dumps([self.version, key], sort_keys=True, ensure_ascii=False)
        key = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
        path = os.path.join(self.dir, key + ".svg")
        with self.lock:                     # one drawing at a time, whatever server asks for them
            if key in self.failed:
                raise ThumbError(self.failed[key])
            try:
                with open(path, encoding="utf-8") as f:
                    svg = f.read()
                os.utime(path)
                return svg
            except OSError:
                pass
            try:
                svg = draw()
            except OSError as e:            # the disk, not the job: may work next time
                raise ThumbError(_reason(e))
            except (RuntimeError, ValueError) as e:
                reason = e.reason if isinstance(e, ThumbError) else _reason(e)
                self.failed[key] = reason
                while len(self.failed) > KEEP_FAILED:
                    self.failed.popitem(last=False)
                raise ThumbError(reason)
            self._save(path, svg)
            return svg

    def _save(self, path, svg):
        try:
            os.makedirs(self.dir, exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(svg)
            os.replace(path + ".tmp", path)
            files = [e for e in os.scandir(self.dir) if e.is_file()]
            for e in sorted(files, key=lambda e: e.stat().st_mtime)[:-KEEP]:
                os.remove(e.path)
        except OSError:
            pass                            # shown now, drawn again next time
