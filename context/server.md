# Web server and API (boardcam/server.py)

Single-threaded http.server, listens on 127.0.0.1. Request language: Accept-Language / ?lang=.

Endpoints:
- GET /, /ui/<file> — page and static files
- GET /api/doctor, /api/shapes, /api/library
- POST /api/library/{tools|materials|machine}, DELETE /api/library/<kind>/<id>
- GET/POST/DELETE /api/jobs, /api/jobs/<name>
- POST /api/plan, /api/generate, /api/surface; GET /api/surface/download
- GET /api/runs, /api/runs/<job>/<stamp>; GET /runs/<job>/<stamp>/<file>
- GET /api/preview.svg; GET /api/locales, /locales/<lang>.json
- GET /api/sketch/models; POST /api/sketch/process|open; GET /api/shapes/mtime

Errors: ApiError(status, i18n_code, params) -> {"error": {"code", "params"}}.
