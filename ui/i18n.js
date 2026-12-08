/* boardcam UI — i18n. Один источник словарей: locales/<lang>.json (отдаёт сервер).
   Ключ + именованные параметры; plural через Intl.PluralRules; числа/даты через Intl.
   Переключение языка без перезагрузки (перерисовка по data-i18n и событию langchange). */
(function (global) {
'use strict';

var DEFAULT_LANG = 'en';
var STORAGE_KEY = 'boardcam.lang';
var catalogs = {};      // lang -> {meta, strings}
var langList = [];      // [{code, name}] — полный список из /api/locales
var current = DEFAULT_LANG;
var listeners = [];
var ready = false;

function hasLang(code) {
  if (catalogs[code]) return true;
  for (var i = 0; i < langList.length; i++) if (langList[i].code === code) return true;
  return false;
}

function detectLang() {
  try {
    var s = localStorage.getItem(STORAGE_KEY);
    if (s && hasLang(s)) return s;
  } catch (e) { /* приватный режим */ }
  var nav = (navigator.languages && navigator.languages[0]) || navigator.language || '';
  var base = (nav.split('-')[0] || '').toLowerCase();
  return (base && hasLang(base)) ? base : DEFAULT_LANG;
}

function resolve(code, lang) {
  var d = catalogs[lang];
  if (d && d.strings && code in d.strings) return d.strings[code];
  if (lang !== DEFAULT_LANG) {
    var en = catalogs[DEFAULT_LANG];
    if (en && en.strings && code in en.strings) return en.strings[code];
  }
  return null;
}

function pluralCategory(lang, n) {
  try { return new Intl.PluralRules(lang).select(n); } catch (e) { return n === 1 ? 'one' : 'other'; }
}

function selector(params) {
  if (!params) return 0;
  if ('count' in params) return params.count;
  if ('n' in params) return params.n;
  for (var k in params) { var v = params[k]; if (typeof v === 'number') return v; }
  return 0;
}

function interpolate(tpl, params, lang) {
  if (!params) return tpl;
  return tpl.replace(/\{([A-Za-z_][\w]*)(?::\.(\d+)f)?\}/g, function (_, name, digits) {
    var v = params[name];
    if (v === undefined || v === null) return '{' + name + '}';
    if (typeof v === 'number') {
      if (digits !== undefined) return Number(v).toFixed(parseInt(digits, 10));
      try { return new Intl.NumberFormat(lang).format(v); } catch (e) { return String(v); }
    }
    return String(v);
  });
}

function t(code, lang, params) {
  /* Два способа вызова: t(code, params) — язык текущий (так зовёт весь ui/app.js),
     и t(code, lang, params) — язык задан явно. Объект во втором аргументе — это params. */
  if (lang && typeof lang === 'object') { params = lang; lang = null; }
  lang = lang || current;
  var v = resolve(code, lang);
  if (v === null || v === undefined) {
    if (typeof console !== 'undefined') console.warn('[i18n] нет перевода для', code, '(', lang, ')');
    return code;
  }
  if (typeof v === 'object') {
    var cat = pluralCategory(lang, selector(params));
    v = v[cat] || v.other || v[Object.keys(v)[0]] || code;
  }
  return interpolate(v, params, lang);
}

function applyLang(lang, notify) {
  if (!catalogs[lang]) lang = DEFAULT_LANG;
  current = lang;
  try { localStorage.setItem(STORAGE_KEY, lang); } catch (e) { /* приватный режим */ }
  if (document && document.documentElement) document.documentElement.lang = lang;
  global.BoardcamLang = lang;
  if (notify !== false) {
    listeners.forEach(function (fn) { try { fn(lang); } catch (e) {} });
    if (document) document.dispatchEvent(new CustomEvent('boardcam:langchange', { detail: lang }));
  }
}

/* Публичное переключение: если словарь ещё не загружен — грузим, затем применяем. */
function setLang(lang, notify) {
  if (catalogs[lang]) {
    applyLang(lang, notify);
  } else {
    load(lang).then(function () { applyLang(lang, notify); })
              .catch(function () { applyLang(DEFAULT_LANG, notify); });
  }
}

function load(lang) {
  return fetch('/locales/' + lang + '.json')
    .then(function (r) { if (!r.ok) throw new Error('locale ' + lang); return r.json(); })
    .then(function (d) { catalogs[lang] = d; return d; });
}

function fetchLanguages() {
  return fetch('/api/locales')
    .then(function (r) { if (!r.ok) throw new Error('locales'); return r.json(); })
    .then(function (d) { langList = d.languages || []; })
    .catch(function () { langList = []; });
}

function init() {
  return fetchLanguages().then(function () {
    var target = detectLang();       // localStorage → браузер → en (по полному списку)
    var jobs = [load(DEFAULT_LANG)];
    if (target !== DEFAULT_LANG) jobs.push(load(target).catch(function () { return null; }));
    return Promise.all(jobs).then(function () {
      applyLang(target, false);
      ready = true;
      translateStatic(document.body);
      return current;
    });
  });
}

/* Статическая разметка: data-i18n="key" (текст) и data-i18n-<attr>="key" (атрибуты). */
function translateStatic(root) {
  if (!root || !root.querySelectorAll) return;
  Array.prototype.forEach.call(root.querySelectorAll('[data-i18n]'), function (el) {
    el.textContent = t(el.getAttribute('data-i18n'));
  });
  var ATTRS = ['placeholder', 'title', 'alt', 'aria-label'];
  ATTRS.forEach(function (a) {
    Array.prototype.forEach.call(root.querySelectorAll('[data-i18n-' + a + ']'), function (el) {
      el.setAttribute(a, t(el.getAttribute('data-i18n-' + a)));
    });
  });
}

if (document) {
  document.addEventListener('DOMContentLoaded', function () {
    init().catch(function () { /* офлайн: остаёмся на en, ключи-фолбэк */ });
  });
}

global.t = t;
global.BoardcamLang = DEFAULT_LANG;
global.BoardcamI18n = {
  t: t,
  setLang: setLang,
  getLang: function () { return current; },
  init: init,
  ready: function () { return ready; },
  onLangChange: function (fn) { listeners.push(fn); },
  translateStatic: translateStatic,
  has: function (code) { return resolve(code, current) !== null; },
  languages: function () {
    if (langList.length) return langList.map(function (l) { return { code: l.code, name: l.name }; });
    return Object.keys(catalogs).map(function (c) {
      return { code: c, name: (catalogs[c].meta && catalogs[c].meta.name) || c };
    });
  }
};
})(window);
