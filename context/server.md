# Web server and API (boardcam/server.py)

Single-threaded http.server, listens on 127.0.0.1. Request language: Accept-Language / ?lang=.

Endpoints:
- GET /, /ui/<file> — page and static files
- GET /api/doctor (`restart`: the .py files changed after the server started), /api/shapes, /api/library
- POST /api/library/{tools|materials|machine}, DELETE /api/library/<kind>/<id>
- GET/POST/DELETE /api/jobs, /api/jobs/<name>
- POST /api/clamps — state of every clamp of the job (selection/clamps.py), without choosing bits for pockets
- POST /api/plan, /api/generate
- POST /api/relief, /api/surface — saved as runs `out/relief/<stamp>/`, `out/surface/<stamp>/` (jobs/direct.py); the answer has the links to their files
- GET, POST /api/laser — module and limits; a laser program, saved as `out/laser/<stamp>/` (docs/laser.md). An error of the linter: `ok` false, nothing saved
- POST /api/sheet/layout, /api/sheet/generate — different jobs on one blank
- GET /api/runs (`kind` = relief | surface for a run without a job), /api/runs/<job>/<stamp>; GET /runs/<job>/<stamp>/<file>
- GET /api/thumb.svg?job= | ?shape=&preset= | ?art= — a small picture for lists; 422 `thumb.notBuilt` {why} if the job does not build
- GET /api/preview.svg; GET /api/section — same parameters plus section_y (preview/section.py); GET /api/locales, /locales/<lang>.json
- GET /api/sketch/models; POST /api/sketch/process|open; GET /api/shapes/mtime
- POST /api/sketch/read {image, model} — sizes and rotation from the photo, the only request that sends it out
- POST /api/sketch/trace {image, size: [x, y | null], thickness, pocket_depth, rotate, pocket, outer, cropped} — outline and pocket in photo pixels, rounded like the .scad template; nothing is sent out. With `save` and `name` the shape is written; 409 `errors.sketch.exists` without `overwrite`

Paths (boardcam/paths.py): application files are read from the project root. Runs (`out/`), new and edited shapes
(`shapes/`) and library edits (`data/`) are written to the data root, `BOARDCAM_DATA_DIR`. Not set (a git checkout):
the data root is the project root. A file in the data root takes precedence over the shipped one of the same name.

Thumbnails (boardcam/preview/thumbs.py): SVG of 1-2 KB, at most 12 KB, kept in `out/.cache/thumbs/`, the 300 last shown. The key is a hash of
the job fields that shape the part, the shape file and its presets, the drawings, the program version and the OpenSCAD in use.
A new field that changes the part must be added to `Thumbs.design_key`. One is drawn at a time; the first drawing takes
0.2-0.8 s, the next answers about 1 ms.

Errors: ApiError(status, i18n_code, params) -> {"error": {"code", "params"}}.
