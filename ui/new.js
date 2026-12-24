/* ui/new.js — the new look: the fields of the classic page laid out in five steps.
   All logic, requests and safety checks stay in app.js. This file moves nodes, shows summaries and
   listens to the "boardcam" events of app.js. The classic page needs only the switch from here. */
(function () {
'use strict';

var root = document.documentElement, app = window.BoardcamApp, state = app.state, h = app.h, t = window.t;
var VERSION = (document.currentScript.src.split('?v=')[1] || '');
var DRAFT = 'boardcam.draft', NS = 'http://www.w3.org/2000/svg';

function $(sel, from) { return (from || document).querySelector(sel); }
function all(sel, from) { return Array.prototype.slice.call((from || document).querySelectorAll(sel)); }
function remember(key, value) { try { window.localStorage.setItem(key, value); } catch (e) { /* works without a storage */ } }
function clear(node) { node.textContent = ''; return node; }

/* ---------- switch of the look: works in both ---------- */
/* The job goes along, edited or not, so switching loses nothing. */
function switchTo(ui) {
  if (root.dataset.ui === ui) return;
  remember('boardcam.ui', ui);
  moving = true;
  try { sessionStorage.setItem(DRAFT, JSON.stringify({ job: state.job, tab: state.tab || 'jobs' })); } catch (e) { /* opens empty */ }
  window.location.assign(window.location.pathname);
}
var moving = false, carried = false;      // the page is left only to change its look; the job came along
function restoreDraft() {
  var draft = null;
  try { draft = JSON.parse(sessionStorage.getItem(DRAFT)); sessionStorage.removeItem(DRAFT); } catch (e) { return; }
  if (!draft) return;
  if (draft.job && draft.job.shape) { carried = true; app.restore(draft.job); }
  if (draft.tab && draft.tab !== 'jobs' && $('#tab-' + draft.tab)) app.showTab(draft.tab);
}
all('.ui-mode button').forEach(function (b) {
  b.setAttribute('aria-pressed', String(b.dataset.ui === root.dataset.ui));
  b.addEventListener('click', function () { switchTo(b.dataset.ui); });
});
document.addEventListener('boardcam', function (e) { if (e.detail === 'ready') restoreDraft(); });
if (root.dataset.ui !== 'new') return;

/* ---------- building blocks ---------- */
function icon(id) {
  var svg = document.createElementNS(NS, 'svg'), use = document.createElementNS(NS, 'use');
  svg.setAttribute('class', 'ic');
  svg.setAttribute('aria-hidden', 'true');
  use.setAttribute('href', '/ui/icons.svg?v=' + VERSION + '#' + id);
  svg.appendChild(use);
  return svg;
}
function text(tag, key, cls) { return h(tag, { 'data-i18n': key, class: cls }); }
function field(id) { return $('#' + id).closest('label'); }
function more(key, nodes, id) {
  return h('details', { class: 'n-more', id: id }, [h('summary', {}, [icon('i-more'), text('span', key)])].concat(nodes));
}
function hintOf(key) { return $('#job-editor [data-i18n="' + key + '"]'); }

/* ---------- frame: rail, top bar ---------- */
var TAB_ICONS = { jobs: 'i-part', sheet: 'i-sheet', sketch: 'i-sketch', surface: 'i-surface', relief: 'i-relief', laser: 'i-laser',
                  library: 'i-library', runs: 'i-runs' };
var top = $('header.top'), main = $('main');
var rail = h('aside', { class: 'n-rail' }, [h('span', { class: 'n-logo', title: 'boardcam ' + VERSION }, icon('i-zero')), $('nav.tabs')]);
document.body.insertBefore(rail, top);
all('.tab').forEach(function (b) {
  var key = b.getAttribute('data-i18n');
  b.removeAttribute('data-i18n');
  clear(b).appendChild(icon(TAB_ICONS[b.dataset.tab]));
  b.appendChild(text('span', key));
});
var toList = h('button', { type: 'button', class: 'btn n-back', onclick: function () { if (state.tab === 'sketch') app.showTab('jobs'); open('list'); } }, text('span', 'new.allJobs'));
var title = h('b', { class: 'n-title' }), tag = h('span', { class: 'n-tag' });
/* Settings are needed rarely: language, look and theme are in one menu. */
function setTheme(name) {
  root.dataset.theme = name;
  remember('boardcam.theme', name);
  all('button', themes).forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.theme === name)); });
  if (state.playback && state.openRun && !$('#run-viewer').hidden) app.openRun(state.openRun);    // the path takes its colors from the theme
}
var themes = h('span', { class: 'n-seg' }, ['dark', 'light'].map(function (name) {
  return h('button', { type: 'button', 'data-theme': name, 'data-i18n': 'new.theme.' + name, onclick: function () { setTheme(name); } });
}));
var menu = h('details', { class: 'n-menu' }, [
  h('summary', { class: 'btn n-icon', 'data-i18n-title': 'new.settings', 'data-i18n-aria-label': 'new.settings' }, icon('i-settings')),
  h('div', { class: 'n-menu-box' }, [
    h('label', {}, [text('span', 'common.language'), $('#lang')]),
    h('div', {}, [text('span', 'new.look'), $('.ui-mode')]),
    h('div', {}, [text('span', 'new.theme'), themes]),
    h('p', { class: 'hint', text: 'boardcam ' + VERSION })])]);
