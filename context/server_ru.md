# Веб-сервер и API (boardcam/server.py)

Однопоточный http.server, слушает 127.0.0.1. Язык запроса: Accept-Language / ?lang=.

Эндпоинты:
- GET /, /ui/<file> — страница и статика
- GET /api/doctor, /api/shapes, /api/library
- POST /api/library/{tools|materials|machine}, DELETE /api/library/<kind>/<id>
- GET/POST/DELETE /api/jobs, /api/jobs/<name>
- POST /api/plan, /api/generate
- POST /api/relief, /api/surface — сохраняются как прогоны `out/relief/<stamp>/`, `out/surface/<stamp>/` (jobs/direct.py); в ответе ссылки на их файлы
- POST /api/sheet/layout, /api/sheet/generate — разные задания на одной заготовке
- GET /api/runs (`kind` = relief | surface у прогона без задания), /api/runs/<job>/<stamp>; GET /runs/<job>/<stamp>/<file>
- GET /api/preview.svg; GET /api/locales, /locales/<lang>.json
- GET /api/sketch/models; POST /api/sketch/process|open; GET /api/shapes/mtime

Пути (boardcam/paths.py): файлы приложения читаются из корня проекта. Прогоны (`out/`), новые и изменённые фигуры
(`shapes/`) и правки библиотеки (`data/`) пишутся в корень данных, `BOARDCAM_DATA_DIR`. Если переменная не задана
(git-копия), корень данных совпадает с корнем проекта. Файл в корне данных важнее поставляемого файла с тем же именем.

Ошибки: ApiError(status, i18n_code, params) → {"error": {"code", "params"}}.
