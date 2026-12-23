# Фронтенд (ui/)

index.html — статическая разметка (data-i18n атрибуты; {{VERSION}} подставляет сервер).
app.js — логика: api() (fetch + ошибки {code,params}), рендер заданий/плана/генерации/библиотеки/прогонов/скетча/торцовки, переключатель языка.
sheet.js — вкладка «Лист»: форма, рисунок раскладки поверх relief_layout.js, запросы к /api/sheet/*.
viewer.js — 3D-просмотр (STL/heightmap, WebGL).
i18n.js — i18n-рантайм: t(), BoardcamI18n (init/setLang/onLangChange/languages/translateStatic/has), data-i18n, переключение без reload.
Форма задания: селект roundover (off/outer/pockets/all), подписи X/Y/Z в параметрах и панели плана; вьюер — оси X/Y/Z.

Ошибки API: data.error = {code, params} → t(code, params). Вердикт: "ok"/"bad" → t('report.verdict.ok'/'bad').
