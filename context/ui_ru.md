# Фронтенд (ui/)

index.html — статическая разметка (data-i18n атрибуты; {{VERSION}} подставляет сервер).
app.js — логика: api() (fetch + ошибки {code,params}), рендер заданий/плана/генерации/библиотеки/прогонов/скетча/торцовки, переключатель языка.
sheet.js — вкладка «Лист»: форма, рисунок раскладки поверх relief_layout.js, запросы к /api/sheet/*.
У страницы два вида, `<html data-ui="new|classic">`; скрипт в head файла index.html ставит его до первой отрисовки (localStorage `boardcam.ui`, по умолчанию new; `?ui=classic` на одно открытие).
new.js — новый вид: раскладывает поля прежней страницы по пяти шагам (деталь, заготовка, фрезы, проверка, станок) и показывает итоги. Своих запросов и правил безопасности нет: он вызывает `window.BoardcamApp` и слушает события `boardcam` из app.js. Новому полю задания в index.html нужно место в `bodies` файла new.js (проверяет tests/test_ui_new.py).
new.css — его цвета (`data-theme="dark|light"`, localStorage `boardcam.theme`, по умолчанию dark) и раскладка, только под `[data-ui="new"]`; переопределяет переменные styles.css. icons.svg — свои значки: `i-*` интерфейс, `o-*` операции.
Вкладка «Прогоны» (openRun в app.js): задания, листы, рельеф и торцовка одинаково. При плохом вердикте `gateRun` убирает ссылки на программы и run.zip.
У прогона с `kind` (relief, surface) нет карты работы, а картинка рельефа лежит в preview.png.
viewer.js — 3D-просмотр (STL/heightmap, WebGL).
i18n.js — i18n-рантайм: t(), BoardcamI18n (init/setLang/onLangChange/languages/translateStatic/has), data-i18n, переключение без reload.
Форма задания: селект roundover (off/outer/pockets/all), подписи X/Y/Z в параметрах и панели плана; вьюер — оси X/Y/Z.

Ошибки API: data.error = {code, params} → t(code, params). Вердикт: "ok"/"bad" → t('report.verdict.ok'/'bad').