document.addEventListener('pointerdown', function (e) { if (menu.open && !menu.contains(e.target)) menu.open = false; });
menu.addEventListener('keydown', function (e) { if (e.key === 'Escape' && menu.open) { menu.open = false; $('summary', menu).focus(); } });
setTheme(root.dataset.theme);
var save = $('#job-save');
var create = h('button', { type: 'button', class: 'btn primary n-create', 'aria-expanded': 'false', onclick: function () { choose(ways.hidden); } }, text('span', 'jobs.new'));
[toList, title, tag, h('span', { class: 'n-space' }), create, save, menu].forEach(function (n) { top.appendChild(n); });
main.insertBefore($('#global-error'), main.firstChild);
main.insertBefore($('#doctor-banner'), main.firstChild);

/* ---------- steps ---------- */
var STEPS = [
  { id: 'part', icon: 'i-part', title: 'new.step.part', next: 'new.next.blank' },
  { id: 'blank', icon: 'i-stock', title: 'new.step.blank', next: 'new.next.bits' },
  { id: 'bits', icon: 'i-bit', title: 'new.step.bits', next: 'new.next.check' },
  { id: 'check', icon: 'i-check', title: 'new.step.check', next: 'new.next.machine' },
  { id: 'machine', icon: 'i-machine', title: 'new.step.machine' }
];
var tab = $('#tab-jobs');
var clampEditor = more('drawing.clamp.edit', [hintOf('keepouts.hint'), $('#job-keepouts')]);
var drawing = window.BoardcamDrawing({ icon: icon, refresh: refresh, editor: clampEditor, step: function () { return step; } });
var blankRows = h('tbody'), bits = h('div', { class: 'n-bits' }), check = h('div'), machine = h('div');
var paramsTable = $('#job-overrides').closest('.tbl-wrap');

var bodies = {
  part: [field('job-name'), h('div', { class: 'grid2' }, [field('job-shape'), field('job-preset')]),
    text('h3', 'jobs.shapeParams'), paramsTable, field('job-roundover'),
    more('engrave.title', [hintOf('engrave.hint'), hintOf('engrave.depthHint'), $('#job-engrave'),
      h('div', { class: 'btns' }, [$('#job-engrave-add'), $('#job-artwork-add')]), $('#job-artwork-file'), $('#job-artwork-status')]),
    more('new.notes', [field('job-notes'), h('div', { class: 'btns' }, $('#job-delete')), $('#job-confirm')])],
  blank: [field('job-material'), text('h3', 'new.blankSize'), h('table', { class: 'tbl n-blank' }, blankRows),
    text('h3', 'new.clamps'), drawing.clamps, clampEditor,
    more('new.more.blank', [field('job-count'), field('job-flatten'), field('job-profile'), field('job-bridge'), hintOf('keepouts.bridgeHint')])],
  bits: [bits, more('new.replaceBits', $('#job-tools')), field('job-programs'), field('job-rest'), field('job-roughing')],
  check: [check, more('new.report', $('#gen-panel')), more('new.planDetails', $('#plan-panel'))],
  machine: [machine]
};

