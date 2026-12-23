# Web server and API (boardcam/server.py)

Single-threaded http.server, listens on 127.0.0.1. Request language: Accept-Language / ?lang=.

Endpoints:
- GET /, /ui/<file> — page and static files
- GET /api/doctor, /api/shapes, /api/library
- POST /api/library/{tools|materials|machine}, DELETE /api/library/<kind>/<id>
- GET/POST/DELETE /api/jobs, /api/jobs/<name>
- POST /api/plan, /api/generate
- POST /api/relief, /api/surface — saved as runs `out/relief/<stamp>/`, `out/surface/<stamp>/` (jobs/direct.py); the answer has the links to their files
- POST /api/sheet/layout, /api/sheet/generate — different jobs on one blank
- GET /api/runs (`kind` = relief | surface for a run without a job), /api/runs/<job>/<stamp>; GET /runs/<job>/<stamp>/<file>
- GET /api/preview.svg; GET /api/locales, /locales/<lang>.json
- GET /api/sketch/models; POST /api/sketch/process|open; GET /api/shapes/mtime

Paths (boardcam/paths.py): application files are read from the project root. Runs (`out/`), new and edited shapes
(`shapes/`) and library edits (`data/`) are written to the data root, `BOARDCAM_DATA_DIR`. Not set (a git checkout):
the data root is the project root. A file in the data root takes precedence over the shipped one of the same name.

Errors: ApiError(status, i18n_code, params) -> {"error": {"code", "params"}}.
