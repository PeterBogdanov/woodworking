# -*- coding: utf-8 -*-
"""UI i18n: t(code, params) и t(code, lang, params) — оба вызова дают подставленные параметры.

Регрессия: на вкладке «Рельеф из фото» списки фрез показывали сырой шаблон
«{title} — Ø {dia:.1f} мм» вместо названия фрезы, потому что ui/app.js зовёт
t(key, params), а t() принимала вторым аргументом только язык.

Тест гоняет ui/i18n.js в node с минимальными заглушками DOM/fetch.
"""

import json
import os
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")

HARNESS = r"""
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const root = process.argv[2];
const locales = path.join(root, 'locales');

const sandbox = {
  console: console,
  navigator: { languages: ['ru'], language: 'ru' },
  localStorage: { getItem: () => 'ru', setItem: () => {} },
  document: { addEventListener: () => {}, dispatchEvent: () => {}, documentElement: {} },
  CustomEvent: function (type) { this.type = type; },
};
sandbox.window = sandbox;
sandbox.fetch = function (url) {
  const m = /^\/locales\/([a-z]+)\.json$/.exec(url);
  if (url === '/api/locales') {
    return Promise.resolve({ ok: true, json: () => Promise.resolve({ languages: [
      { code: 'en', name: 'English' }, { code: 'ru', name: 'Русский' }] }) });
  }
  if (!m) return Promise.reject(new Error('404 ' + url));
  const file = path.join(locales, m[1] + '.json');
  if (!fs.existsSync(file)) return Promise.reject(new Error('404 ' + url));
  return Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(fs.readFileSync(file, 'utf8'))) });
};

vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(root, 'ui', 'i18n.js'), 'utf8'), sandbox, { filename: 'i18n.js' });

const t = sandbox.t;

sandbox.BoardcamI18n.init().then(function () {
  const checks = [
    // основной случай: ui/app.js зовёт t(key, params) — язык текущий (ru)
    ['t(key, params) вместо шаблона', t('relief.toolOption', { title: 'Jenny', dia: 12 }),
     'Jenny — Ø 12.0 мм'],
    // явный язык по-прежнему работает
    ['t(key, lang, params)', t('relief.toolOption', 'en', { title: 'Jenny', dia: 12 }),
     'Jenny — Ø 12.0 mm'],
    ['число с {:1f}', t('relief.toolHint', { dia: 6.35, rpm: 16000, feed: 1500 }),
     'Ø 6.3 мм · 16\u00a0000 об/мин · 1500 мм/мин'],
    ['множественное число ru', t('surface.linesResult', { lines: 2 }), '2 строки'],
    ['без параметров', t('common.save'), 'Сохранить'],
  ];
  let bad = 0;
  checks.forEach(function (c) {
    const name = c[0], got = c[1], want = c[2];
    if (got !== want) {
      bad++;
      console.error('FAIL ' + name + ': got ' + JSON.stringify(got) + ', want ' + JSON.stringify(want));
    } else {
      console.log('ok   ' + name);
    }
  });
  process.exit(bad ? 1 : 0);
}).catch(function (e) {
  console.error('FAIL harness: ' + (e && e.stack || e));
  process.exit(1);
});
"""


@pytest.mark.skipif(NODE is None, reason="node не установлен")
def test_ui_t_accepts_params_without_lang():
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(HARNESS)
        harness = f.name
    try:
        res = subprocess.run([NODE, harness, ROOT], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(harness)
    assert res.returncode == 0, "ui/i18n.js: параметры шаблона не подставляются\n" + res.stdout + res.stderr


def test_ui_relief_locale_keys_exist():
    """Все ключи подписей фрез на вкладке «Рельеф» есть в обоих словарях."""
    for lang in ("ru", "en"):
        with open(os.path.join(ROOT, "locales", lang + ".json"), encoding="utf-8") as f:
            strings = json.load(f)["strings"]
        for key in ("relief.toolOption", "relief.toolHint", "relief.summaryRoughTool",
                    "relief.summaryTool", "relief.summaryDetail"):
            assert key in strings, "%s: нет ключа %s" % (lang, key)


DEFAULT_LANG_JS = r"""
const api = sandbox.BoardcamI18n;
const CHOICE = 'boardcam.lang.choice';
const seen = [];
function check(name, got, want) {
  if (got !== want) throw new Error(name + ': got ' + got + ', want ' + want);
}
api.init().then(function () {
  check('default language', api.getLang(), 'en');
  check('nothing stored without a choice', store[CHOICE], undefined);
  api.onLangChange(function (lang) { seen.push(lang); });
  api.setLang('ru');
  return new Promise(function (resolve) { setTimeout(resolve, 100); });
}).then(function () {
  check('language after the choice', api.getLang(), 'ru');
  check('listener', seen.join(), 'ru');
  check('stored choice', store[CHOICE], 'ru');
  api.setLang('en');
  store[CHOICE] = 'ru';
  return api.init();
}).then(function () {
  check('choice restored on the next start', api.getLang(), 'ru');
  process.exit(0);
}).catch(function (e) {
  console.error('FAIL ' + e.message);
  process.exit(1);
});
"""


@pytest.mark.skipif(NODE is None, reason="node не установлен")
def test_ui_defaults_to_english_and_stores_only_explicit_choice(tmp_path):
    """A Russian browser and the legacy auto-saved key must not override English."""
    setup = HARNESS.split("const t = sandbox.t;")[0]
    old = "localStorage: { getItem: () => 'ru', setItem: () => {} },"
    assert old in setup
    setup = setup.replace(old, "localStorage: { getItem: (k) => (k in store ? store[k] : null),"
                               " setItem: (k, v) => { store[k] = v; } },")
    setup = setup.replace("const sandbox = {", "const store = { 'boardcam.lang': 'ru' };\nconst sandbox = {")
    script = tmp_path / "default_lang.js"
    script.write_text(setup + DEFAULT_LANG_JS, encoding="utf-8")
    res = subprocess.run([NODE, str(script), ROOT], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
