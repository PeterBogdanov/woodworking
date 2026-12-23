# Frontend (ui/)

index.html — static markup (data-i18n attributes; {{VERSION}} is substituted by the server).
app.js — logic: api() (fetch + errors {code,params}), rendering of jobs/plan/generation/library/runs/sketch/surfacing, language switcher.
sheet.js — Sheet tab: form, layout drawing over relief_layout.js, requests to /api/sheet/*.
Two looks of one page, `<html data-ui="new|classic">`; the script in the head of index.html sets it before the first paint (localStorage `boardcam.ui`, default new; `?ui=classic` for one visit).
new.js — the new look: moves the fields of the classic page into five steps (part, blank, bits, check, machine) and shows summaries. No requests or safety rules of its own: it calls `window.BoardcamApp` and listens to the `boardcam` events of app.js. A new job field in index.html must get a place in `bodies` of new.js (tests/test_ui_new.py checks it).
new.css — its colors (`data-theme="dark|light"`, localStorage `boardcam.theme`, default dark) and layout, scoped to `[data-ui="new"]`; it redefines the variables of styles.css. icons.svg — own icons: `i-*` interface, `o-*` operations.
Runs tab (openRun in app.js): jobs, sheets, relief and surfacing alike. `gateRun` takes the links to the programs and run.zip away when the verdict is bad.
A run with a `kind` (relief, surface) has no job sheet, and the picture of a relief is preview.png.
viewer.js — 3D view (STL/heightmap, WebGL).
i18n.js — i18n runtime: t(), BoardcamI18n (init/setLang/onLangChange/languages/translateStatic/has), data-i18n, switching without reload.
Job form: roundover select (off/outer/pockets/all), X/Y/Z labels in the parameters and plan panel; viewer — X/Y/Z axes.

API errors: data.error = {code, params} -> t(code, params). Verdict: "ok"/"bad" -> t('report.verdict.ok'/'bad').