var bar = h('nav', { class: 'n-steps' }), sections = {}, buttons = {}, summaries = {};
STEPS.forEach(function (s, i) {
  summaries[s.id] = h('small');
  buttons[s.id] = h('button', { type: 'button', title: String(i + 1), onclick: function () { go(s.id); } },
    [icon(s.icon), h('span', {}, [text('b', s.title), summaries[s.id]])]);
  bar.appendChild(buttons[s.id]);
  sections[s.id] = h('div', { class: 'n-step', hidden: true }, [text('h2', s.title)].concat(bodies[s.id]));
});
var back = h('button', { type: 'button', class: 'btn', 'data-i18n': 'new.back', onclick: function () { move(-1); } });
var next = h('button', { type: 'button', class: 'btn primary', onclick: function () { nextAction(); } });
var all3d = h('a', { class: 'btn primary', hidden: true }, [icon('i-download'), text('span', 'new.downloadAll')]);
var banner = h('div', { class: 'banner', hidden: true });
var viewTop = h('div', { class: 'n-view-top' }, [$('#preview-card .preview'), $('#preview-error'), drawing.section]);
$('.preview', viewTop).appendChild(drawing.overlay);
var view3d = h('div', { class: 'n-view-3d', hidden: true }), no3d = text('p', 'new.no3d', 'n-empty');
view3d.appendChild(no3d);
var views = h('div', { class: 'n-seg' }, ['top', '3d'].map(function (v) {
  return h('button', { type: 'button', 'data-view': v, 'data-i18n': v === 'top' ? 'new.viewTop' : 'new.view3d', onclick: function () { show(v); } });
}));
var leave = h('div', { class: 'confirm', hidden: true });
$('#job-list').parentNode.insertBefore(leave, $('#job-list'));
/* Three ways to begin a job; the buttons are those of the classic page. A sketch is a page of its own, but not a tab. */
var ways = h('div', { class: 'n-ways', hidden: true }, [['job-new', 'i-part', 'new.way.shape'], ['job-new-shape', 'i-sheet', 'new.way.drawing'],
  ['job-from-sketch', 'i-sketch', 'new.way.sketch']].map(function (w) {
  var b = $('#' + w[0]);
  b.removeAttribute('data-i18n');
  b.className = 'n-way';
  clear(b).appendChild(icon(w[1]));
  b.appendChild(h('span', {}, [text('b', w[2]), text('small', w[2] + 'Hint')]));
  b.addEventListener('click', function () { choose(false); });
  return b;
}));
function choose(on) { ways.hidden = !on; create.setAttribute('aria-expanded', String(on)); }
$('.tab[data-tab="sketch"]').hidden = true;
$('#job-list').closest('.card').classList.add('n-jobs');
var list = h('div', { class: 'n-list' }, [ways, $('#shape-import'), $('#job-list').closest('.card')]);
var editor = h('div', { class: 'n-editor' }, [bar, h('div', { class: 'n-work' }, [
  h('div', { class: 'n-canvas' }, [banner, $('#job-stale'), h('div', { class: 'n-tools' }, [views, $('#job-sizes')]), viewTop, view3d]),
  h('div', { class: 'n-panel' }, [
    h('div', { class: 'n-scroll' }, STEPS.map(function (s) { return sections[s.id]; })),
    h('div', { class: 'n-foot' }, [$('#job-ask'), $('#job-note'), $('#job-error'), $('#job-status'), h('div', { class: 'n-act' }, [back, next, all3d])])])
])]);
tab.appendChild(list);
tab.appendChild(editor);
window.BoardcamDirect({ text: text, more: more });

