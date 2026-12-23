# -*- coding: utf-8 -*-
# Тесты i18n.
# Черновик: qwen3-coder:30b (Ollama, локально). Ревью и применение: DeepSeek (контроль) —
# заменён несуществующий set_language() на реальный API t(code, lang, **params).
import pytest

from boardcam import i18n


def test_t_ru_en():
    assert i18n.t("common.save", "ru") == "Сохранить"
    assert i18n.t("common.save", "en") == "Save"


def test_plural_ru():
    assert i18n.t("surface.linesResult", "ru", lines=1) == "1 строка"
    assert i18n.t("surface.linesResult", "ru", lines=2) == "2 строки"
    assert i18n.t("surface.linesResult", "ru", lines=5) == "5 строк"


def test_plural_en():
    assert i18n.t("surface.linesResult", "en", lines=2) == "2 lines"


def test_fallback_to_en():
    # ключ есть в en, в "xx" локали нет -> берём en
    assert i18n.t("common.save", "xx") == "Save"


def test_missing_returns_key():
    assert i18n.t("does.not.exist", "ru") == "does.not.exist"


def test_available_languages():
    codes = {c for c, _ in i18n.available_languages()}
    assert {"ru", "en"} <= codes


def test_parameter_named_code_does_not_break_a_message():
    assert "TOO_DEEP" in i18n.t("selection.shape_error", lang="en", code="TOO_DEEP", text="x")
