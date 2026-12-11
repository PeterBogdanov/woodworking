# Task Allocation Rules Between Models

This file lives in the project root.
lead reads it before every task, decides who gets it, and controls the result.

---

## Executors

| Роль | Модель | Где | Стоимость |
|------|--------|-----|-----------|
| **Local** | `qwen3-coder:30b` | `http://dst-1600g-dst01.tail8aa093.ts.net:11434` | Бесплатно |
| **DeepSeek cheap** | `deepseek-flash` | `https://api.deepseek.com` | Дёшево — для проверки |
| **DeepSeek strong (local)** | `DeepSeek-V4-Pro 9B GGUF` | Ollama `--strong` | Бесплатно — для сложного |
| **DeepSeek strong (API)** | `deepseek-v4-pro` | `https://api.deepseek.com` | Дороже — резерв |
| **Оркестратор** | lead | — | Контроль и архитектура |

**Ключи** хранятся в `~/.zshrc` (не в коде):
```
DEEPSEEK_API_KEY=sk-...  # DeepSeek API
OLLAMA_HOST=http://dst-1600g-dst01.tail8aa093.ts.net:11434
```

**Диспетчер:** `python3 dispatcher.py` — см. ниже.

---

## Маршрутизация задач

> **Главное правило: локальная Ollama — ПО МАКСИМУМУ.** DeepSeek/диспетчер — только контроль:
> ревью и применение результата Ollama, прогон тестов, архитектурные решения и ломающие изменения.
> Сначала всегда пробуем локальную модель, к DeepSeek идём только после неудачи или на контроль.

### → Local (Ollama, бесплатно) — по умолчанию (ПО МАКСИМУМУ)
- Рутинные правки по готовому примеру
- Добавление тестов к существующим функциям
- Документация, комментарии, переименование
- Небольшие скрипты и утилиты
- Любая задача без признаков сложности

### → DeepSeek flash (проверка, дёшево)
- Верификация результата Ollama (`--verify`)
- Задача, с которой Ollama не справилась с первой попытки

### → DeepSeek strong (локальная Ollama DeepSeek-V4-Pro 9B GGUF)
- Новые модули со сложной логикой
- Задачи, затрагивающие несколько файлов сразу
- Вторая неудачная попытка Ollama
- Ключевые слова: `архитектур`, `рефактор`, `новый модуль`, `совместимост`, `интерфейс`, `не работает`, `ошибка непонятна`

### → lead (оркестратор, только он)
- Архитектурные решения: структура модулей, интерфейсы, форматы данных
- Любое изменение, ломающее совместимость
- Расследование неясных ошибок
- Если DeepSeek тоже не справился

---

## Использование dispatcher.py

```bash
# Авто-маршрут (рутина → Ollama, сложное → DeepSeek)
python3 dispatcher.py "задача"

# Ollama делает, DeepSeek проверяет
python3 dispatcher.py "задача" --verify

# Принудительно в Ollama
python3 dispatcher.py "задача" --ollama

# Принудительно в DeepSeek
python3 dispatcher.py "задача" --deepseek

# Локальная Ollama DeepSeek-V4-Pro 9B GGUF (максимум, бесплатно)
python3 dispatcher.py "задача" --strong
```

---

## Правила для всех

1. Перед задачей прочитать этот файл и карту модулей проекта.
2. Не менять архитектуру и публичные интерфейсы без явной команды.
3. Одна задача — один коммит. Всегда коммитить перед серьёзной правкой агента, чтобы можно было откатиться.
4. После правки запустить тесты. Если тестов на это место нет — сначала добавить.
5. В коммит-сообщении или в шапке файла указывать, какая модель что делала.
6. Никогда не включать секреты и ключи в код или в запросы.
7. All commits are in english lang only

---

## Эскалация

- Ollama не справилась дважды → передать в DeepSeek flash
- DeepSeek flash не справился → передать в DeepSeek strong (локальная GGUF)
- DeepSeek strong не справился или задача архитектурная → возврат к lead
- Не знаешь кому → вверх, не вниз

---

## Карта модулей проекта

> Заполнить: короткое описание каждого модуля.

- `boardcam/` — основная библиотека CAM
  - `cam/` — генерация G-кода (карманы, профиль, вкладки)
  - `design/` — модель изделия, загрузка из mesh
  - `geometry/` — полилинии, офсеты, расстояния
  - `jobs/` — job-файлы, листы, пакеты
  - `scad/` — работа с OpenSCAD (echo, runner, svg, stl)
  - `selection/` — правила выбора заготовок
  - `verify/` — аналитика, heightmap, lint, отчёты
  - `post/` — постпроцессор (Masso)
  - `preview/` — топ-вид
- `dispatcher.py` — маршрутизатор задач между моделями
- `tune_pipeline.py` — тюнинг pipeline
- `tests/` — тесты
- `data/` — machine.json, materials.json, tools.json
- `out/` — результаты работы (NC, SVG, отчёты, кэш)
- `shapes/` — SCAD-формы (leaf, pinwheel, tray)
- `cam_studio/` — отдельный прототип CamStudio (свой `server.py`, `cam/`, WebGL UI). С `boardcam` не связан и **`data/tools.json` не читает**: режимы зашиты в `cam/generator.py`. Запуск: `python3 cam_studio/run.py 8090`
- `tests/fixtures/` — картинки для тестов (перенесены из снесённого `board_v3/samples/`)

## Запрет на изменение без явной команды

> Заполнить: что нельзя трогать.

## Команда запуска тестов

```bash
python3 -m pytest tests/
```