/* ---------- state of the screen ---------- */
var page = 'list', step = 'part', view = 'top', lastJob = null, savedKey = null, openedKey = null, autoKey = null, autoTimer = null, run = null;

function open(name) { page = name; refresh(); }
function go(id) {
  step = id;
  $('.n-scroll').scrollTop = 0;
  show(id === 'machine' && result().gen ? '3d' : 'top');
}
function move(d) {
  var i = STEPS.findIndex(function (s) { return s.id === step; }) + d;
  if (STEPS[i]) go(STEPS[i].id);
}
function show(v) { view = v; refresh(); if (v === '3d') load3d(); }

/* What is known about the job as it is now; anything made for other parameters is already dropped by app.js. */
function result() {
  var gen = state.lastGen && state.lastGen.res;
  var plan = (gen && gen.plan) || (state.lastPlan && state.lastPlan.plan) || null, status = 'none';
  if (state.busy) status = 'busy';
  else if (state.failed) status = 'failed';
  else if (gen) status = gen.refused ? 'refused' : gen.ok ? 'ok' : 'bad';
  else if (plan) status = plan.ok ? 'planned' : 'refused';
  else if (!$('#job-stale').hidden) status = 'stale';
  return { gen: gen && !gen.refused ? gen : null, plan: plan, status: status };
}
function stable(v) {
  if (!v || typeof v !== 'object') return JSON.stringify(v);
  if (Array.isArray(v)) return '[' + v.map(stable).join() + ']';
  return '{' + Object.keys(v).sort().map(function (k) { return JSON.stringify(k) + ':' + stable(v[k]); }).join() + '}';
}
function keyOf(job) { return stable(app.payload(job)); }
function changed() { return !!state.job && (!state.job._saved || (savedKey !== null && savedKey !== keyOf(state.job))); }

/* Which step a refusal is fixed on. */
function stepOf(code) {
  if (/keepout|blank|count|flatten|material/.test(code)) return 'blank';
  if (/shape|design|inlay|wall_min|floor_min|_fits$|engrave_(depth|empty|overlap|place)/.test(code)) return 'part';
  return 'bits';
}

/* ---------- steps on the screen ---------- */
var pending = false;
function refresh() {
  if (pending) return;
  pending = true;
  Promise.resolve().then(function () { pending = false; draw(); });
}
function draw() {
  var job = state.job, jobs = (state.tab || 'jobs') === 'jobs';
  if (job !== lastJob) {
    lastJob = job; savedKey = null; autoKey = null; run = null;
    page = job ? 'job' : 'list';
    openedKey = job && (carried ? '' : keyOf(job));       // whether a carried job was edited is not known
    carried = false;
    leave.hidden = true;
    step = 'part'; view = 'top';
    if (job && job._saved) rememberSaved(job);
  }
  if (!job) page = 'list';
  var editing = jobs && page === 'job';
  root.dataset.page = editing ? 'job' : ['surface', 'relief', 'laser'].indexOf(state.tab) >= 0 ? 'direct' : 'other';
  var sketch = state.tab === 'sketch';
  $('.tab[data-tab="jobs"]').classList.toggle('active', jobs || sketch);
  list.hidden = page !== 'list';
  editor.hidden = page !== 'job';
  save.hidden = !editing;
  toList.hidden = !editing && !sketch;
  create.hidden = !jobs || editing;
  if (create.hidden) choose(false);
  var active = $('.tab.active span');
  title.textContent = editing ? job.name || t('jobs.new') : sketch ? t('new.way.sketch') : active ? active.textContent : '';
  var listed = editing && state.jobs.filter(function (j) { return j.name === job.name; })[0];
  tag.textContent = !editing ? '' : changed() ? t('new.unsaved') : listed && listed.source === 'example' ? t('jobs.exampleTag') : '';
  tag.className = 'n-tag' + (editing && changed() ? ' warn' : '');
  tag.hidden = !tag.textContent;
  if (editing) drawJob();
}
function rememberSaved(job) {
  fetch('/api/jobs/' + encodeURIComponent(job.name)).then(function (r) { return r.ok ? r.json() : null; }).then(function (saved) {
    if (saved && state.job === job) { savedKey = keyOf(app.normalize(saved)); refresh(); }
  }, function () { /* without the saved copy nothing is said about changes */ });
}

