# i18n в boardcam (ru/en, расширяемо)

Один источник словарей — `locales/<lang>.json`, используется backend (Python) и frontend (JS).

## Как добавить новое сообщение

1. В коде вместо готовой строки используй ключ:
   - backend: `i18n.t("errors.job.bad_name", lang, name=name)` (или `Message(level, "selection.xxx", params={...})`);
   - frontend: `t("jobs.title")` или атрибут `data-i18n="jobs.title"` в `ui/index.html`.
2. Добавь ключ в **оба** файла `locales/ru.json` и `locales/en.json` (набор ключей обязан совпадать).
3. Параметры — только именованные `{name}`; числа `{value:.1f}`; plural — объект:
   ```json
   "surface.linesResult": {"one": "{lines} строка", "few": "{lines} строки", "many": "{lines} строк"}
   ```
   (в en достаточно `{"one": ..., "other": ...}`).
4. Проверь: `python3 scripts/check_i18n.py`.

## Как добавить новый язык

1. Создай `locales/<code>.json`:
   ```json
   {"meta": {"code": "xx", "name": "Название на самом языке"}, "strings": { ... те же ключи, что в en.json ... }}
   ```
2. Больше ничего не нужно: переключатель строит список языков из файлов `locales/*.json`, имя берёт из `meta.name`.
3. Plural-формы и форматирование чисел/дат берутся из CLDR через `babel` (backend) и `Intl` (frontend) — правила любого языка уже встроены.
4. Проверь: `python3 scripts/check_i18n.py`.

## Порядок определения языка

- UI: выбор пользователя (`localStorage['boardcam.lang.choice']`) -> `en`; язык браузера игнорируется; текущий язык отправляется на сервер в `Accept-Language`.
- Backend для CLI/отчётов/G-code: `--lang` / env `LANG`; для HTTP — `Accept-Language` / `?lang=`.

## Формат API (backend → UI)

- Ошибка: `{"error": {"code": "errors.job.bad_name", "params": {"name": "..."}}}`.
- Сообщение плана: `{"level": "error", "code": "selection.finish_fillet", "params": {...}, "feature": "p1"}`.
- Вердикт прогона — стабильный ключ `"ok"` / `"bad"` (текст — `report.verdict.ok`/`report.verdict.bad`).

## Что НЕ переводить

Логи, коды ошибок/идентификаторы (`PROFILE_NONE`, `FEATURE_EMPTY`, роли фрез), имена API-полей, G-код, пользовательские данные, LLM-промпты и ответы.
