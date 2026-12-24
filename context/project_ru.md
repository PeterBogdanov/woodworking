# boardcam — общие сведения и правила

CAM для ЧПУ по дереву. Станок: Onefinity Elite 2 Woodworker, Redline RTS-2 + HMI-600, фрезер Bauer 23121E-B.
Стек: Python 3 (stdlib + babel), фронтенд ванильный JS (без бандлера), геометрия через OpenSCAD.

## Маршрутизация моделей (AGENT.md)
- DeepSeek flash — код по готовому проекту, черновики доков, однотипные правки. Локальные модели не используются.
- lead — правки примерно до 20 строк, вопросы, тесты с нетривиальной логикой, архитектура, всё, что управляет фрезой.
- Правило: делегировать, только если задание и проверка дешевле самой работы.

## Карта модулей
- boardcam/cam/ — траектории (ops, pocket, gcode, tabs, settings)
- boardcam/design/ — модель изделия (model, from_mesh, io)
- boardcam/geometry/ — полилинии, офсеты, расстояния
- boardcam/jobs/ — задания и прогон (jobfile, run, jobsheet, package)
- boardcam/library/ — загрузка/валидация data (store)
- boardcam/post/ — постпроцессор Redline RTS-2 (redline)
- boardcam/preview/ — топ-вид SVG (topview), разрез изделия (section), миниатюры (thumbs)
- boardcam/scad/ — OpenSCAD (runner, echo, svg, stl)
- boardcam/selection/ — выбор фрез и отказы (rules, messages), состояния прижимов (clamps)
- boardcam/verify/ — проверки (lint, heightmap, analytic, report)
- boardcam/laser/ — диодный лазер: plan, toolpath, program, lint, preview; data/laser.json (docs/laser_ru.md)
- boardcam/server.py — HTTP API; boardcam/i18n.py + locales/ — локализация
- ui/ — фронтенд; scripts/check_i18n.py — проверка локалей

## Команды
- python3 -m boardcam doctor
- python3 -m boardcam build <shape> [--preset NAME] [--set k=v]
- python3 -m boardcam plan jobs/<job>.json
- python3 -m boardcam generate jobs/<job>.json
- python3 scripts/check_i18n.py ; python3 -m pytest tests/
- python3 dispatcher.py "задача" --context <тема>

## Конвенции
- Одна задача — один коммит; коммит-сообщение на английском.
- После правки — тесты; если тестов на это место нет — добавить.
- Пользовательские сообщения — через i18n (ключ + params), не хардкод.
- Язык CLI: LANG=ru_RU.UTF-8 / LANG=en_US.UTF-8.