function drawJob() {
  var r = result(), i = STEPS.findIndex(function (s) { return s.id === step; });
  STEPS.forEach(function (s) {
    sections[s.id].hidden = s.id !== step;
    buttons[s.id].classList.toggle('on', s.id === step);
    buttons[s.id].classList.toggle('dn', r.status === 'ok' && s.id !== 'machine');
    if (s.id === step) buttons[s.id].setAttribute('aria-current', 'step'); else buttons[s.id].removeAttribute('aria-current');
    summaries[s.id].textContent = summary(s.id, r);
  });
  buttons.check.dataset.state = r.status;
  buttons.machine.dataset.state = r.gen ? r.status : '';
  drawBits(r);
  drawCheck(r);
  drawMachine(r);
  drawFoot(r, i);
  all('button', views).forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.view === view)); });
  viewTop.hidden = view !== 'top';
  view3d.hidden = view !== '3d';
  no3d.hidden = !!r.gen;
  $('#run-viewer').classList.toggle('n-off', !r.gen);
  drawing.draw(r);
  planSoon(r);
}

function selected(id) { var o = $('#' + id).selectedOptions[0]; return o && o.value ? o.textContent : ''; }
function minutesOf(gen) {
  return (gen.files || []).reduce(function (sum, f) { return sum + (f.minutes || 0); }, 0);
}
function toolIds(plan) {
  return Object.keys(plan.tools || {}).map(function (k) { return plan.tools[k].id; }).filter(function (x, i, a) { return a.indexOf(x) === i; });
}
var STATUS = { none: 'new.status.none', busy: 'new.status.busy', failed: 'new.status.failed', stale: 'new.status.stale', planned: 'new.status.planned',
               refused: 'new.status.refused', ok: 'new.status.ok', bad: 'new.status.bad' };
function summary(id, r) {
  if (id === 'part') return [state.job.shape, state.job.preset].filter(Boolean).join(' · ');
  if (id === 'blank') {
    var svg = $('#job-preview svg'), size = ((svg && svg.getAttribute('data-blank')) || '').split(' ').join(' × ');
    return [selected('job-material'), size].filter(Boolean).join(', ');
  }
  if (id === 'bits') return r.plan && r.plan.ok ? t('new.bitsSummary', { tools: toolIds(r.plan).length, programs: files(r.plan).length }) : t('common.auto');
  if (id === 'check') return t(STATUS[r.status]);
  return r.gen ? t('new.machineSummary', { n: r.gen.files.length, min: Math.round(minutesOf(r.gen)) }) : t('new.noPrograms');
}
function files(plan) {
  return (plan.ops || []).map(function (o) { return o.filename; }).filter(function (x, i, a) { return a.indexOf(x) === i; });
}

