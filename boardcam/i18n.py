# -*- coding: utf-8 -*-
"""Локализация пользовательских сообщений (ru/en, расширяемо).

Единый источник словарей — locales/<lang>.json (для backend и frontend).
Ключи иерархические ("errors.job.bad_name"); параметры — только именованные
({name}); plural — ICU-категории {"one","few","many","other"}.
Fallback: выбранный язык → en → сам ключ (с warning в лог).

babel не обязателен: без него работает встроенный plural-резолвер для en/ru
и простое str-форматирование. С babel — plural/числа/даты по CLDR для любого языка
(требование «новый язык = только файл словаря»).
"""

import json
import logging
import os

log = logging.getLogger("boardcam.i18n")

try:
    from babel import Locale
    from babel.numbers import format_decimal as _babel_decimal
    from babel.dates import format_datetime as _babel_datetime
    HAS_BABEL = True
except Exception:  # noqa: BLE001
    Locale = None
    HAS_BABEL = False

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALES_DIR = os.path.join(_ROOT, "locales")
DEFAULT_LANG = "en"

_cache = {}


def available_languages():
    """[(code, name), ...] — по файлам locales/*.json; имя берём из meta.name."""
    out = []
    if not os.path.isdir(LOCALES_DIR):
        return out
    for fn in sorted(os.listdir(LOCALES_DIR)):
        if fn.endswith(".json"):
            code = fn[:-5]
            meta = load(code).get("meta") or {}
            out.append((code, meta.get("name") or code))
    return out


def load(lang):
    """Возвращает словарь локали {"meta": ..., "strings": {...}} с кэшем."""
    if lang in _cache:
        return _cache[lang]
    data = {}
    path = os.path.join(LOCALES_DIR, lang + ".json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            log.warning("i18n: не удалось прочитать %s: %s", path, exc)
    _cache[lang] = data
    return data


def plural_category(lang, n):
    """ICU-категория числа n для языка lang."""
    if HAS_BABEL:
        try:
            return Locale.parse(lang).plural_form(n)
        except Exception:  # noqa: BLE001
            pass
    base = (lang or "").split("-")[0].split("_")[0]
    if base == "ru":
        n10, n100 = n % 10, n % 100
        if n10 == 1 and n100 != 11:
            return "one"
        if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
            return "few"
        return "many"
    return "one" if n == 1 else "other"


def _resolve(lang, key):
    strings = load(lang).get("strings", {})
    if key in strings:
        return strings[key], lang
    if lang != DEFAULT_LANG:
        en = load(DEFAULT_LANG).get("strings", {})
        if key in en:
            return en[key], DEFAULT_LANG
    return None, None


def _selector(params):
    """Число для выбора plural-категории: count/n или первый числовой параметр."""
    if "count" in params:
        return params["count"]
    if "n" in params:
        return params["n"]
    for v in params.values():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v
    return 0


def _interpolate(template, params):
    if not params:
        return template
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError, TypeError):
        return template


def t(code, /, lang=None, **params):
    """Резолвит ключ. lang=None → DEFAULT_LANG. Числа — через {x:.Nf} в шаблоне."""
    lang = lang or DEFAULT_LANG
    value, actual = _resolve(lang, code)
    if value is None:
        log.warning("i18n: нет перевода для %r (lang=%s)", code, lang)
        return code
    if isinstance(value, dict):
        cat = plural_category(actual or lang, _selector(params))
        value = value.get(cat) or value.get("other") or (next(iter(value.values())) if value else code)
    return _interpolate(value, params)


def format_number(value, lang=None, digits=None):
    """Число по локали (babel); без babel — str/%.Nf."""
    lang = lang or DEFAULT_LANG
    if HAS_BABEL:
        try:
            if digits is None:
                return _babel_decimal(value, locale=lang)
            return _babel_decimal(value, format="#,##0.%s" % ("0" * digits), locale=lang)
        except Exception:  # noqa: BLE001
            pass
    if digits is None:
        return str(value)
    return ("%%.%df" % digits) % value


def format_datetime(value, lang=None, pattern="medium"):
    """Дата/время по локали (babel); без babel — str(value)."""
    lang = lang or DEFAULT_LANG
    if HAS_BABEL:
        try:
            return _babel_datetime(value, locale=lang, format=pattern)
        except Exception:  # noqa: BLE001
            pass
    return str(value)


def resolve_lang(accept_language=None, query=None, env_lang=None):
    """Порядок определения языка: ?lang= → Accept-Language → env LANG → en."""
    if query:
        ql = (query.get("lang") or "").strip()
        if ql:
            return ql.split("-")[0].split("_")[0].lower()
    if accept_language:
        first = accept_language.split(",")[0].split(";")[0].strip()
        if first and first != "*":
            return first.split("-")[0].split("_")[0].lower()
    if env_lang:
        base = env_lang.split(".")[0]
        return base.split("_")[0].split("-")[0].lower()
    return DEFAULT_LANG
