# boardcam

CAM для ЧПУ по дереву. Станок Onefinity Elite 2 Woodworker, контроллер Redline RTS-2 + HMI-600, фрезер Bauer 23121E-B (в списке есть и Makita RT0701C). Стек: Python 3 + ванильный JS, геометрия через OpenSCAD.

## Установка релиза

Всё внутри: Python, его библиотеки и OpenSCAD. Пакеты проверены на GitHub, на настоящем компьютере ещё нет.

- Linux x86_64: `curl -fsSL https://github.com/PeterBogdanov/woodworking/releases/latest/download/install.sh | sh`
- Windows 10 / 11: [boardcam-windows-x86_64-setup.exe](https://github.com/PeterBogdanov/woodworking/releases/latest/download/boardcam-windows-x86_64-setup.exe)

Обновление, удаление, где лежат данные и как выпускается релиз: [docs/release_ru.md](docs/release_ru.md).

## Запуск из исходников

```bash
python3 -m boardcam serve
```

Откройте в браузере: http://127.0.0.1:8000

Запуск тестов:

```bash
python3 -m pytest tests/
```

## Photo to Relief

Новый функционал: загрузка фото → 16-битная карта высот (luminance-фолбэк, позже Depth Anything на GPU) → рельеф в мм + STL → черновая/чистовая траектории → G-code в диалекте GRBL (конфигурируемый постпроцессор). Вкладка независима от конвейера sketch→OpenSCAD.

## Задания и опции

- Координаты станка: **X0 Y0 — передний-левый угол заготовки**, **Z0 — верх**; X — вдоль длины, Y — вдоль ширины.
- Скругление верхних кромок: опция `options.roundover` (`off` / `outer` / `pockets` / `holes` / `all`), фреза — `tools.roundover`.
- Зоны запрета под прижимы: `options.keepouts` (машинные координаты, `rect` / `circle` / `polygon`, `z` — высота).
- Надписи и рисунки SVG / DXF V-фрезой: `options.engrave`.
- Один файл со сменой фрез: `options.programs` = `single` (нужен датчик длины).
- Подробно — [docs/jobs_ru.md](docs/jobs_ru.md). Железо в наличии — [docs/workshop_ru.md](docs/workshop_ru.md).

## Первый тестовый рез

Обязательная процедура безопасности:

1. **Воздушный прогон (air cut)** — БЕЗ материала. Проверить движение, пределы X/Y/Z, безопасную высоту и стоп шпинделя.
2. **Дешёвая фанера** — проверить размеры и глубину.
3. **Целевой материал** — только после успешного прохождения шагов 1 и 2.

> ⚠️ Важно: сгенерированный G-code считается **НЕ проверенным на станке**, пока не сделан воздушный прогон.