/* Kind of an operation -> its icon, color and name. */
var KINDS = { flatten: 'surface', inlay_clear: 'clear', inlay_vcarve: 'engrave' };
function glyph(kind) {
  var k = KINDS[kind] || kind, node = icon('o-' + k);
  node.style.color = 'var(--op-' + k + ')';
  return node;
}
function opName(op) { return KINDS[op.kind] && op.kind !== 'flatten' ? op.title : app.roleLabel(KINDS[op.kind] || op.kind); }
function toolText(tool) {
  return [tool.num ? 'T' + tool.num : '', tool.title || tool.name || tool.id, tool.dia ? 'Ø\u00a0' + tool.dia : ''].filter(Boolean).join(' · ');
}
function drawBits(r) {
  clear(bits);
  if (needsMaterial(bits, r)) return;
  if (!r.plan || !r.plan.ok) {
    bits.appendChild(h('p', { class: 'hint', text: t(r.status === 'refused' ? 'new.bitsRefused' : r.status === 'failed' ? 'new.status.failed' : 'new.bitsWait') }));
    if (r.status === 'refused') refusals(bits, r.plan);
    return;
  }
  r.plan.ops.forEach(function (op, i) {
    var tool = r.plan.tools[op.role] || {};
    bits.appendChild(h('div', { class: 'n-op', title: (r.plan.reasons || {})[op.role] || '' }, [h('span', { class: 'n-no', text: i + 1 }), glyph(op.kind),
      h('span', { class: 'n-name' }, [h('b', { text: opName(op) }), h('small', { text: toolText(tool) })])]));
  });
}
/* Before the material is chosen there is nothing to wait for: the way to its field instead. */
function needsMaterial(box, r) {
  if (r.plan || !app.noMaterial()) return false;
  box.appendChild(h('div', { class: 'n-refusal' }, [app.msgLine({ level: 'warning', text: t('jobs.needMaterial') }),
    h('button', { type: 'button', class: 'btn small', text: t('new.fixOn', { step: t('new.step.blank') }), onclick: function () { go('blank'); } })]));
  return true;
}
function refusals(box, plan) {
  (plan.refusals || []).forEach(function (m) {
    var at = stepOf(String(m.code || '')), s = STEPS.filter(function (x) { return x.id === at; })[0];
    box.appendChild(h('div', { class: 'n-refusal' }, [app.msgLine(m),
      at === step ? null : h('button', { type: 'button', class: 'btn small', text: t('new.fixOn', { step: t(s.title) }), onclick: function () { go(at); } })]));
  });
}
var VERDICT = { ok: ['i-ok', 'ok'], bad: ['i-stop', 'bad'], refused: ['i-stop', 'bad'], failed: ['i-stop', 'bad'], stale: ['i-warning', 'warn'] };
function drawCheck(r) {
  clear(check);
  var look = VERDICT[r.status] || ['i-check', 'plain'];
  check.appendChild(h('div', { class: 'n-verdict ' + look[1] }, [icon(look[0]), h('span', {}, [
    h('b', { text: r.status === 'ok' || r.status === 'bad' ? app.verdictLabel(r.gen.verdict) : t(STATUS[r.status]) }),
    h('small', { text: r.status === 'failed' ? state.failed : r.status === 'bad' ? t('common.doNotRun') : r.gen ? t('new.machineSummary', { n: r.gen.files.length, min: Math.round(minutesOf(r.gen)) }) : r.status === 'refused' ? '' : t('new.checkHint') })])]));
  if (needsMaterial(check, r) || !r.plan) return;
  refusals(check, r.plan);
  (r.plan.notes || []).forEach(function (m) { check.appendChild(app.msgLine(Object.assign({ level: 'note' }, m))); });
}
/* Router settings of the operations in their order; without operations, of the whole plan. */
function values(plan, ops, name) {
  return (ops || plan.ops).map(function (o) { return (plan.tools[o.role] || {})[name]; })
    .filter(function (x) { return x !== undefined && x !== null; }).map(function (x) { return String(Math.round(x * 10) / 10); })
    .filter(function (x, i, a) { return a.indexOf(x) === i; });
}
function drawMachine(r) {
  clear(machine);
  banner.hidden = true;
  all3d.removeAttribute('href');
  if (!r.gen) {
    machine.appendChild(h('p', { class: 'hint', text: t('new.machineEmpty') }));
    return;
  }
  var links = [all3d], playing = ($('#run-playback select') || {}).value;
  var dials = values(r.plan, null, 'dial'), speeds = values(r.plan, null, 'rpm'), same = dials.length < 2 && speeds.length < 2;
  all3d.setAttribute('href', r.gen.run.url + 'run.zip');
  r.gen.files.forEach(function (f, i) {
    var ops = r.plan.ops.filter(function (o) { return o.filename === f.name; });
    var link = h('a', { class: 'btn n-icon', href: f.url, download: f.name, title: t('new.download', { file: f.name }), 'aria-label': t('new.download', { file: f.name }) }, icon('i-download'));
    links.push(link);
    machine.appendChild(h('div', { class: 'n-op n-program' + (f.name === playing ? ' on' : '') }, [
      h('span', { class: 'n-no', text: i + 1 }),
      h('span', { class: 'n-glyphs' }, ops.map(function (o) { return glyph(o.kind); })),
      h('button', { type: 'button', class: 'n-name', title: f.name, onclick: function () { play(f.name); } }, [
        h('b', { text: ops.map(opName).join(', ') || f.name }),
        h('small', { text: ops.map(function (o) { return toolText(r.plan.tools[o.role] || {}); }).filter(function (x, k, a) { return a.indexOf(x) === k; }).join(', ') }),
        same ? null : h('small', { class: 'n-set', text: setting('dial', ops) + ' · ' + setting('rpm', ops) })]),
      h('span', { class: 'n-min', text: app.minutes(f.minutes) }), link]));
  });
  function setting(name, ops) { return t('new.' + name) + ' ' + (values(r.plan, ops, name).join(' → ') || '—'); }
  var origin = run && run.url === r.gen.run.url && run.origin;
  machine.appendChild(h('dl', { class: 'n-facts' }, [
    same ? h('div', {}, [h('dt', { text: t('new.dial') }), h('dd', { text: dials[0] || '—' })]) : null,
    same ? h('div', {}, [h('dt', { text: t('new.rpm') }), h('dd', { text: speeds[0] || '—' })]) : null,
    origin ? h('div', {}, [h('dt', { text: t('new.zero') }), h('dd', { text: t(origin === 'corner' ? 'origin.corner' : 'origin.center') })]) : null]));
  machine.appendChild(h('div', { class: 'btns' }, [
    h('a', { class: 'btn', href: r.gen.run.url + 'job_sheet.md', target: '_blank', text: t('new.jobSheet') }),
    h('a', { class: 'btn', href: r.gen.run.url + 'report.txt', target: '_blank', text: t('new.report') })]));
  app.gateRun(banner, links, r.gen.ok === true);
  banner.hidden = step !== 'machine';      // the Check step has its own verdict
}
function drawFoot(r, i) {
  var last = step === 'machine';
  back.hidden = !i;
  next.disabled = r.status === 'busy' || (step === 'check' && r.status === 'refused');    // nothing to make until it is fixed
  next.hidden = last && !!r.gen;
  all3d.hidden = !last || !r.gen;
  next.textContent = last ? t('new.toCheck') : step !== 'check' || r.status === 'ok' ? t(STEPS[i].next) : t(r.gen ? 'new.generateAgain' : 'new.generate');
}
function nextAction() {
  if (step === 'machine') return go('check');
  if (step === 'check' && result().status !== 'ok') return app.generate();
  if (step === 'blank' && app.noMaterial(true)) return;
  move(1);
}

