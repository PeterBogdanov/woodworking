# boardcam — общие сведения

CAM для ЧПУ по дереву. Станок: Onefinity Elite 2 Woodworker, контроллер MASSO G3 Touch,
фрезер Makita RT0701C.

Структура:
- boardcam/ — библиотека (cam/design/geometry/jobs/library/post/verify/scad/selection/preview)
- data/machine.json, data/tools.json, data/materials.json — станок/фрезы/материалы
- shapes/*.scad + shapes/*.json — фигуры и наборы параметров
- jobs/*.json — задания; ui/ — веб-интерфейс; out/ — результаты
- boardcam/i18n.py + locales/{en,ru}.json — локализация

Конвейер: фигура OpenSCAD (echo-контракт) → design → план (выбор фрез, отказы/причины) →
траектории (rough/finish/profile/groove/surface) → постпроцессор MASSO → .nc → отчёт + карта работы.

Команды:
- python3 -m boardcam doctor
- python3 -m boardcam build <shape> [--preset NAME] [--set k=v]
- python3 -m boardcam plan jobs/<job>.json
- python3 -m boardcam generate jobs/<job>.json
- python3 scripts/check_i18n.py
- python3 -m pytest tests/

Язык CLI: LANG=ru_RU.UTF-8 / LANG=en_US.UTF-8.
