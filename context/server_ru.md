# Веб-сервер и API (boardcam/server.py)

Однопоточный http.server, слушает 127.0.0.1. Язык запроса: Accept-Language / ?lang=.

Эндпоинты:
- GET /, /ui/<file> — страница и статика
- GET /api/doctor (`restart`: файлы .py изменились после запуска сервера), /api/shapes, /api/library
- POST /api/library/{tools|materials|machine}, DELETE /api/library/<kind>/<id>
- GET/POST/DELETE /api/jobs, /api/jobs/<name>
- POST /api/clamps — состояние каждого прижима задания (selection/clamps.py), без подбора фрез для карманов
- POST /api/plan, /api/generate
- POST /api/relief, /api/surface — сохраняются как прогоны `out/relief/<stamp>/`, `out/surface/<stamp>/` (jobs/direct.py); в ответе ссылки на их файлы
- GET, POST /api/laser — модуль и пределы; программа для лазера, пишется в `out/laser/<stamp>/` (docs/laser_ru.md). Ошибка линтера: `ok` false, ничего не записано
- POST /api/sheet/layout, /api/sheet/generate — разные задания на одной заготовке
- GET /api/runs (`kind` = relief | surface у прогона без задания), /api/runs/<job>/<stamp>; GET /runs/<job>/<stamp>/<file>
- GET /api/thumb.svg?job= | ?shape=&preset= | ?art= — маленькая картинка для списков; 422 `thumb.notBuilt` {why}, если задание не строится
- GET /api/preview.svg; GET /api/section — те же параметры и section_y (preview/section.py); GET /api/locales, /locales/<lang>.json
- GET /api/sketch/models; POST /api/sketch/process|open; GET /api/shapes/mtime
- POST /api/sketch/read {image, model} — размеры и поворот с фото, единственный запрос, который отправляет его наружу
- POST /api/sketch/trace {image, size: [x, y | null], thickness, pocket_depth, rotate, pocket, outer, cropped} — контур и карман в пикселях фото, скруглены как в шаблоне .scad; наружу ничего не уходит. С `save` и `name` форма записывается; без `overwrite` ответ 409 `errors.sketch.exists`

Пути (boardcam/paths.py): файлы приложения читаются из корня проекта. Прогоны (`out/`), новые и изменённые фигуры
(`shapes/`) и правки библиотеки (`data/`) пишутся в корень данных, `BOARDCAM_DATA_DIR`. Если переменная не задана
(git-копия), корень данных совпадает с корнем проекта. Файл в корне данных важнее поставляемого файла с тем же именем.

Миниатюры (boardcam/preview/thumbs.py): SVG 1-2 КБ, не больше 12 КБ, лежат в `out/.cache/thumbs/`, хранятся 300 последних показанных. Ключ — хэш
полей задания, от которых зависит деталь, файла формы и его наборов, рисунков, версии программы и используемого OpenSCAD.
Новое поле, которое меняет деталь, нужно добавить в `Thumbs.design_key`. Рисуется по одной; первый раз это
0,2-0,8 с, следующие ответы около 1 мс.

Ошибки: ApiError(status, i18n_code, params) → {"error": {"code", "params"}}.
