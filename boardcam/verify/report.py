# -*- coding: utf-8 -*-
"""Текстовый отчёт прогона. Вердикты — стабильные машинные ключи ("ok"/"bad");
локализованный текст берётся из locales/<lang>.json по языку."""

from .. import i18n

VERDICT_OK = "ok"     # стабильный ключ (API, design.json, прогоны)
VERDICT_BAD = "bad"


class Report(object):
    def __init__(self, lang=None):
        self.lines = []
        self.ok = True
        self.lang = lang or i18n.DEFAULT_LANG

    def section(self, title):
        if self.lines:
            self.lines.append("")
        self.lines.append(title)

    def line(self, text=""):
        self.lines.append(text)

    def fail(self, text):
        """Строка '!!' - ошибка, роняет вердикт."""
        self.lines.append("  !! " + text)
        self.ok = False

    def warn(self, text):
        self.lines.append("  ** " + text)

    def finish(self):
        self.lines.append("")
        self.lines.append(i18n.t("report.verdict.line", self.lang, verdict=self.verdict_text))
        return "\n".join(self.lines) + "\n"

    @property
    def verdict(self):
        """Стабильный машинный ключ вердикта ("ok"/"bad")."""
        return VERDICT_OK if self.ok else VERDICT_BAD

    @property
    def verdict_text(self):
        """Локализованный текст вердикта."""
        return i18n.t("report.verdict.ok" if self.ok else "report.verdict.bad", self.lang)