/* Bits and refusals appear by themselves on the steps that show them; programs are made only by the button. */
function planSoon(r) {
  if ((step !== 'bits' && step !== 'check') || (r.status !== 'none' && r.status !== 'stale') || app.noMaterial()) return;
  var key = keyOf(state.job);
  if (key === autoKey) return;
  clearTimeout(autoTimer);
  autoTimer = setTimeout(function () {
    if (!state.job || state.busy || state.resultsFor) return;
    autoKey = keyOf(state.job);
    app.plan();
  }, 400);
}

/* ---------- 3D: the viewer of the Runs tab, borrowed ---------- */
function load3d() {
  var gen = result().gen;
  if (!gen || !gen.run) return;
  if ($('#run-viewer').parentNode !== view3d) view3d.appendChild($('#run-viewer'));
  if (state.openRun && state.openRun.url === gen.run.url) { if (state.viewer) state.viewer.render(); return; }
  app.loadRuns().then(function () {
    var r = state.runs.filter(function (x) { return x.job === gen.run.job && x.stamp === gen.run.stamp; })[0];
    if (r && result().gen === gen) return app.openRun(r).then(refresh);
  });
}
function giveBack() {
  if ($('#run-viewer').parentNode === view3d) $('#run-detail').appendChild($('#run-viewer'));
  if (state.viewer) state.viewer.render();
}
function play(name) {
  if (view !== '3d') show('3d');
  var select = $('#run-playback select');
  if (!select || select.value === name) return;
  select.value = name;
  select.dispatchEvent(new Event('change', { bubbles: true }));
}
$('#run-viewer').addEventListener('change', refresh);
function loadOrigin(gen) {
  if (!gen || !gen.run || (run && run.url === gen.run.url)) return;
  var mine = run = { url: gen.run.url, origin: null };
  fetch('/api/runs/' + encodeURIComponent(gen.run.job) + '/' + encodeURIComponent(gen.run.stamp)).then(function (r) { return r.json(); }).then(function (d) {
    mine.origin = d.design && d.design.blank && d.design.blank.origin;
    refresh();
  }, function () { /* the job sheet has it too */ });
}

