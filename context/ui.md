# Frontend (ui/)

index.html — static markup (data-i18n attributes; {{VERSION}} is substituted by the server).
app.js — logic: api() (fetch + errors {code,params}), rendering of jobs/plan/generation/library/runs/sketch/surfacing, language switcher.
sheet.js — Sheet tab: form, layout drawing over relief_layout.js, requests to /api/sheet/*.
viewer.js — 3D view (STL/heightmap, WebGL).
i18n.js — i18n runtime: t(), BoardcamI18n (init/setLang/onLangChange/languages/translateStatic/has), data-i18n, switching without reload.
Job form: roundover select (off/outer/pockets/all), X/Y/Z labels in the parameters and plan panel; viewer — X/Y/Z axes.

API errors: data.error = {code, params} -> t(code, params). Verdict: "ok"/"bad" -> t('report.verdict.ok'/'bad').
