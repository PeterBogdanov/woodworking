# Frontend (ui/)

index.html — static markup (data-i18n attributes; {{VERSION}} is substituted by the server).
app.js — logic: api() (fetch + errors {code,params}), rendering of jobs/plan/generation/library/runs/sketch/surfacing, language switcher.
sheet.js — Sheet tab: form, layout drawing over relief_layout.js, requests to /api/sheet/*.
thumbs.js — `BoardcamThumbs`: a 64 px box next to every run, job, shape, engraving drawing, bit and clamp. Runs show `preview` from /api/runs with `loading="lazy"`. Jobs, shapes and drawings come from /api/thumb.svg: only the visible ones, one request at a time, because the server is single-threaded; the SVG goes into an `<img>`, never into the page. Bits and clamps are inline SVG made from their sizes, all bits at 1.6 px per mm. No picture: an icon of icons.svg with the reason in the title. `refresh()` after a change of jobs, shapes or language asks again, old pictures stay until the answer.
Two looks of one page, `<html data-ui="new|classic">`; the script in the head of index.html sets it before the first paint (localStorage `boardcam.ui`, default new; `?ui=classic` for one visit).
new.js — the new look: moves the fields of the classic page into five steps (part, blank, bits, check, machine) and shows summaries. No safety rules of its own: it calls `window.BoardcamApp` and listens to the `boardcam` events of app.js. A new job field in index.html must get a place in `bodies` of new.js (tests/test_ui_new.py checks it).
new.css — its colors (`data-theme="dark|light"`, localStorage `boardcam.theme`, default dark) and layout, scoped to `[data-ui="new"]`; it redefines the variables of styles.css. icons.svg — own icons: `i-*` interface, `o-*` operations.
Runs tab (openRun in app.js): jobs, sheets, relief and surfacing alike. `gateRun` takes the links to the programs and run.zip away when the verdict is bad.
A run with a `kind` (relief, surface) has no job sheet, and the picture of a relief is preview.png.
direct.js — surfacing and relief in the new look: the drawing left, the fields right, one main button that calculates and then hands the programs over. It only moves elements of index.html; app.js says with the event `direct` that a result has appeared or is void. A new field of these tabs must get a place in `body` there (tests/test_ui_new.py checks it).
A job begins with "New job" in the header: a ready shape, a drawing or picture, a hand-drawn sketch. In the new look the sketch is a page behind this button, its tab is hidden. Language, look and theme are in the settings menu.
laser.js — the Laser tab, laid out by direct.js. Blocks with `data-laser` belong to an operation or a source; hidden ones are disabled and not checked. `data-optional` on a number means it may be empty. Power and speed have no default on purpose.
Sketch (`initSketch` in app.js): crop → read the sizes (or type them, then the photo stays here) → the outline over the photo with the sizes → make the shape. Every edit traces again; the button is locked until the answer for the present numbers. A guessed number has the class `guessed`. An empty side is taken from the proportions. The model draws the whole shape only from the fold "The outline is wrong?".
drawing.js — the drawing of the new look, placed by new.js; in the classic look it does nothing. It draws:
- the dimension lines and the line of the section: an SVG in screen pixels over the top view, positions from its `data-mm-*` and `data-blank`. Only the grip of the line takes the pointer, so the clamps below stay draggable;
- the section under the top view, at its scale and only on the Part step (GET /api/section, the parameters of the top view plus `section_y`). It shows the design, not the result of the programs. Hidden on screens up to 800 px;
- the clamp list of the Blank step. The state comes from POST /api/clamps and is kept with the parameters it was given for; any other parameters, an edit, a failure or a run that did not pass the check give "not checked". No geometry of clamps in JavaScript.
Events of app.js: `sources` means the library or the file of the shape changed, so answers for the same parameters are void too.
No plan and no programs without a material: `noMaterial()` in app.js shows the error and sends the event `material`, new.js opens the Blank step. Saving is allowed.
keepouts.js folds the coordinates of a clamp in the new look (`.ko-coords`), the height stays in sight; a wrong number unfolds them.
Nothing of the user is lost or outdated without a word:
- saving under the name of another job or of an example asks first (`_name` is the name the job was opened with), a name that cannot be saved opens its field (event `name`);
- in the new look another job in place of a changed one asks first (`touched()` in new.js), closing the page asks too;
- surfacing and relief: an edit takes the result away (`dropSurf`, `dropRelief`), an empty number or one outside its limits stops the calculation (`badNumber`), it is never replaced by a default;
- `restart` in /api/doctor: the program on the disk is newer than the server, the page says to restart it. A server too old to know the field counts as outdated.
viewer.js — 3D view (STL/heightmap, WebGL).
i18n.js — i18n runtime: t(), BoardcamI18n (init/setLang/onLangChange/languages/translateStatic/has), data-i18n, switching without reload.
Job form: roundover select (off/outer/pockets/all), X/Y/Z labels in the parameters and plan panel; viewer — X/Y/Z axes.

API errors: data.error = {code, params} -> t(code, params). Verdict: "ok"/"bad" -> t('report.verdict.ok'/'bad').