/* ---------- parameters: sizes of the blank go to their own step ---------- */
var BLANK = { blank_x: 'new.blankX', blank_y: 'new.blankY', blank_thick: 'new.blankZ' };
function moveParams() {
  clear(blankRows);
  all('#job-overrides tr[data-param]').forEach(function (tr) {
    var input = $('input, select', tr), preset = $('.preset-val', tr).textContent, key = BLANK[tr.dataset.param];
    if (input.tagName === 'SELECT') input.options[0].textContent = preset;
    else input.placeholder = preset;
    if (!key) return;
    $('td', tr).textContent = t(key);
    blankRows.appendChild(tr);
  });
}

/* ---------- events ---------- */
document.addEventListener('boardcam', function (e) {
  if (e.detail === 'params') moveParams();
  if (e.detail === 'saved') { savedKey = openedKey = keyOf(state.job); }
  if (e.detail === 'material') { go('blank'); draw(); }
  if (e.detail === 'name') { go('part'); draw(); }      // the field has to be on the screen to get the focus
  if (e.detail === 'tab') {
    if (state.tab === 'jobs') { if (view === '3d' && page === 'job') load3d(); } else giveBack();
  }
  if (e.detail === 'results') {
    var gen = result().gen;
    loadOrigin(gen);
    if (gen && step === 'machine') show('3d');
    if (!gen && view === '3d') view = 'top';
  }
  refresh();
});
// a second click on Jobs in the rail leads to the list
$('.tab[data-tab="jobs"]').addEventListener('click', function () { if (root.dataset.page === 'job') open('list'); else if (state.job) open('job'); }, true);
$('#job-list').addEventListener('click', function (e) { if (state.job && e.target.closest('.row.sel')) open('job'); });
/* Another job takes the place of the open one: its changes are not dropped without a question. */
function touched() { return !!state.job && (savedKey || openedKey) !== keyOf(state.job); }
app.guard(function (action) {
  leave.hidden = true;
  if (!touched()) { action(); return; }
  app.showTab('jobs');
  open('list');
  app.ask(leave, t('jobs.confirmLeave', { name: state.job.name || t('jobs.new') }), t('jobs.leave'), action);
});
// the open job itself: back to it as it is, it is not read again over the changes
list.addEventListener('click', function (e) { if (e.target.closest('.row.sel') && touched()) { e.stopPropagation(); open('job'); } }, true);
window.addEventListener('beforeunload', function (e) { if (!moving && touched()) { e.preventDefault(); e.returnValue = ''; } });
document.addEventListener('keydown', function (e) {
  if (root.dataset.page !== 'job') return;
  var command = e.ctrlKey || e.metaKey;
  if (command && e.key.toLowerCase() === 's') { e.preventDefault(); if (!state.busy) app.save(); return; }
  if (command && e.key === 'Enter') { e.preventDefault(); if (!next.hidden && !next.disabled) nextAction(); return; }
  if (command || e.altKey || e.target.closest('input, select, textarea, button, a, summary')) return;
  if (e.key >= '1' && e.key <= '5') go(STEPS[e.key - 1].id);
  if (e.key === ' ' && view === '3d' && $('#run-playback .btn')) { e.preventDefault(); $('#run-playback .btn').click(); }
});
refresh();
})();
