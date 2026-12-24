/* boardcam UI — задания, библиотека, прогоны. Чистый JS, без зависимостей. */
(function () {
'use strict';

var ROLES = ['rough', 'finish', 'rest', 'clear', 'engrave', 'profile', 'groove', 'roundover', 'surface'];
var TOOL_TYPES = ['flat', 'bowl', 'ball', 'vee', 'surfacing', 'roundover'];
var NAME_RE = /^[A-Za-z0-9_.-]+$/;               // a shape: the name of an OpenSCAD file
var JOB_RE = /^[\p{L}\p{N}_.-]{1,64}$/u;         // a job: letters of any language

var state = {
  shapes: [],
  library: { tools: [], materials: [], machine: {}, dials: {}, clamps: [] },
  jobs: [],
  job: null,          // редактируемое задание
  runs: [],
  runsSel: {},
  viewer: null,
  lastPlan: null,
  lastGen: null
};

/* ---------- утилиты DOM ---------- */
function $(sel, root) { return (root || document).querySelector(sel); }
function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
function h(tag, attrs, children) {
  var e = document.createElement(tag);
  if (attrs) {
    Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
      else if (k.indexOf('on') === 0) e.addEventListener(k.slice(2), v);
      else if (k === 'checked' || k === 'disabled' || k === 'hidden' || k === 'selected' || k === 'value') e[k] = v;
      else e.setAttribute(k, v);
    });
  }
  append(e, children);
  return e;
}
function append(e, children) {
  if (children === undefined || children === null || children === false) return;
  if (Array.isArray(children)) { children.forEach(function (c) { append(e, c); }); return; }
  e.appendChild(children instanceof Node ? children : document.createTextNode(String(children)));
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }
function setErr(node, msg) { node.textContent = msg || ''; node.hidden = !msg; }
/* Brings a card that has just appeared onto the screen. */
function reveal(node, block) { if (node.scrollIntoView) node.scrollIntoView({ behavior: 'smooth', block: block || 'nearest' }); }
/* A question with its answer next to the button that caused it. */
function ask(box, text, yes, action) {
  clear(box).hidden = false;
  box.appendChild(document.createTextNode(text));
  box.appendChild(h('button', { type: 'button', class: 'btn small danger', text: yes, onclick: function () { box.hidden = true; action(); } }));
  box.appendChild(h('button', { type: 'button', class: 'btn small', text: t('common.cancel'), onclick: function () { box.hidden = true; } }));
  reveal(box);
}
/* The first number of the form that is empty or outside its limits gets the focus and a line that says what is wrong.
   Clamps have their own check. */
function badNumber(form) {
  var bad = $all('input[type="number"]', form).filter(function (i) {
    var v = parseFloat(i.value), min = parseFloat(i.min), max = parseFloat(i.max);
    if (i.dataset.optional !== undefined && i.value.trim() === '' && !i.validity.badInput) return false;
    return !i.classList.contains('ko-num') && !i.disabled && (isNaN(v) || v < min || v > max);
  })[0];
  $all('.number-error', form).forEach(function (e) { e.remove(); });
  if (!bad) return false;
  var label = bad.closest('label'), fold = bad.closest('details');
  if (fold) fold.open = true;
  reveal(bad, 'center');
  bad.focus({ preventScroll: true });
  label.appendChild(h('small', { class: 'errline number-error', text: t(bad.max ? 'form.numberBetween' : 'form.numberFrom', { min: bad.min, max: bad.max }) }));
  return true;
}
function enc(s) { return encodeURIComponent(String(s)); }
function fmt(n) { return (n === null || n === undefined || n === '') ? '—' : String(n); }
function num(n, d) { return (typeof n === 'number' && isFinite(n)) ? (d !== undefined ? n.toFixed(d) : String(n)) : fmt(n); }
function kb(bytes) { return typeof bytes === 'number' ? t('units.kb', { value: Math.round(bytes / 1024 * 10) / 10 }) : ''; }
function minutes(m) { return typeof m === 'number' ? t('units.min', { value: Math.round(m * 10) / 10 }) : ''; }
function roleLabel(role) { return t('role.' + role); }
function verdictLabel(v) {
  if (v === 'ok') return t('report.verdict.ok');
  if (v === 'bad') return t('report.verdict.bad');
  return (v === undefined || v === null) ? '' : String(v);
}
/* Machine-safety gate for a generated program: banner + NC download links.
   safe === false (keep-out or blank violations) disables the links. */
function gateRun(banner, links, safe) {
  banner.hidden = false;
  banner.className = 'banner ' + (safe ? 'ok' : 'bad');
  banner.textContent = safe ? verdictLabel('ok') : t('common.doNotRun') + '\n' + verdictLabel('bad');
  links.forEach(function (a) {
    if (!a) return;
    if (safe) {
      if (a.dataset.href) a.setAttribute('href', a.dataset.href);
      a.removeAttribute('aria-disabled');
    } else {
      if (a.getAttribute('href')) a.dataset.href = a.getAttribute('href');
      a.removeAttribute('href');
      a.setAttribute('aria-disabled', 'true');
    }
  });
}
function spinner(text) { return h('span', { class: 'status' }, [h('span', { class: 'spin' }), text || '']); }
// Server errors are strings or {code, params}.
function errorText(r) {
  return (r && r.errors || []).map(function (e) { return e && e.code ? t(e.code, e.params) : String(e); }).join('\n');
}
function msgClass(level) {
  var l = String(level || '').toLowerCase();
  if (l === 'error' || l === 'refuse' || l === 'refusal' || l === 'fatal') return 'msg bad';
  if (l === 'warn' || l === 'warning') return 'msg warn';
  return 'msg muted';
}
function msgLine(m) {
  var body = m.text ? String(m.text) : (m.code ? t(m.code, m.params) : '');
  var parts = [body];
  if (m.feature) parts.push('(' + m.feature + ')');
  return h('div', { class: msgClass(m.level), text: parts.join(' ') });
}

/* Новый вид (new.js) раскладывает те же поля по шагам; об изменениях он узнаёт отсюда. */
function emit(what) { document.dispatchEvent(new CustomEvent('boardcam', { detail: what })); }

/* ---------- HTTP ---------- */
async function api(method, path, body) {
  var opts = { method: method, headers: { 'Accept-Language': BoardcamI18n.getLang() } };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  var res = await fetch(path, opts);
  var text = await res.text();
  var data = null;
  if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
  if (!res.ok) {
    var errObj = data && data.error;
    var msg;
    if (errObj && typeof errObj === 'object' && errObj.code) {
      msg = t(errObj.code, errObj.params);
    } else {
      var plain = (typeof errObj === 'string' && errObj) ? errObj :
        (data && data.detail) || (data && Array.isArray(data.errors) && data.errors.join('; '));
      msg = plain || (text && data === null ? text.slice(0, 300) : '') || (res.status + ' ' + res.statusText);
    }
    var err = new Error(method + ' ' + path + ' → ' + msg);
    err.status = res.status; err.data = data;
    throw err;
  }
  if (data === null && text) throw new Error(method + ' ' + path + ': ' + t('errors.http.response_not_json'));
  return data;
}
async function fetchText(url) {
  var res = await fetch(url, { headers: { 'Accept-Language': BoardcamI18n.getLang() } });
  if (!res.ok) throw new Error(url + ' → ' + res.status + ' ' + res.statusText);
  return await res.text();
}
async function fetchBuffer(url) {
  var res = await fetch(url);
  if (!res.ok) throw new Error(url + ' → ' + res.status + ' ' + res.statusText);
  return await res.arrayBuffer();
}

/* ---------- вкладки ---------- */
function showTab(name) {
  $all('.tab').forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-tab') === name); });
  $all('main > section').forEach(function (s) { s.hidden = (s.id !== 'tab-' + name); });
  if (name === 'runs') loadRuns();
  if (name === 'library') loadLibrary();
  if (name === 'surface') loadSurfaceTools();
  if (name === 'relief') loadReliefTools();
  if (name === 'sketch') loadSketchModels();
  if (name === 'sheet') loadJobs().then(function () { state.sheet.refreshJobs(); });
  state.tab = name;
  emit('tab');
}

/* ---------- doctor ---------- */
async function loadDoctor() {
  var banner = $('#doctor-banner');
  try {
    var d = await api('GET', '/api/doctor');
    var msgs = [];
    if (d.restart !== false) msgs.push(t('doctor.restart'));     // a server older than this answer says nothing
    if (!d.openscad) msgs.push(d.openscad_missing || t('scad.missing'));
    if (d.library_error) msgs.push(t('doctor.library', { msg: d.library_error }));
    banner.textContent = msgs.join('\n');
    banner.hidden = !msgs.length;
  } catch (e) {
    setErr($('#global-error'), t('doctor.pollFailed', { msg: e.message }));
  }
}

/* ---------- формы (shapes) ---------- */
async function loadShapes() {
  try {
    state.shapes = await api('GET', '/api/shapes') || [];
  } catch (e) {
    state.shapes = [];
    setErr($('#global-error'), t('errors.load.shapes', { msg: e.message }));
  }
}
function findShape(name) {
  for (var i = 0; i < state.shapes.length; i++) if (state.shapes[i].name === name) return state.shapes[i];
  return null;
}
/* Тип параметра Customizer: числовой диапазон / перечисление / свободное поле. */
function paramKind(p) {
  var vals = Array.isArray(p.values) ? p.values.map(String) : [];
  if (vals.length >= 3) {
    var nums = vals.map(parseFloat);
    if (nums.every(isFinite)) {
      var step = nums[1] - nums[0];
      var uniform = step > 0 && nums.every(function (n, i) {
        return i === 0 || Math.abs((n - nums[i - 1]) - step) <= 1e-4 * Math.max(1, Math.abs(step));
      });
      if (uniform) return { type: 'range', min: nums[0], max: nums[nums.length - 1], step: parseFloat(step.toPrecision(6)) };
    }
  }
  if (vals.length) return { type: 'enum', values: vals };
  var d = p.default;
  if (typeof d === 'number' || (typeof d === 'string' && d.trim() !== '' && isFinite(Number(d)))) return { type: 'number' };
  return { type: 'text' };
}
/* Localized parameter name: of the shape, then a common one, then the comment in the .scad file. */
function paramLabel(shape, p) {
  var own = 'param.' + shape + '.' + p.name, common = 'param.common.' + p.name;
  return BoardcamI18n.has(own) ? t(own) : BoardcamI18n.has(common) ? t(common) : (p.label || p.name);
}
function paramHint(shape, p) {
  var k = 'param.' + shape + '.' + p.name + '.hint';
  return BoardcamI18n.has(k) ? t(k) : [p.name, p.label].filter(Boolean).join(': ');
}

/* ---------- библиотека (данные) ---------- */
async function loadLibrary() {
  try {
    var lib = await api('GET', '/api/library');
    state.library = { tools: lib.tools || [], materials: lib.materials || [], machine: lib.machine || {}, dials: lib.dials || {}, clamps: lib.clamps || [] };
    setErr($('#library-error'), '');
  } catch (e) {
    setErr($('#library-error'), t('errors.load.library', { msg: e.message }));
  }
  renderLibrary();
  if (state.job) { renderMaterialOptions(); renderToolSelects(); }
}
function findTool(id) {
  for (var i = 0; i < state.library.tools.length; i++) if (state.library.tools[i].id === id) return state.library.tools[i];
  return null;
}
function findMaterial(id) {
  for (var i = 0; i < state.library.materials.length; i++) if (state.library.materials[i].id === id) return state.library.materials[i];
  return null;
}

// Dial of the active router for the material rpm, falls back to the stored value.
function materialDial(m) {
  var d = state.library.dials[m.id];
  return d === undefined ? m.dial : d;
}

// Library text in the UI language, falls back to the base field.
function localized(rec, field) {
  return rec[field + '_' + BoardcamI18n.getLang()] || rec[field];
}

/* ================= ЗАДАНИЯ ================= */
async function loadJobs() {
  try {
    state.jobs = await api('GET', '/api/jobs') || [];
    setErr($('#jobs-error'), '');
  } catch (e) {
    setErr($('#jobs-error'), t('errors.load.jobs', { msg: e.message }));
  }
  renderJobList();
  BoardcamThumbs.refresh();
}
function renderJobList() {
  var box = clear($('#job-list'));
  if (!state.jobs.length) { box.appendChild(h('div', { class: 'muted', text: t('jobs.empty') })); return; }
  state.jobs.forEach(function (j) {
    if (j.error) {
      box.appendChild(h('div', { class: 'row broken', title: j.error }, [BoardcamThumbs.none(j.error),
        h('div', { class: 'row-text' }, [h('b', { text: j.name || '?' }), h('span', { class: 'muted', text: t('jobs.listError', { msg: j.error }) })])]));
      return;
    }
    box.appendChild(h('div', {
      class: 'row' + (state.job && state.job._saved && state.job._name === j.name ? ' sel' : ''),
      onclick: function () { replaceJob(function () { selectJob(j.name); }); }
    }, [BoardcamThumbs.job(j.name), h('div', { class: 'row-text' }, [
      h('b', { text: j.name }),
      j.source === 'example' ? h('span', { class: 'muted', text: t('jobs.exampleTag'), title: t('jobs.exampleHint') }) : null,
      h('span', { class: 'muted', text: [j.shape, j.preset].filter(Boolean).join(' / ') }),
      h('span', { class: 'muted', text: j.material || '' })
    ])]));
  });
}
// Built-in examples (source 'example') are read-only on the server: only user jobs can be deleted.
function jobDeletable(j) {
  if (!j || !j._saved) return false;
  var listed = (state.jobs || []).filter(function (x) { return x.name === j.name; })[0];
  return !listed || listed.source !== 'example';
}
function normalizeJob(j) {
  j.schema = 1;
  j.overrides = j.overrides && typeof j.overrides === 'object' ? j.overrides : {};
  j.tools = j.tools && typeof j.tools === 'object' ? j.tools : {};
  j.options = j.options && typeof j.options === 'object' ? j.options : {};
  if (!j.options.flatten) j.options.flatten = 'auto';
  if (!j.options.profile_mode) j.options.profile_mode = 'auto';
  if (!j.options.roundover) j.options.roundover = 'off';
  if (!j.options.count) j.options.count = 1;
  j.notes = j.notes || '';
  j.material = j.material || '';
  j.preset = j.preset || '';
  return j;
}
function jobPayload(job) {
  var j = job || state.job;
  // Pass every option through (keepouts etc.); only the form-edited ones are normalized here.
  var options = Object.assign({}, j.options, {
    flatten: j.options.flatten, profile_mode: j.options.profile_mode,
    roundover: j.options.roundover || 'off', count: parseInt(j.options.count, 10) || 1
  });
  return { schema: 1, name: j.name, shape: j.shape, preset: j.preset || '', overrides: j.overrides, material: j.material,
    tools: j.tools, options: options, notes: j.notes };
}
/* Every action that puts another job in place of the open one goes through here; the new look asks about unsaved changes. */
var replaceJob = function (action) { action(); };
function newJob() {
  var s = state.shapes[0] || null;
  var presets = s && s.presets ? Object.keys(s.presets) : [];
  state.job = normalizeJob({ name: '', shape: s ? s.name : '', preset: presets[0] || '', _saved: false });
  hideResults();
  fillEditor();
  renderJobList();
}
async function selectJob(name) {
  setErr($('#job-error'), '');
  try {
    var j = await api('GET', '/api/jobs/' + enc(name));
    j._saved = true;
    j._name = j.name;
    state.job = normalizeJob(j);
    hideResults();
    fillEditor();
    renderJobList();
  } catch (e) {
    setErr($('#jobs-error'), e.message);
  }
}
function hideResults() {
  $('#plan-panel').hidden = true;
  $('#gen-panel').hidden = true;
  $('#job-stale').hidden = $('#job-note').hidden = true;
  state.resultsFor = state.lastPlan = state.lastGen = state.failed = null;
  emit('results');
}
/* План и программы показываются только для тех параметров, по которым они сделаны. */
function resultsFor() {
  var p = jobPayload();
  delete p.name; delete p.notes;            // на программу не влияют
  return JSON.stringify(p);
}
function startResults() {
  $('#job-stale').hidden = true;
  state.failed = null;
  return state.resultsFor = resultsFor();
}
function checkResults() {
  if (state.resultsFor && state.job && state.resultsFor !== resultsFor()) dropResults();
  emit('edit');
}
function dropResults() {
  if (!state.resultsFor) return;
  hideResults();
  $('#job-stale').hidden = false;
  emit('results');
}
function dropSheet(force) {
  if ($('#sheet-gen-panel').hidden && !force) return;
  $('#sheet-gen-panel').hidden = true;
  $('#sheet-stale').hidden = false;
  state.lastSheet = null;
}
function libraryChanged() { dropResults(); dropSheet(); emit('sources'); }

function fillEditor() {
  var j = state.job;
  $('#job-editor').hidden = !j;
  $('#preview-card').hidden = !j;
  if (!j) return;
  $('#job-editor-title').textContent = j._saved ? t('jobs.editorTitleNamed', { name: j.name }) : t('jobs.new');
  $('#job-name').value = j.name || '';
  var sel = clear($('#job-shape'));
  state.shapes.forEach(function (s) { sel.appendChild(h('option', { value: s.name, text: s.name })); });
  if (j.shape && !findShape(j.shape)) sel.appendChild(h('option', { value: j.shape, text: t('jobs.notInCatalog', { name: j.shape }) }));
  if (!j.shape && state.shapes.length) j.shape = state.shapes[0].name;
  sel.value = j.shape || '';
  renderPresetOptions();
  renderMaterialOptions();
  renderOverrides();
  renderToolSelects();
  $('#job-flatten').value = j.options.flatten;
  $('#job-profile').value = j.options.profile_mode;
  $('#job-roundover').value = j.options.roundover || 'off';
  $('#job-count').value = j.options.count || 1;
  if ($('#job-count-hint')) $('#job-count-hint').textContent = t('jobs.countHint');
  $('#job-roughing').value = j.options.roughing || 'raster';
  $('#job-rest').value = j.options.rest === 'on' ? 'on' : 'off';
  $('#job-programs').value = j.options.programs || 'separate';
  $('#job-bridge').checked = j.options.keepout_profile === 'bridge';
  $('#job-notes').value = j.notes;
  renderEngrave();
  renderKeepouts();
  $('#job-delete').disabled = !jobDeletable(j);
  $('#job-confirm').hidden = true;
  $('#job-ask').hidden = true;
  schedulePreview();
}
/* --- надписи V-фрезой: options.engrave --- */
var ENGRAVE_FIELDS = [
  { k: 'text' }, { k: 'font' }, { k: 'size', num: true, min: 3 }, { k: 'angle', num: true },
  { k: 'x', num: true }, { k: 'y', num: true }, { k: 'depth', num: true, optional: true }
];
var ART_FIELDS = ENGRAVE_FIELDS.filter(function (f) { return f.num; });
function engraveField(item, f) {
  var value = item[f.k] === undefined ? (f.num && !f.optional ? 0 : '') : item[f.k];
  var input;
  if (f.k === 'text') { input = h('textarea', { rows: 1 }); input.value = value; }
  else if (f.num) input = h('input', { type: 'number', step: 'any', value: value });
  else input = h('input', { type: 'text', list: 'engrave-fonts', placeholder: 'Liberation Sans:style=Bold', value: value });
  if (f.min) input.min = f.min;
  input.addEventListener('input', function () {
    if (f.optional && !(parseFloat(input.value) > 0)) delete item[f.k];
    else if (f.num) item[f.k] = parseFloat(input.value) || 0;
    else if (f.k === 'font' && !input.value.trim()) delete item.font;
    else item[f.k] = input.value;
    schedulePreview();
  });
  return h('label', {}, [h('span', { text: t('engrave.' + f.k) }), input]);
}
function renderEngrave() {
  var j = state.job, items = j.options.engrave || [];
  var box = clear($('#job-engrave'));
  $('#job-artwork-status').textContent = '';
  items.forEach(function (item, i) {
    box.appendChild(h('div', { class: 'engrave-item' }, [
      item.file ? h('div', { class: 'engrave-file' }, [BoardcamThumbs.art(item.file), h('span', { text: item.file })]) : null,
      h('div', { class: 'grid2' }, (item.file ? ART_FIELDS : ENGRAVE_FIELDS).map(function (f) { return engraveField(item, f); })),
      inlayCheck(item),
      h('button', { type: 'button', class: 'btn small', text: t('engrave.remove'), onclick: function () {
        items.splice(i, 1);
        if (!items.length) delete j.options.engrave;
        renderEngrave();
        schedulePreview();
      } })
    ]));
  });
  if (items.some(function (e) { return e.inlay; })) box.appendChild(inlayOptions(j.options));
  else delete j.options.inlay;
}
function inlayCheck(item) {
  var cb = h('input', { type: 'checkbox', checked: !!item.inlay, onchange: function () {
    if (cb.checked) { item.inlay = true; if (!(item.depth > 0)) item.depth = 4; }
    else delete item.inlay;
    renderEngrave();
    schedulePreview();
  } });
  return h('label', { class: 'chk' }, [cb, t('engrave.inlay')]);
}
function inlayOptions(options) {
  var fields = [['glue', t('jobs.inlay.glue'), 0.5, 0, 3], ['saw', t('jobs.inlay.saw'), 2, 0.5, 10], ['thick', t('jobs.inlay.thick'), 10, 5, 60]];
  var o = options.inlay || {};
  return h('div', { class: 'engrave-item' }, [
    h('p', { class: 'hint', text: t('jobs.inlay.hint') }),
    h('div', { class: 'grid2' }, fields.map(function (f) {
      var input = h('input', { type: 'number', step: 'any', min: f[3], max: f[4], value: o[f[0]] === undefined ? f[2] : o[f[0]] });
      input.addEventListener('input', function () {
        var v = parseFloat(input.value);
        options.inlay = options.inlay || {};
        if (isFinite(v)) options.inlay[f[0]] = v; else delete options.inlay[f[0]];
        if (!Object.keys(options.inlay).length) delete options.inlay;
      });
      return h('label', {}, [h('span', { text: f[1] }), input]);
    }))
  ]);
}
function addEngrave() {
  var o = state.job.options;
  o.engrave = (o.engrave || []).concat({ text: 'Text', size: 20, x: 0, y: 0, angle: 0 });
  renderEngrave();
  schedulePreview();
}
async function addArtwork(file) {
  var status = $('#job-artwork-status');
  var job = state.job;
  status.textContent = t('import.working');
  try {
    var data = await new Promise(function (resolve, reject) {
      var r = new FileReader();
      r.onload = function () { resolve(r.result); };
      r.onerror = reject;
      r.readAsDataURL(file);
    });
    var res = await api('POST', '/api/artwork', { name: file.name, data: data });
    if (state.job !== job) { status.textContent = ''; return; }
    var size = Math.min(500, Math.max(3, Math.round(res.height * 10) / 10));
    job.options.engrave = (job.options.engrave || []).concat({ file: res.file, size: size, x: 0, y: 0, angle: 0 });
    renderEngrave();
    schedulePreview();
    status.textContent = [t('artwork.added', { file: res.file, w: res.width, h: res.height })]
      .concat(res.notes.map(function (n) { return t(n.code, n.params); })).join(' ');
  } catch (e) {
    status.textContent = e.message;
  }
}
function renderKeepouts() {
  var j = state.job;
  window.BoardcamKeepouts.renderEditor($('#job-keepouts'), j.options.keepouts || [], function (list) {
    if (list.length) j.options.keepouts = list; else delete j.options.keepouts;
    drawJobZones();
  });
}
/* Zone errors block Save/Plan/Generate: the server would refuse them anyway, but less clearly. */
function keepoutsInvalid() {
  var errs = window.BoardcamKeepouts.errors(state.job.options.keepouts || []);
  if (!errs.length) return false;
  setErr($('#job-error'), t('keepouts.fixFirst'));
  return true;
}
/* Speeds and feeds come from the material: without it the check would answer for some other wood. */
function noMaterial(show) {
  if (state.job.material || !state.library.materials.length) return false;
  if (show) {
    setErr($('#job-error'), t('jobs.needMaterial'));
    emit('material');
    $('#job-material').focus();
  }
  return true;
}
function renderPresetOptions() {
  var j = state.job, s = findShape(j.shape);
  var sel = clear($('#job-preset'));
  sel.appendChild(h('option', { value: '', text: t('jobs.noPreset') }));
  var names = s && s.presets ? Object.keys(s.presets) : [];
  names.forEach(function (n) { sel.appendChild(h('option', { value: n, text: n })); });
  if (j.preset && names.indexOf(j.preset) < 0) sel.appendChild(h('option', { value: j.preset, text: t('jobs.presetMissing', { name: j.preset }) }));
  sel.value = j.preset || '';
}
function renderMaterialOptions() {
  var j = state.job;
  var sel = clear($('#job-material'));
  sel.appendChild(h('option', { value: '', text: t('jobs.noMaterial') }));
  state.library.materials.forEach(function (m) {
    sel.appendChild(h('option', { value: m.id, text: (localized(m, 'title') || m.id) + (m.reference ? ' (' + t('common.reference') + ')' : '') }));
  });
  if (j.material && !findMaterial(j.material)) sel.appendChild(h('option', { value: j.material, text: t('jobs.materialMissing', { name: j.material }) }));
  sel.value = j.material || '';
  updateMaterialHint();
}
function updateMaterialHint() {
  var m = findMaterial(state.job.material);
  var parts = [];
  if (m) {
    if (localized(m, 'hint')) parts.push(localized(m, 'hint'));
    else if (localized(m, 'notes')) parts.push(localized(m, 'notes'));
    var tech = [];
    if (m.janka !== null && m.janka !== undefined) tech.push(t('library.jankaValue', { value: m.janka }));
    if (m.feed_scale !== undefined) tech.push(t('library.feedScale', { value: m.feed_scale }));
    if (m.rpm) tech.push(t('units.rpm', { value: m.rpm }));
    var dial = materialDial(m);
    if (dial !== undefined && dial !== null && dial !== '') tech.push(t('library.dialValue', { value: dial }));
    if (tech.length) parts.push(tech.join(', '));
  }
  $('#material-hint').textContent = parts.join(' · ');
}
function renderOverrides() {
  var j = state.job, s = findShape(j.shape);
  var tb = clear($('#job-overrides'));
  append(clear($('#job-shape-thumb')), j.shape ? BoardcamThumbs.shape(j.shape, j.preset) : null);
  if (!s) { tb.appendChild(h('tr', {}, h('td', { colspan: 4, class: 'muted', text: t('jobs.shapeNotFound') }))); return; }
  var preset = (j.preset && s.presets && s.presets[j.preset]) || {};
  (s.params || []).forEach(function (p) {
    var name = p.name;
    var presetVal = (name in preset) ? preset[name] : (p.default === undefined || p.default === null ? '' : String(p.default));
    var cur = j.overrides[name];
    var kind = paramKind(p);
    var input;
    if (kind.type === 'range') {
      input = h('input', { type: 'number', min: kind.min, max: kind.max, step: kind.step, value: cur === undefined ? '' : cur });
    } else if (kind.type === 'enum') {
      input = h('select', {}, [h('option', { value: '', text: t('jobs.overrideFromPreset') })].concat(kind.values.map(function (v) {
        return h('option', { value: v, text: v });
      })));
      if (cur !== undefined && kind.values.indexOf(String(cur)) >= 0) input.value = String(cur);
      else if (cur !== undefined) { input.appendChild(h('option', { value: String(cur), text: String(cur) + ' (?)' })); input.value = String(cur); }
    } else if (kind.type === 'number') {
      input = h('input', { type: 'number', step: 'any', value: cur === undefined ? '' : cur });
    } else {
      input = h('input', { type: 'text', value: cur === undefined ? '' : cur });
    }
    input.addEventListener(input.tagName === 'SELECT' ? 'change' : 'input', function () { setOverride(name, input.value, kind); });
    var clearBtn = h('button', { type: 'button', class: 'btn small', title: t('jobs.resetOverride'), text: '×', onclick: function () {
      input.value = ''; setOverride(name, '', kind);
    } });
    tb.appendChild(h('tr', { 'data-param': name }, [
      h('td', { text: paramLabel(j.shape, p), title: paramHint(j.shape, p) }),
      h('td', { class: 'preset-val', text: presetVal === '' ? '—' : presetVal }),
      h('td', {}, input),
      h('td', {}, clearBtn)
    ]));
  });
  if (!(s.params || []).length) tb.appendChild(h('tr', {}, h('td', { colspan: 4, class: 'muted', text: t('jobs.noParams') })));
  emit('params');
}
function setOverride(name, raw, kind) {
  var j = state.job;
  raw = String(raw).trim();
  if (raw === '') delete j.overrides[name];
  else if ((kind.type === 'range' || kind.type === 'number') && isFinite(Number(raw))) j.overrides[name] = Number(raw);
  else j.overrides[name] = raw;
  schedulePreview();
}
function renderToolSelects() {
  var j = state.job;
  var box = clear($('#job-tools'));
  ROLES.forEach(function (role) {
    var sel = h('select', {}, h('option', { value: '', text: t('common.auto') }));
    var cur = j.tools[role] || '';
    var found = false;
    state.library.tools.forEach(function (t) {
      if (!Array.isArray(t.roles) || t.roles.indexOf(role) < 0) return;
      if (t.id === cur) found = true;
      var label = (t.title || t.id) + (t.name ? ' — ' + t.name : '');
      sel.appendChild(h('option', { value: t.id, text: label }));
    });
    if (cur && !found) sel.appendChild(h('option', { value: cur, text: t('jobs.toolMissing', { name: cur }) }));
    sel.value = cur;
    sel.addEventListener('change', function () {
      if (sel.value) j.tools[role] = sel.value; else delete j.tools[role];
    });
    box.appendChild(h('label', {}, [role + ' — ' + roleLabel(role), sel]));
  });
}

/* --- превью: debounce 400 мс, не больше одного запроса одновременно ---
   The server SVG is inlined so keep-out zones can be drawn over it and
   dragged; zones are not sent to the server, the overlay draws them. */
var preview = { timer: null, loading: false, queued: false, lastUrl: '', svg: null, detach: null };
function previewUrl() {
  var j = state.job;
  if (!j || !j.shape) return '';
  var q = ['shape=' + enc(j.shape)];
  if (j.preset) q.push('preset=' + enc(j.preset));
  Object.keys(j.overrides).forEach(function (k) { q.push(enc(k) + '=' + enc(j.overrides[k])); });
  var texts = (j.options.engrave || []).filter(function (e) { return (e.file || (e.text && e.text.trim())) && e.size >= 3; });
  if (texts.length) q.push('engrave=' + enc(JSON.stringify(texts)));
  return '/api/preview.svg?' + q.join('&');
}
function schedulePreview() {
  checkResults();
  if (preview.timer) clearTimeout(preview.timer);
  preview.timer = setTimeout(requestPreview, 400);
}
function requestPreview() {
  preview.timer = null;
  var url = previewUrl();
  var box = $('#job-preview');
  if (!url) { box.innerHTML = ''; preview.svg = null; preview.lastUrl = ''; return; }
  if (preview.loading) { preview.queued = true; return; }
  if (url === preview.lastUrl) { drawJobZones(); return; }
  preview.loading = true;
  preview.lastUrl = url;
  $('#preview-spin').hidden = false;
  setErr($('#preview-error'), '');
  fetch(url, { headers: { 'Accept-Language': BoardcamI18n.getLang() } }).then(function (r) {
    if (!r.ok) throw new Error(String(r.status));
    return r.text();
  }).then(function (txt) {
    if (url !== preview.lastUrl) return previewDone(true);
    box.innerHTML = txt;
    preview.svg = box.querySelector('svg');
    if (preview.svg) {
      preview.svg.removeAttribute('width');
      preview.svg.removeAttribute('height');
    }
    preview.detach = null;
    showSizes(preview.svg);
    drawJobZones();
    previewDone(true);
  }, function () { previewDone(false); });
}
function previewDone(ok) {
  preview.loading = false;
  $('#preview-spin').hidden = true;
  if (!ok) { preview.lastUrl = ''; setErr($('#preview-error'), t('jobs.previewFailed', { url: previewUrl() })); }
  if (preview.queued) { preview.queued = false; requestPreview(); }
}
/* Part and blank size of the shape as OpenSCAD built it, whatever its parameters are. */
function showSizes(svg) {
  var text = [['jobs.partSize', 'data-part'], ['jobs.blankSize', 'data-blank']].map(function (r) {
    var v = ((svg && svg.getAttribute(r[1])) || '').split(' ').map(Number);
    return v.length === 3 && v.every(isFinite) ? t(r[0], { x: v[0], y: v[1], z: v[2] }) : '';
  }).filter(Boolean).join(' · ');
  $('#job-sizes').textContent = text;
  emit('preview');
}
/* Editable keep-out zones over the Jobs top view (machine coords, blank corner = X0Y0). */
function drawJobZones() {
  checkResults();
  var svg = preview.svg, j = state.job;
  if (preview.detach) { preview.detach(); preview.detach = null; }
  if (!svg) return;
  var old = svg.querySelector('g.rl-zones');
  if (old) old.parentNode.removeChild(old);
  if (!j) return;
  var k = parseFloat(svg.getAttribute('data-mm-k'));
  var x0 = parseFloat(svg.getAttribute('data-mm-x0')), y0 = parseFloat(svg.getAttribute('data-mm-y0'));
  if (!isFinite(k) || !isFinite(x0) || !isFinite(y0)) return;
  var NS = 'http://www.w3.org/2000/svg';
  if (!svg.querySelector('#job-ko-hatch')) {
    var defs = document.createElementNS(NS, 'defs');
    var pat = document.createElementNS(NS, 'pattern');
    [['id', 'job-ko-hatch'], ['width', 6], ['height', 6], ['patternUnits', 'userSpaceOnUse'],
     ['patternTransform', 'rotate(45)']].forEach(function (a) { pat.setAttribute(a[0], a[1]); });
    var ln = document.createElementNS(NS, 'line');
    [['x1', 0], ['y1', 0], ['x2', 0], ['y2', 6], ['stroke', '#ff9500'], ['stroke-width', 2]]
      .forEach(function (a) { ln.setAttribute(a[0], a[1]); });
    pat.appendChild(ln); defs.appendChild(pat); svg.appendChild(defs);
  }
  var g = document.createElementNS(NS, 'g');
  g.setAttribute('class', 'rl-zones');
  svg.appendChild(g);
  preview.detach = window.BoardcamReliefLayout.zoneLayer(svg, g, {
    zones: j.options.keepouts || [], k: k, x0: x0, y0: y0, unit: 12,
    hatch: 'url(#job-ko-hatch)',
    onZone: function (i, z) {
      var list = (j.options.keepouts || []).slice();
      list[i] = z;
      j.options.keepouts = list;
      renderKeepouts();
      drawJobZones();
    },
    onDraw: function (box) {
      j.options.keepouts = window.BoardcamKeepouts.addDrawn(j.options.keepouts, box);
      renderKeepouts();
      drawJobZones();
    }
  });
}

/* --- кнопки задания --- */
function jobBusy(on, statusNode) {
  ['#job-save', '#job-delete', '#job-plan', '#job-generate'].forEach(function (s) { $(s).disabled = on; });
  if (!on && state.job) $('#job-delete').disabled = !jobDeletable(state.job);
  var st = clear($('#job-status'));
  if (statusNode) st.appendChild(statusNode);
  state.busy = on;
  emit('busy');
}
/* Spaces are typed without thinking, in the name of a file and a folder they become "_". */
function jobName(value) { return value.normalize('NFC').trim().replace(/\s+/g, '_'); }
function readJobFromForm() {
  var j = state.job;
  j.name = jobName($('#job-name').value);
  j.notes = $('#job-notes').value;
  j.options.flatten = $('#job-flatten').value;
  j.options.profile_mode = $('#job-profile').value;
  j.options.roundover = $('#job-roundover').value;
  var count = parseInt($('#job-count').value, 10);
  j.options.count = (count > 0 ? Math.min(count, 99) : 1);
}
/* replace === true - the user has agreed to replace the other job of this name. */
async function saveJob(replace) {
  var j = state.job; if (!j) return;
  readJobFromForm();
  var errNode = $('#job-error'); setErr(errNode, '');
  $('#job-ask').hidden = true;
  if (!JOB_RE.test(j.name)) {
    setErr(errNode, t(j.name ? 'jobs.badName' : 'jobs.needName'));
    emit('name');
    $('#job-name').focus();
    return;
  }
  var other = j.name !== j._name && state.jobs.filter(function (x) { return x.name === j.name; })[0];
  if (other && replace !== true) {
    ask($('#job-ask'), t(other.source === 'example' ? 'jobs.confirmHide' : 'jobs.confirmReplace', { name: j.name }), t('common.save'), function () { saveJob(true); });
    return;
  }
  if (!j.shape) { setErr(errNode, t('jobs.noShape')); return; }
  if (keepoutsInvalid()) return;
  jobBusy(true, spinner(t('common.saving')));
  var saved = false;
  try {
    var r = await api('POST', '/api/jobs', jobPayload());
    if (r && r.ok === false) throw new Error((r.errors || []).join('; ') || t('common.serverRefused'));
    j.name = (r && r.name) || j.name;
    j._saved = true;
    j._name = j.name;
    saved = true;
    emit('saved');
    dropSheet();
    await loadJobs();
    fillEditor();
  } catch (e) {
    setErr(errNode, e.message);
  } finally {
    jobBusy(false, null);
  }
  if (saved) $('#job-status').textContent = t('common.saved');
}
function askDeleteJob() {
  var j = state.job; if (!j || !j._saved) return;
  var box = clear($('#job-confirm'));
  box.hidden = false;
  box.appendChild(document.createTextNode(t('jobs.confirmDelete', { name: j.name })));
  box.appendChild(h('button', { type: 'button', class: 'btn small danger', text: t('common.yes'), onclick: deleteJob }));
  box.appendChild(h('button', { type: 'button', class: 'btn small', text: t('common.no'), onclick: function () { box.hidden = true; } }));
}
async function deleteJob() {
  var j = state.job;
  $('#job-confirm').hidden = true;
  jobBusy(true, spinner(t('common.deleting')));
  try {
    var r = await api('DELETE', '/api/jobs/' + enc(j.name));
    if (r && r.ok === false) throw new Error((r.errors || []).join('; ') || t('common.serverRefused'));
    state.job = null;
    hideResults();
    dropSheet();
    fillEditor();
    await loadJobs();
  } catch (e) {
    setErr($('#job-error'), e.message);
  } finally {
    jobBusy(false, null);
  }
}
async function planJob() {
  var j = state.job; if (!j) return;
  readJobFromForm();
  setErr($('#job-error'), '');
  if (keepoutsInvalid() || noMaterial(true)) return;
  var key = startResults();
  var panel = $('#plan-panel'), body = clear($('#plan-body'));
  panel.hidden = false;
  body.appendChild(spinner(t('plan.calculating')));
  jobBusy(true, spinner(t('plan.working')));
  try {
    var res = await api('POST', '/api/plan', jobPayload());
    if (state.resultsFor !== key) return;       // пока считали, задание изменили
    state.lastPlan = res;
    renderPlan(res);
    emit('results');
  } catch (e) {
    clear(body).appendChild(h('div', { class: 'errline', text: e.message }));
    if (state.resultsFor === key) state.failed = e.message;
  } finally {
    jobBusy(false, null);
  }
}
function renderDesign(body, d) {
  if (!d) return;
  var head = [];
  if (d.shape) head.push(d.variant ? t('design.shapeVariant', { shape: d.shape, variant: d.variant }) : t('design.shape', { shape: d.shape }));
  if (d.blank) {
    var o = d.blank.origin;
    var bp = { x: num(d.blank.size_x), y: num(d.blank.size_y), z: num(d.blank.thick) };
    if (o !== undefined) {
      var origin = (o === 'corner') ? t('origin.corner') : (o === 'center') ? t('origin.center') : ((typeof o === 'object') ? JSON.stringify(o) : o);
      head.push(t('design.blankZero', { x: bp.x, y: bp.y, z: bp.z, origin: origin }));
    } else {
      head.push(t('design.blank', bp));
    }
  } else if (d.thick !== undefined) head.push(t('design.thickness', { value: num(d.thick) }));
  if (head.length) body.appendChild(h('div', { class: 'kv', text: head.join(' · ') }));
  if (d.blank) body.appendChild(h('div', { class: 'kv', text: t('design.machineCoords', { sx: num(d.blank.size_x), sy: num(d.blank.size_y) }) }));
  if (Array.isArray(d.pockets) && d.pockets.length) {
    body.appendChild(h('h3', { text: t('design.pockets') }));
    body.appendChild(h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' }, [
      h('thead', {}, h('tr', {}, [h('th', { text: 'id' }), h('th', { text: t('design.area') }), h('th', { text: t('design.depth') }), h('th', { text: t('design.floorR') }), h('th', { text: t('design.parts') })])),
      h('tbody', {}, d.pockets.map(function (p) {
        return h('tr', {}, [h('td', { text: fmt(p.id) }), h('td', { text: num(p.area_cm2, 1) }), h('td', { text: num(p.depth) }),
          h('td', { text: num(p.floor_fillet_r) }), h('td', { text: Array.isArray(p.parts) ? String(p.parts.length) : fmt(p.parts) })]);
      }))
    ])));
  }
  if (Array.isArray(d.messages) && d.messages.length) {
    body.appendChild(h('h3', { text: t('design.messages') }));
    d.messages.forEach(function (m) { body.appendChild(msgLine(m)); });
  }
}
function renderPlan(res) {
  var body = clear($('#plan-body'));
  var p = res.plan || {};
  if ($('#job-count-hint')) {
    $('#job-count-hint').textContent = (p.layout && p.layout.max)
      ? t('jobs.countMax', { max: p.layout.max, gap: p.layout.gap })
      : t('jobs.countHint');
  }
  if (p.ok) {
    body.appendChild(h('div', { class: 'okline', text: (p.material && p.material.title) ? t('plan.readyMaterial', { material: p.material.title }) : t('plan.ready') }));
    var tools = p.tools || {}, reasons = p.reasons || {};
    var roles = Object.keys(tools);
    if (roles.length) {
      body.appendChild(h('h3', { text: t('plan.tools') }));
      body.appendChild(h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl' }, [
        h('thead', {}, h('tr', {}, [h('th', { text: t('plan.role') }), h('th', { text: t('plan.tool') }), h('th', { text: t('plan.reason') })])),
        h('tbody', {}, roles.map(function (role) {
          var tool = tools[role] || {};
          return h('tr', {}, [
            h('td', { text: role + ' — ' + roleLabel(role) }),
            h('td', {}, [tool.color ? h('span', { class: 'swatch', style: 'background:' + tool.color }) : null, (tool.title || tool.id || '—') + (tool.name ? ' (' + tool.name + ')' : '')]),
            h('td', { class: 'muted', style: 'white-space:normal', text: reasons[role] || '' })
          ]);
        }))
      ])));
    }
    if (Array.isArray(p.ops) && p.ops.length) {
      body.appendChild(h('h3', { text: t('plan.operations') }));
      body.appendChild(h('ul', { class: 'files' }, p.ops.map(function (o) {
        return h('li', {}, [h('span', { class: 'mono', text: o.filename || '' }), o.title ? ' — ' + o.title : '', o.role ? h('span', { class: 'muted', text: ' [' + o.role + ']' }) : null]);
      })));
    }
    (p.notes || []).forEach(function (n) { body.appendChild(msgLine(Object.assign({ level: 'note' }, n))); });
  } else {
    body.appendChild(h('div', { class: 'banner bad', text: t('plan.notReady') }));
    (p.refusals || []).forEach(function (r) { body.appendChild(msgLine(Object.assign({}, r, { level: 'error' }))); });
    (p.notes || []).forEach(function (n) { body.appendChild(msgLine(Object.assign({ level: 'note' }, n))); });
  }
  var koBox = h('div', {});
  body.appendChild(koBox);
  window.BoardcamKeepouts.renderStatus(koBox, p.keepouts);
  renderDesign(body, res.design);
}
async function generateJob() {
  var j = state.job; if (!j) return;
  readJobFromForm();
  setErr($('#job-error'), '');
  if (keepoutsInvalid() || noMaterial(true)) return;
  var key = startResults();
  var panel = $('#gen-panel'), body = clear($('#gen-body'));
  panel.hidden = false;
  var t0 = Date.now();
  var counter = h('span', { text: t('units.sec', { value: 0 }) });
  body.appendChild(h('div', { class: 'status' }, [h('span', { class: 'spin' }), t('generate.inProgress') + ' ', counter]));
  var timer = setInterval(function () { counter.textContent = t('units.sec', { value: Math.round((Date.now() - t0) / 1000) }); }, 500);
  jobBusy(true, spinner(t('generate.working')));
  try {
    var res;
    try {
      res = await api('POST', '/api/generate', jobPayload());
    } catch (e) {
      if (e.data && (e.data.refused || e.data.verdict !== undefined)) res = e.data; else throw e;
    }
    if (state.resultsFor !== key) return;       // пока считали, задание изменили
    var secs = Math.round((Date.now() - t0) / 1000);
    state.lastGen = { res: res, seconds: secs };
    renderGenerate(res, secs);
    emit('results');
  } catch (e) {
    clear(body).appendChild(h('div', { class: 'errline', text: e.message }));
    if (state.resultsFor === key) state.failed = e.message;
  } finally {
    clearInterval(timer);
    jobBusy(false, null);
  }
}
function renderGenerate(res, seconds, target) {
  var body = clear(target || $('#gen-body'));
  if (res.refused) {
    body.appendChild(h('div', { class: 'banner bad', text: t('generate.refused') }));
    ((res.plan && res.plan.refusals) || []).forEach(function (r) { body.appendChild(msgLine(Object.assign({}, r, { level: 'error' }))); });
    if (Array.isArray(res.design_messages) && res.design_messages.length) {
      body.appendChild(h('h3', { text: t('design.messages') }));
      res.design_messages.forEach(function (m) { body.appendChild(msgLine(m)); });
    }
    return;
  }
  if (res.ok) body.appendChild(h('div', { class: 'banner ok', text: verdictLabel(res.verdict) || t('report.verdict.ok') }));
  else body.appendChild(h('div', { class: 'banner bad', text: t('common.doNotRun') + '\n' + verdictLabel(res.verdict) }));
  var meta = [];
  if (res.run && res.run.stamp) meta.push(t('generate.runStamp', { stamp: res.run.stamp }));
  if (seconds !== undefined) meta.push(t('units.sec', { value: seconds }));
  if (meta.length) body.appendChild(h('div', { class: 'muted', text: meta.join(' · ') }));
  if (Array.isArray(res.files) && res.files.length) {
    body.appendChild(h('h3', { text: t('generate.files') }));
    body.appendChild(h('ul', { class: 'files' }, res.files.map(function (f) {
      return h('li', {}, [h('a', { href: f.url, download: f.name, text: f.name }), ' ', h('span', { class: 'muted', text: [kb(f.size), minutes(f.minutes)].filter(Boolean).join(', ') })]);
    })));
  }
  if (res.run && res.run.url) {
    body.appendChild(h('div', { class: 'kv' }, [
      h('a', { href: res.run.url + 'run.zip', text: 'run.zip' }), ' · ',
      h('a', { href: res.run.url + 'job_sheet.md', target: '_blank', text: 'job_sheet.md' }), ' · ',
      h('a', { href: res.run.url + 'report.txt', target: '_blank', text: 'report.txt' })
    ]));
  }
  if (res.report) body.appendChild(h('pre', { class: 'report', text: res.report }));
  if (res.plan && res.plan.refusals && res.plan.refusals.length) {
    res.plan.refusals.forEach(function (r) { body.appendChild(msgLine(Object.assign({}, r, { level: 'error' }))); });
  }
}

function initJobs() {
  $('#job-new').addEventListener('click', function () { replaceJob(newJob); });
  $('#job-name').addEventListener('input', function () { state.job.name = jobName(this.value); });
  $('#job-shape').addEventListener('change', function () {
    var j = state.job, s = findShape(this.value);
    j.shape = this.value;
    var presets = s && s.presets ? Object.keys(s.presets) : [];
    j.preset = presets[0] || '';
    j.overrides = {};
    renderPresetOptions(); renderOverrides(); schedulePreview();
  });
  $('#job-preset').addEventListener('change', function () { state.job.preset = this.value; renderOverrides(); schedulePreview(); });
  $('#job-material').addEventListener('change', function () { state.job.material = this.value; setErr($('#job-error'), ''); updateMaterialHint(); });
  $('#job-flatten').addEventListener('change', function () { state.job.options.flatten = this.value; });
  $('#job-profile').addEventListener('change', function () { state.job.options.profile_mode = this.value; });
  $('#job-roundover').addEventListener('change', function () { state.job.options.roundover = this.value; });
  $('#job-count').addEventListener('change', function () {
    var n = parseInt(this.value, 10);
    state.job.options.count = (n > 0 ? Math.min(n, 99) : 1);
    this.value = state.job.options.count;
  });
  $('#job-rest').addEventListener('change', function () {
    if (this.value === 'on') state.job.options.rest = 'on';
    else delete state.job.options.rest;
  });
  $('#job-roughing').addEventListener('change', function () {
    if (this.value === 'adaptive') state.job.options.roughing = 'adaptive';
    else delete state.job.options.roughing;
  });
  $('#job-programs').addEventListener('change', function () {
    if (this.value === 'single') state.job.options.programs = 'single';
    else delete state.job.options.programs;
  });
  $('#job-engrave-add').addEventListener('click', addEngrave);
  $('#job-artwork-add').addEventListener('click', function () { $('#job-artwork-file').click(); });
  $('#job-artwork-file').addEventListener('change', function () {
    if (this.files[0]) addArtwork(this.files[0]);
    this.value = '';
  });
  $('#job-bridge').addEventListener('change', function () {
    if (this.checked) state.job.options.keepout_profile = 'bridge';
    else delete state.job.options.keepout_profile;
  });
  $('#job-notes').addEventListener('input', function () { state.job.notes = this.value; });
  $('#job-save').addEventListener('click', saveJob);
  $('#job-delete').addEventListener('click', askDeleteJob);
  $('#job-plan').addEventListener('click', planJob);
  $('#job-generate').addEventListener('click', generateJob);
  ['input', 'change'].forEach(function (e) { $('#tab-jobs').addEventListener(e, checkResults); });    // после обработчика поля; вкладка, а не редактор: новый вид раскладывает поля по шагам
}

/* ================= БИБЛИОТЕКА ================= */
var TOOL_FIELDS = [
  { k: 'id', l: 'id', raw: true, t: 'text' },
  { k: 'title', l: 'common.title', t: 'text' },
  { k: 'name', l: 'library.field.shortName', t: 'text' },
  { k: 'type', l: 'common.type', t: 'select', opts: TOOL_TYPES },
  { k: 'dia', l: 'library.field.dia', t: 'number', step: 0.001 },
  { k: 'corner_r', l: 'library.field.cornerR', t: 'number', step: 0.001 },
  { k: 'loc', l: 'library.field.loc', t: 'number', step: 0.1 },
  { k: 'shank', l: 'library.field.shank', t: 'number', step: 0.001 },
  { k: 'angle', l: 'library.field.angle', t: 'number', step: 0.1, opt: true },
  { k: 'flutes', l: 'library.field.flutes', t: 'number', step: 1, opt: true },
  { k: 'oal', l: 'library.field.oal', t: 'number', step: 0.1, opt: true },
  { k: 'rpm', l: 'library.field.rpm', t: 'number', step: 1 },
  { k: 'rpm_max', l: 'library.field.rpmMax', t: 'number', step: 1 },
  { k: 'feed', l: 'library.field.feed', t: 'number', step: 1 },
  { k: 'plunge', l: 'library.field.plunge', t: 'number', step: 1 },
  { k: 'ramp', l: 'library.field.ramp', t: 'number', step: 1 },
  { k: 'feed_contour', l: 'library.field.feedContour', t: 'number', step: 1, opt: true },
  { k: 'stepover', l: 'library.field.stepover', t: 'number', step: 0.01 },
  { k: 'doc', l: 'library.field.doc', t: 'number', step: 0.1 },
  { k: 'roles', l: 'library.roles', t: 'checks', opts: ROLES, span: true },
  { k: 'num', l: 'library.field.num', t: 'number', step: 1 },
  { k: 'color', l: 'library.field.color', t: 'color' },
  { k: 'notes', l: 'common.notes', t: 'textarea', span: true },
  { k: 'hint', l: 'library.field.hint', t: 'textarea', span: true }
];
var MATERIAL_FIELDS = [
  { k: 'id', l: 'id', raw: true, t: 'text' },
  { k: 'title', l: 'common.title', t: 'text' },
  { k: 'title_en', l: 'library.field.titleEn', t: 'text' },
  { k: 'janka', l: 'library.field.janka', t: 'number', step: 1, nullable: true },
  { k: 'feed_scale', l: 'library.field.feedScale', t: 'number', step: 0.01 },
  { k: 'rpm', l: 'library.field.rpm', t: 'number', step: 1 },
  { k: 'dial', l: 'library.field.dial', t: 'numtext' },
  { k: 'reference', l: 'library.field.reference', t: 'bool' },
  { k: 'notes', l: 'common.notes', t: 'textarea', span: true },
  { k: 'notes_en', l: 'library.field.notesEn', t: 'textarea', span: true },
  { k: 'hint', l: 'library.field.hint', t: 'textarea', span: true },
  { k: 'hint_en', l: 'library.field.hintEn', t: 'textarea', span: true }
];
var CLAMP_FIELDS = [
  { k: 'id', l: 'id', raw: true, t: 'text' },
  { k: 'title', l: 'common.title', t: 'text' },
  { k: 'title_en', l: 'library.field.titleEn', t: 'text' },
  { k: 'kind', l: 'keepouts.col.kind', t: 'select', opts: ['rect', 'circle'] },
  { k: 'size_x', l: 'library.field.sizeX', t: 'number', step: 0.1, opt: true },
  { k: 'size_y', l: 'library.field.sizeY', t: 'number', step: 0.1, opt: true },
  { k: 'r', l: 'library.field.clampR', t: 'number', step: 0.1, opt: true },
  { k: 'z', l: 'library.field.clampZ', t: 'number', step: 0.1 },
  { k: 'measured', l: 'library.field.measured', t: 'bool' }
];
// clamps.json keeps the rectangle as size: [x, y], the form edits two numbers.
function clampToForm(rec) {
  return Object.assign({}, rec, rec.size ? { size_x: rec.size[0], size_y: rec.size[1] } : {});
}
function clampFromForm(data) {
  var out = Object.assign({}, data);
  delete out.size_x; delete out.size_y; delete out.size; delete out.r;
  if (data.kind === 'circle') out.r = data.r;
  else out.size = [data.size_x, data.size_y];
  if (!out.title_en) delete out.title_en;
  return out;
}

function buildForm(fields, rec) {
  var inputs = {};
  var grid = h('div', { class: 'form-grid' });
  fields.forEach(function (f) {
    var v = rec ? rec[f.k] : undefined, ctl;
    var str = (v === null || v === undefined) ? '' : String(v);
    switch (f.t) {
      case 'number': ctl = h('input', { type: 'number', step: f.step || 'any', value: str }); break;
      case 'select':
        ctl = h('select', {}, f.opts.map(function (o) { return h('option', { value: o, text: o }); }));
        if (str && f.opts.indexOf(str) < 0) ctl.appendChild(h('option', { value: str, text: str + ' (?)' }));
        ctl.value = str || f.opts[0];
        break;
      case 'checks':
        ctl = h('div', { class: 'checks' }, f.opts.map(function (o) {
          return h('label', { class: 'chk' }, [h('input', { type: 'checkbox', value: o, checked: Array.isArray(v) && v.indexOf(o) >= 0 }), o]);
        }));
        break;
      case 'bool': ctl = h('input', { type: 'checkbox', checked: !!v }); break;
      case 'textarea': ctl = h('textarea', { rows: 2, value: str }); break;
      case 'color': {
        var sw = h('span', { class: 'swatch', style: 'background:' + (str || 'transparent') });
        var inp = h('input', { type: 'text', value: str, placeholder: '#c08040', oninput: function () { sw.style.background = inp.value || 'transparent'; } });
        ctl = h('span', { class: 'color-wrap' }, [sw, inp]);
        ctl._input = inp;
        break;
      }
      default: ctl = h('input', { type: 'text', value: str });
    }
    inputs[f.k] = ctl;
    grid.appendChild(h('label', { class: f.span ? 'span2' : '' }, [h('span', { class: 'lbl', text: f.raw ? f.l : t(f.l) }), ctl]));
  });
  function read() {
    var out = {};
    fields.forEach(function (f) {
      var c = inputs[f.k], s;
      switch (f.t) {
        case 'number':
          s = c.value.trim();
          if (s === '') { if (f.nullable) out[f.k] = null; else if (!f.opt) out[f.k] = null; }
          else out[f.k] = Number(s);
          break;
        case 'checks': out[f.k] = $all('input', c).filter(function (i) { return i.checked; }).map(function (i) { return i.value; }); break;
        case 'bool': out[f.k] = c.checked; break;
        case 'color': out[f.k] = c._input.value.trim(); break;
        case 'numtext': s = c.value.trim(); out[f.k] = (s !== '' && isFinite(Number(s))) ? Number(s) : s; break;
        default: out[f.k] = c.value.trim();
      }
    });
    return out;
  }
  return { el: grid, read: read };
}

/* Секция библиотеки: kind = 'tools' | 'materials' */
var LIB = {
  tools: { fields: TOOL_FIELDS, formId: '#tool-form', bodyId: '#tools-body', nounKey: 'library.tool.noun', titleKey: 'library.tool.title', endpoint: '/api/library/tools', editing: null },
  materials: { fields: MATERIAL_FIELDS, formId: '#material-form', bodyId: '#materials-body', nounKey: 'library.material.noun', titleKey: 'library.material.title', endpoint: '/api/library/materials', editing: null },
  clamps: { fields: CLAMP_FIELDS, formId: '#clamp-form', bodyId: '#clamps-body', nounKey: 'library.clamp.noun', titleKey: 'library.clamp.title', endpoint: '/api/library/clamps', editing: null, toForm: clampToForm, fromForm: clampFromForm }
};
function renderLibrary() {
  var tb = clear($('#tools-body'));
  state.library.tools.forEach(function (t) {
    tb.appendChild(h('tr', { class: 'click' + (LIB.tools.editing === t.id ? ' sel' : ''), onclick: function () { openLibForm('tools', t); } }, [
      h('td', {}, BoardcamThumbs.bit(t)),
      h('td', {}, [h('span', { class: 'swatch', style: 'background:' + (t.color || 'transparent') }), t.id]),
      h('td', { text: fmt(t.title) }), h('td', { text: fmt(t.type) }), h('td', { text: num(t.dia) }), h('td', { text: num(t.corner_r) }),
      h('td', { text: num(t.loc) }), h('td', { text: Array.isArray(t.roles) ? t.roles.join(', ') : '' }), h('td', { text: num(t.rpm) }), h('td', { text: num(t.feed) })
    ]));
  });
  if (!state.library.tools.length) tb.appendChild(h('tr', {}, h('td', { colspan: 10, class: 'muted', text: t('library.noTools') })));
  var mb = clear($('#materials-body'));
  state.library.materials.forEach(function (m) {
    mb.appendChild(h('tr', { class: 'click' + (LIB.materials.editing === m.id ? ' sel' : ''), onclick: function () { openLibForm('materials', m); } }, [
      h('td', { text: m.id }), h('td', { text: fmt(localized(m, 'title')) }), h('td', { text: num(m.janka) }), h('td', { text: num(m.feed_scale) }),
      h('td', { text: num(m.rpm) }), h('td', { text: fmt(materialDial(m)) }),
      h('td', {}, h('input', { type: 'checkbox', checked: !!m.reference, disabled: true }))
    ]));
  });
  if (!state.library.materials.length) mb.appendChild(h('tr', {}, h('td', { colspan: 7, class: 'muted', text: t('library.noMaterials') })));
  var cb = clear($('#clamps-body'));
  state.library.clamps.forEach(function (c) {
    cb.appendChild(h('tr', { class: 'click' + (LIB.clamps.editing === c.id ? ' sel' : ''), onclick: function () { openLibForm('clamps', c); } }, [
      h('td', {}, BoardcamThumbs.clamp(c, state.library.clamps)),
      h('td', { text: c.id }), h('td', { text: fmt(localized(c, 'title')) }), h('td', { text: t('keepouts.kind.' + c.kind) }),
      h('td', { text: c.kind === 'circle' ? 'R' + num(c.r) : num(c.size[0]) + ' × ' + num(c.size[1]) }), h('td', { text: num(c.z) }),
      h('td', {}, h('input', { type: 'checkbox', checked: !!c.measured, disabled: true }))
    ]));
  });
  if (!state.library.clamps.length) cb.appendChild(h('tr', {}, h('td', { colspan: 7, class: 'muted', text: t('library.noClamps') })));
  window.BoardcamKeepouts.setPresets(state.library.clamps.map(function (c) { return Object.assign({ label: localized(c, 'title') }, c); }));
  var ta = $('#machine-json');
  if (document.activeElement !== ta) ta.value = JSON.stringify(state.library.machine, null, 2);
  var routers = state.library.machine.routers || [];
  var sel = clear($('#machine-router'));
  routers.forEach(function (r) { sel.appendChild(h('option', { value: r.id, text: r.name })); });
  sel.value = state.library.machine.router || '';
  sel.disabled = !routers.length;
}
// Writes the chosen router into the JSON text, so other unsaved edits are kept.
async function selectRouter() {
  var ta = $('#machine-json'), obj = null;
  try { obj = JSON.parse(ta.value); } catch (e) { /* saveMachine reports it */ }
  if (obj && typeof obj === 'object' && !Array.isArray(obj)) {
    obj.router = $('#machine-router').value;
    ta.value = JSON.stringify(obj, null, 2);
  }
  await saveMachine();
  if (!$('#machine-error').hidden) $('#machine-router').value = state.library.machine.router || '';
}
function openLibForm(kind, rec) {
  var L = LIB[kind];
  L.editing = rec ? rec.id : null;
  var box = clear($(L.formId));
  box.hidden = false;
  var form = buildForm(L.fields, rec && L.toForm ? L.toForm(rec) : rec);
  var errNode = h('div', { class: 'errline', hidden: true });
  var confirmBox = h('div', { class: 'confirm', hidden: true });
  var status = h('span', { class: 'status' });
  box.appendChild(h('h3', { text: rec ? t(L.titleKey) + ' ' + rec.id : t('library.new') }));
  box.appendChild(form.el);
  var btnSave = h('button', { type: 'button', class: 'btn primary', text: t('common.save') });
  var btnDel = h('button', { type: 'button', class: 'btn danger', text: t('common.delete'), disabled: !rec });
  var btnClose = h('button', { type: 'button', class: 'btn', text: t('common.close') });
  box.appendChild(h('div', { class: 'btns' }, [btnSave, btnDel, btnClose, status]));
  box.appendChild(confirmBox);
  box.appendChild(errNode);
  function busy(on, text) { btnSave.disabled = on; btnDel.disabled = on || !rec; btnClose.disabled = on; clear(status); if (text) status.appendChild(spinner(text)); }
  btnSave.addEventListener('click', async function () {
    setErr(errNode, '');
    var data = Object.assign({}, rec || {}, form.read());
    if (L.fromForm) data = L.fromForm(data);
    if (!data.id) { setErr(errNode, t('library.needId')); return; }
    busy(true, t('common.saving'));
    try {
      var r = await api('POST', L.endpoint, data);
      if (!r || r.ok === false) throw new Error(errorText(r) || t('common.serverRefused'));
      L.editing = data.id;
      libraryChanged();
      await loadLibrary();
      var fresh = state.library[kind].filter(function (r) { return r.id === data.id; })[0];
      openLibForm(kind, fresh || data);
    } catch (e) {
      setErr(errNode, e.message);
      busy(false);
    }
  });
  btnDel.addEventListener('click', function () {
    clear(confirmBox); confirmBox.hidden = false;
    confirmBox.appendChild(document.createTextNode(t('library.confirmDelete', { noun: t(L.nounKey), id: rec.id })));
    confirmBox.appendChild(h('button', { type: 'button', class: 'btn small danger', text: t('common.yes'), onclick: async function () {
      confirmBox.hidden = true; setErr(errNode, ''); busy(true, t('common.deleting'));
      try {
        var r = await api('DELETE', L.endpoint + '/' + enc(rec.id));
        if (!r || r.ok === false) throw new Error(errorText(r) || t('common.serverRefused'));
        L.editing = null;
        box.hidden = true;
        libraryChanged();
        await loadLibrary();
      } catch (e) {
        setErr(errNode, e.message);
        busy(false);
      }
    } }));
    confirmBox.appendChild(h('button', { type: 'button', class: 'btn small', text: t('common.no'), onclick: function () { confirmBox.hidden = true; } }));
  });
  btnClose.addEventListener('click', function () { L.editing = null; box.hidden = true; renderLibrary(); });
  renderLibrary();
  reveal(box);
  var first = $('input, select', box);
  if (first) first.focus({ preventScroll: true });
}
async function saveMachine() {
  var errNode = $('#machine-error'), status = clear($('#machine-status'));
  setErr(errNode, '');
  var obj;
  try { obj = JSON.parse($('#machine-json').value); } catch (e) { setErr(errNode, t('machine.jsonError', { msg: e.message })); return; }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) { setErr(errNode, t('machine.expectObject')); return; }
  $('#machine-save').disabled = true;
  status.appendChild(spinner(t('common.saving')));
  try {
    var r = await api('POST', '/api/library/machine', obj);
    if (!r || r.ok === false) throw new Error(errorText(r) || t('common.serverRefused'));
    libraryChanged();
    await loadLibrary();
    clear(status).textContent = t('common.saved');
  } catch (e) {
    setErr(errNode, e.message);
    clear(status);
  } finally {
    $('#machine-save').disabled = false;
  }
}
function initLibrary() {
  $('#tool-add').addEventListener('click', function () { openLibForm('tools', null); });
  $('#clamp-add').addEventListener('click', function () { openLibForm('clamps', null); });
  $('#material-add').addEventListener('click', function () { openLibForm('materials', null); });
  $('#machine-save').addEventListener('click', saveMachine);
  $('#machine-router').addEventListener('change', selectRouter);
}

/* ================= ПРОГОНЫ ================= */
async function loadRuns() {
  try {
    state.runs = await api('GET', '/api/runs') || [];
    setErr($('#runs-error'), '');
  } catch (e) {
    setErr($('#runs-error'), t('errors.load.runs', { msg: e.message }));
  }
  renderRuns();
}
/* What was made: relief and surfacing are runs without a job, they have a kind, named as their tab. */
function runWhat(r) { return r.kind ? t('nav.' + r.kind) : [r.shape, r.preset].filter(Boolean).join(' / '); }
function runWhen(stamp) {
  var m = /^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)/.exec(stamp);
  return m ? new Intl.DateTimeFormat(BoardcamI18n.getLang(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5])) : stamp;
}
/* Machine time of all the programs, not the time it took to calculate them. */
function runMinutes(r) {
  return Array.isArray(r.files) && r.files.length ? minutes(Math.round(r.files.reduce(function (sum, f) { return sum + (f.minutes || 0); }, 0))) : '';
}
function renderRuns() {
  var tb = clear($('#runs-body'));
  $('#runs-confirm').hidden = true;
  if (!state.runs.length) {
    $('#runs-all').checked = false;
    tb.appendChild(h('tr', {}, h('td', { colspan: 7, class: 'muted', text: t('runs.empty') })));
    updateRunsDeleteBtn();
    return;
  }
  state.runs.forEach(function (r) {
    var key = r.job + '/' + r.stamp;
    var cb = h('input', { type: 'checkbox', checked: !!state.runsSel[key] });
    cb.addEventListener('change', function () {
      if (cb.checked) state.runsSel[key] = r; else delete state.runsSel[key];
      updateRunsDeleteBtn();
    });
    tb.appendChild(h('tr', { class: 'click', onclick: function (e) { if (e.target && e.target.tagName === 'INPUT') return; openRun(r); } }, [
      h('td', { onclick: function (e) { e.stopPropagation(); } }, cb),
      h('td', {}, BoardcamThumbs.run(r)),
      h('td', { class: 'wrap', text: r.job }), h('td', { text: runWhen(r.stamp), title: r.stamp }),
      h('td', { class: 'wrap', text: runWhat(r) }),
      h('td', { class: r.ok ? 'verdict-ok' : 'verdict-bad', style: 'white-space:normal', text: t(r.ok ? 'new.status.ok' : 'new.status.bad') }),
      h('td', { text: runMinutes(r) })
    ]));
  });
  $('#runs-all').checked = state.runs.length > 0 && runsSelected().length === state.runs.length;
  updateRunsDeleteBtn();
}
async function openRun(r) {
  state.openRun = r;
  var card = $('#run-detail'), body = clear($('#run-body'));
  card.hidden = false;
  setErr($('#run-error'), '');
  setErr($('#viewer-error'), '');
  $('#run-title').textContent = r.job + ' · ' + runWhen(r.stamp);
  $('#run-title').title = r.stamp;
  var url = r.url;
  var banner = h('div', { class: 'banner' }), zip = h('a', { href: url + 'run.zip', text: 'run.zip' }), links = [zip];
  body.appendChild(banner);
  var meta = [runWhat(r)];
  meta.push(runMinutes(r));
  body.appendChild(h('div', { class: 'muted', text: meta.filter(Boolean).join(' · ') }));
  if (Array.isArray(r.files) && r.files.length) {
    body.appendChild(h('h3', { text: t('generate.files') }));
    body.appendChild(h('ul', { class: 'files' }, r.files.map(function (f) {
      var link = h('a', { href: url + 'nc/' + enc(f.name), download: f.name, text: f.name });
      links.push(link);
      return h('li', {}, [link, ' ', h('span', { class: 'muted', text: [kb(f.size), minutes(f.minutes)].filter(Boolean).join(', ') })]);
    })));
  }
  gateRun(banner, links, r.ok === true);
  body.appendChild(h('div', { class: 'kv' }, [
    zip, ' · ',
    r.kind ? null : [h('a', { href: url + 'job_sheet.md', target: '_blank', text: 'job_sheet.md' }), ' · '],
    h('a', { href: url + 'report.txt', target: '_blank', text: 'report.txt' })
  ]));
  if (r.preview) body.appendChild(h('div', { class: 'preview' }, h('img', { src: r.preview, alt: t('jobs.topView') })));
  var pre = h('pre', { class: 'report', text: t('runs.loadingReport') });
  body.appendChild(pre);
  fetchText(url + 'report.txt').then(function (t) { pre.textContent = t; }, function (e) { pre.textContent = ''; setErr($('#run-error'), t('errors.load.report', { msg: e.message })); });

  var vw = $('#run-viewer');
  var programs = (r.files || []).filter(function (f) { return /\.nc$/.test(f.name); });
  if (state.playback) { state.playback.dispose(); state.playback = null; }
  vw.hidden = !r.has_stl && !programs.length;
  if (!vw.hidden) await showRunViewer(r, programs);
}
async function showRunViewer(r, programs) {
  var errNode = $('#viewer-error');
  var layersBox = clear($('#run-layers'));
  var canvas = $('#run-canvas');
  if (!state.viewer) {
    try { state.viewer = window.BoardcamViewer(canvas); }
    catch (e) { setErr(errNode, t('viewer.unavailable', { msg: e.message })); return; }
  }
  var v = state.viewer;
  v.clear();
  var layers = [['blank', t('viewer.layer.blank')], ['origin', t('viewer.layer.origin')]];
  if (programs.length) layers.push(['path', t('viewer.layer.path')]);
  if (r.has_stl) layers.unshift(['stl', t('viewer.layer.stl')]);
  if (r.has_heightmap) layers.splice(1, 0, ['machined', t('viewer.layer.machined')]);
  layers.forEach(function (l) {
    var cb = h('input', { type: 'checkbox', checked: true, onchange: function () { v.setLayerVisible(l[0], cb.checked); } });
    v.setLayerVisible(l[0], true);
    layersBox.appendChild(h('label', { class: 'chk' }, [cb, l[1]]));
  });
  var st = spinner(t('viewer.loading'));
  layersBox.appendChild(st);
  var problems = [], d = null;
  try {
    d = await api('GET', '/api/runs/' + enc(r.job) + '/' + enc(r.stamp));
    var blank = d && d.design && d.design.blank;
    if (blank && typeof blank.size_x === 'number') v.setBlank(blank.size_x, blank.size_y, blank.thick || (d.design && d.design.thick) || 0);
  } catch (e) { problems.push(t('viewer.fileError', { file: 'design.json', msg: e.message })); }
  if (r.has_stl) try { v.loadStl(await fetchBuffer(r.url + 'model.stl')); }
  catch (e) { problems.push(t('viewer.fileError', { file: 'model.stl', msg: e.message })); }
  if (r.has_heightmap) {
    try { v.loadHeightmap(await fetchBuffer(r.url + 'machined.bin')); }
    catch (e) { problems.push(t('viewer.fileError', { file: 'machined.bin', msg: e.message })); }
  }
  st.remove();
  if (state.openRun === r && d && programs.length) {
    try { startPlayback(r, d, programs, v); }
    catch (e) { problems.push(e.message); }
  }
  setErr(errNode, problems.join('\n'));
}
/* Цвет операции из палитры нового вида; в прежнем виде её нет, и остаётся цвет фрезы. */
function opColor(role) {
  return getComputedStyle(document.documentElement).getPropertyValue('--op-' + role.split('_')[0]).trim();
}
/* Programs of a run -> playback panel. Program coordinates become part coordinates (centre, Z0 = top of the part). */
function startPlayback(r, d, programs, viewer) {
  var plan = d.plan || {}, design = d.design || {}, blank = design.blank || {};
  var corner = blank.origin === 'corner', tools = {}, byFile = {}, frame = { flip: false, dz: 0 };
  Object.keys(plan.tools || {}).forEach(function (role) {
    var x = plan.tools[role];
    var shown = { name: x.name || x.id, dia: x.dia, len: Math.max(x.loc || 0, 20), type: x.type, angle: x.angle, color: opColor(role) || x.color };
    tools['role ' + role] = shown;
    if (x.num) tools[x.num] = shown;
  });
  (plan.ops || []).forEach(function (op) { if (!byFile[op.filename]) byFile[op.filename] = op; });
  // вставки инкрустации режутся из другой заготовки, на этой детали их не показать
  programs = programs.filter(function (f) { return !/^plug/.test((byFile[f.name] || {}).side || ''); });
  function frameOf(name) {
    var op = byFile[name] || {}, flat = plan.flatten_total || 0;
    if (op.kind === 'flatten') return { flip: false, dz: flat };
    if (op.side === 'bottom') return { flip: true, dz: -(flat ? design.thick : Math.max(blank.thick || 0, design.thick || 0)) };
    return { flip: false, dz: 0 };
  }
  function place(p, k) {
    if (frame.flip) { p[k + 1] = -p[k + 1]; p[k + 2] = -p[k + 2]; }
    p[k + 2] += frame.dz;
  }
  state.playback = window.BoardcamPlaybackView({
    root: $('#run-playback'), t: t, tools: tools,
    files: programs.map(function (f) { return { name: f.name, minutes: f.minutes }; }),
    offset: corner ? [blank.size_x / 2, blank.size_y / 2] : [0, 0],
    toolOf: function (name) { return byFile[name] ? 'role ' + byFile[name].role : null; },
    load: function (name) {
      return fetchText(r.url + 'nc/' + enc(name)).then(function (text) { frame = frameOf(name); return text; });
    },
    viewer: {
      setPath: function (pos, col, kinds) {
        for (var k = 0; k < pos.length; k += 3) place(pos, k);
        viewer.setPath(pos, col, kinds);
      },
      setPathProgress: function (move, frac, pos, tool) {
        if (pos) { pos = pos.slice(); place(pos, 0); }
        if (tool) tool = Object.assign({ dir: frame.flip ? -1 : 1 }, tool);
        viewer.setPathProgress(move, frac, pos, tool);
      },
      setRapidsVisible: viewer.setRapidsVisible
    }
  });
}
function initRuns() {
  $('#runs-refresh').addEventListener('click', loadRuns);
  $('#runs-delete').addEventListener('click', askDeleteRuns);
  $('#runs-all').addEventListener('change', function () {
    var on = this.checked;
    state.runsSel = {};
    if (on) state.runs.forEach(function (r) { state.runsSel[r.job + '/' + r.stamp] = r; });
    renderRuns();
  });
}

function runsSelected() {
  return Object.keys(state.runsSel || {}).map(function (k) { return state.runsSel[k]; });
}

function updateRunsDeleteBtn() {
  var n = runsSelected().length;
  var btn = $('#runs-delete');
  btn.disabled = !n;
  btn.textContent = n ? t('runs.deleteSelectedN', { n: n }) : t('runs.deleteSelected');
}

function askDeleteRuns() {
  var items = runsSelected();
  if (!items.length) return;
  var box = clear($('#runs-confirm'));
  box.hidden = false;
  if (box.scrollIntoView) box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  box.appendChild(document.createTextNode(t('runs.confirmDelete', { n: items.length })));
  box.appendChild(h('button', { type: 'button', class: 'btn small danger', text: t('common.yes'), onclick: deleteRuns }));
  box.appendChild(h('button', { type: 'button', class: 'btn small', text: t('common.no'), onclick: function () { box.hidden = true; } }));
}

async function deleteRuns() {
  var items = runsSelected();
  $('#runs-confirm').hidden = true;
  setErr($('#runs-error'), '');
  try {
    var r = await api('POST', '/api/runs/delete', {
      runs: items.map(function (x) { return { job: x.job, stamp: x.stamp }; })
    });
    var failed = (r && r.failed) || [];
    state.runsSel = {};
    await loadRuns();
    if (failed.length) {
      var reason = (failed[0] && failed[0].reason) || '';
      setErr($('#runs-error'), t('runs.deleteFailed', { n: failed.length }) + (reason ? ' — ' + reason : ''));
    }
  } catch (e) {
    setErr($('#runs-error'), e.message);
  }
}

/* ---------- торцовка ---------- */
function restoreSelect(sel, prev) {
  var opts = sel.options;
  for (var i = 0; i < opts.length; i++) {
    if (opts[i].value === prev && !opts[i].disabled) { sel.value = prev; return; }
  }
}

function loadSurfaceTools() {
  var sel = $('#surf-tool');
  if (!sel) return;
  var prev = sel.value;
  clear(sel);
  var tools = (state.library && state.library.tools) || [];
  tools.forEach(function (tool) {
    var isSurf = (tool.roles || []).indexOf('surface') >= 0;
    var opt = h('option', { value: tool.id }, t(isSurf ? 'surface.toolSurfacing' : 'surface.toolOption', { name: tool.name, dia: tool.dia }));
    if (isSurf) opt.selected = true;
    sel.appendChild(opt);
  });
  restoreSelect(sel, prev);
}

function loadReliefTools() {
  var roughSel = $('#relief-rough-tool');
  var finishSel = $('#relief-finish-tool');
  if (!roughSel || !finishSel) return;
  var tools = (state.library && state.library.tools) || [];

  function fill(sel, role) {
    var prev = sel.value;
    clear(sel);
    var candidates = tools.filter(function (t) { return (t.roles || []).indexOf(role) >= 0; });
    if (!candidates.length) candidates = tools;
    if (role === 'finish') candidates = rankFinishTools(candidates);
    if (!candidates.length) {
      sel.appendChild(h('option', { value: '', text: t('relief.noTools') }));
      restoreSelect(sel, prev);
      return;
    }
    candidates.forEach(function (tool) {
      sel.appendChild(h('option', { value: tool.id, text: t('relief.toolOption', { title: tool.title || tool.name || tool.id, dia: tool.dia }) }));
    });
    restoreSelect(sel, prev);
  }
  fill(roughSel, 'rough');
  fill(finishSel, 'finish');
  updateReliefHints();
}

// Ball nose first, then smallest diameter (mirrors toolpath.rank_finish_tools).
function rankFinishTools(tools) {
  return tools.map(function (tool, i) { return { tool: tool, i: i }; }).sort(function (a, b) {
    var ga = String(a.tool.type || '').toLowerCase() === 'ball' ? 0 : 1;
    var gb = String(b.tool.type || '').toLowerCase() === 'ball' ? 0 : 1;
    if (ga !== gb) return ga - gb;
    var da = parseFloat(a.tool.dia), db = parseFloat(b.tool.dia);
    da = isNaN(da) ? Infinity : da;
    db = isNaN(db) ? Infinity : db;
    if (da !== db) return da - db;
    return a.i - b.i;
  }).map(function (x) { return x.tool; });
}

function updateReliefHints() {
  function hint(sel, hintEl) {
    var tool = findTool(sel && sel.value);
    hintEl.textContent = tool ? t('relief.toolHint', { dia: tool.dia, rpm: tool.rpm, feed: tool.feed }) : '';
  }
  hint($('#relief-rough-tool'), $('#relief-rough-hint'));
  hint($('#relief-finish-tool'), $('#relief-finish-hint'));
}

function initSurface() {
  var btn = $('#surf-generate');
  if (!btn) return;

  // Blank top view with editable clamp keep-out zones.
  var surfKeepouts = [];
  function surfNum(sel, dflt) {
    var v = parseFloat($(sel).value);
    return isFinite(v) && v > 0 ? v : dflt;
  }
  var lastSurf = null, surfEdits = 0;
  function dropSurf() {
    surfEdits++;
    if (!lastSurf) return;
    lastSurf = null;
    $('#surf-result-card').hidden = true;
    $('#surf-status').textContent = t('results.again');
    emit('direct');
  }
  function drawSurfLayout() {
    window.BoardcamReliefLayout.render($('#surf-layout'), {
      bw: surfNum('#surf-width', 200), bh: surfNum('#surf-height', 300), w: 0, h: 0,
      relief: false, zones: surfKeepouts,
      labels: { origin: t('preview.origin_label'), operator: t('preview.operator') }
    }, null, function (i, z) {
      surfKeepouts = surfKeepouts.slice();
      surfKeepouts[i] = z;
      dropSurf();
      renderSurfKeepouts();
      drawSurfLayout();
    }, function (box) {
      surfKeepouts = window.BoardcamKeepouts.addDrawn(surfKeepouts, box);
      dropSurf();
      renderSurfKeepouts();
      drawSurfLayout();
    });
  }
  function renderSurfKeepouts() {
    window.BoardcamKeepouts.renderEditor($('#surf-keepouts'), surfKeepouts, function (list) {
      surfKeepouts = list;
      dropSurf();
      drawSurfLayout();
    });
  }
  ['#surf-width', '#surf-height'].forEach(function (sel) { $(sel).addEventListener('input', drawSurfLayout); });
  ['input', 'change'].forEach(function (ev) { $('#tab-surface').addEventListener(ev, dropSurf); });
  renderSurfKeepouts();
  drawSurfLayout();

  function showMsgs(box, title, items) {
    clear(box);
    if (!items.length) return;
    box.appendChild(h('p', {}, h('strong', { text: title })));
    items.forEach(function (m) { box.appendChild(h('p', { text: t(m.code, m.params) })); });
  }

  function showSurfResult(res) {
    lastSurf = res;
    $('#surf-status').textContent = t('common.done');
    $('#surf-result-card').hidden = false;
    $('#surf-summary').textContent = t('surface.toolLabel', { tool: res.tool }) + ' | ' + t('surface.linesResult', { lines: res.lines }) + ' (' + kb(res.size_bytes) + ')';
    var img = $('#surf-preview-img');
    if (img && res.preview_svg) {
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(res.preview_svg);
      img.hidden = false;
    } else if (img) {
      img.hidden = true;
    }
    showMsgs($('#surf-warnings'), t('relief.warnings'), res.warnings || []);
    showMsgs($('#surf-errors'), t('relief.errors'), res.errors || []);
    $('#surf-preview').textContent = res.preview + '\n...';
    $('#surf-download').setAttribute('href', res.download_url);
    $('#surf-download').dataset.href = res.download_url;
    gateRun($('#surf-banner'), [$('#surf-download')], res.safe !== false);
    emit('direct');
  }

  BoardcamI18n.onLangChange(function () {
    renderSurfKeepouts();
    drawSurfLayout();
    if (lastSurf) showSurfResult(lastSurf);
  });

  btn.addEventListener('click', async function () {
    var err = $('#surf-error');
    var status = $('#surf-status');
    setErr(err, '');
    if (window.BoardcamKeepouts.errors(surfKeepouts).length) {
      setErr(err, t('keepouts.fixFirst'));
      return;
    }
    if (badNumber($('#tab-surface'))) return;
    status.textContent = t('surface.generating');
    btn.disabled = true;
    try {
      var payload = {
        width: parseFloat($('#surf-width').value),
        height: parseFloat($('#surf-height').value),
        depth: parseFloat($('#surf-depth').value),
        step: parseFloat($('#surf-step').value),
        overlap: parseFloat($('#surf-overlap').value),
        tool: $('#surf-tool').value,
        keepouts: surfKeepouts
      };
      var asked = surfEdits, res = await api('POST', '/api/surface', payload);
      if (asked !== surfEdits) { status.textContent = t('results.again'); return; }
      showSurfResult(res);
      reveal($('#surf-result-card'), 'start');
    } catch (e) {
      setErr(err, t('surface.error', { msg: e.message }));
      status.textContent = '';
    } finally {
      btn.disabled = false;
    }
  });
}

/* ---------- скетч и мониторинг OpenSCAD ---------- */
var sketchState = {
  image: null,          // the photo as loaded
  sent: null,           // its framed part, a JPEG data URL: this is read and traced
  cropped: false,
  part: null,           // the same part as an <img>, to turn it on the screen
  rotate: 0,
  read: null,           // answer of /api/sketch/read
  asked: 0,             // number of the last tracing request: older answers are dropped
  currentShape: null,
  currentMtime: 0,
  models: []
};

async function loadSketchModels() {
  var sel = $('#sketch-model');
  if (!sel) return;
  try {
    var models = await api('GET', '/api/sketch/models');
    sketchState.models = models || [];
    var prev = sel.value;
    clear(sel);
    sketchState.models.forEach(function (m) {
      var opt = h('option', { value: m.id, text: m.name });
      if (m.is_default) opt.selected = true;
      sel.appendChild(opt);
    });
    sel.appendChild(h('option', { value: '', text: t('sketch.byHand') }));
    if (sel.options.length && prev) restoreSelect(sel, prev);
    showSketchModelHint();
  } catch (e) {
    console.error('Ошибка загрузки моделей скетча:', e);
  }
}

/* Where the photo goes, and what the free service may do with it. */
function showSketchModelHint() {
  var id = $('#sketch-model').value;
  var m = sketchState.models.filter(function (x) { return x.id === id; })[0];
  $('#sketch-model-hint').textContent = m ? t('sketch.modelHint', { host: m.host }) + (m.free ? ' ' + t('sketch.freeHint') : '')
    : t('sketch.byHandHint') + (sketchState.models.length ? '' : ' ' + t('sketch.noModels'));
  $('#sketch-draw').disabled = !m;
}

function initSketch() {
  var dropzone = $('#sketch-dropzone');
  var fileInput = $('#sketch-file-input');
  var promptEl = $('#sketch-drop-prompt');
  var previewWrap = $('#sketch-preview-wrap');
  var imgPreview = $('#sketch-img-preview');
  var clearBtn = $('#sketch-clear-file');
  var refreshBtn = $('#sketch-refresh-models');
  var submitBtn = $('#sketch-submit');
  var openBtn = $('#sketch-btn-open');
  var jobBtn = $('#sketch-btn-job');
  var jobFromSketch = $('#job-from-sketch');
  var nameInput = $('#sketch-name');
  var errLine = $('#sketch-error');
  var statusSpan = $('#sketch-status');
  var resCard = $('#sketch-result-card');
  var codeView = $('#sketch-code-view');
  var watcherBadge = $('#sketch-watcher-badge');

  if (!dropzone) return;

  var cropReset = $('#sketch-crop-reset');
  var checkCard = $('#sketch-check'), stage = $('.trace-stage', checkCard), traced = $('#sketch-traced');
  var makeBtn = $('#sketch-make'), checkErr = $('#sketch-check-error'), pocketBox = $('#sketch-pocket'), outerBox = $('#sketch-outer');
  var inputs = { w: $('#sketch-w'), h: $('#sketch-h'), thickness: $('#sketch-thick'), pocket_depth: $('#sketch-depth') };
  var crop = window.BoardcamCrop.mount($('#sketch-crop'), function (whole) { cropReset.hidden = whole; dropCheck(); });
  cropReset.addEventListener('click', function (e) { e.stopPropagation(); crop.reset(); });
  $('#sketch-model').addEventListener('change', showSketchModelHint);

  /* Another photo or another frame: the outline on the screen is no longer of this picture. */
  function dropCheck() {
    sketchState.asked++;
    sketchState.sent = sketchState.read = null;
    checkCard.hidden = true;
    makeBtn.disabled = true;
  }

  function resetImage() {
    dropCheck();
    sketchState.image = null;
    fileInput.value = '';
    promptEl.hidden = false;
    previewWrap.hidden = true;
    submitBtn.disabled = true;
    setErr(errLine, '');
  }

  function handleImageFile(file) {
    if (!file || !file.type.match(/^image\//)) {
      setErr(errLine, t('sketch.chooseImage'));
      return;
    }
    setErr(errLine, '');
    var reader = new FileReader();
    reader.onload = function (e) {
      var rawUrl = e.target.result;
      var img = new Image();
      img.onload = function () {
        sketchState.image = img;
        crop.reset();
        imgPreview.src = rawUrl;
        promptEl.hidden = true;
        previewWrap.hidden = false;
        submitBtn.disabled = false;
        if (!nameInput.value.trim()) {
          var now = new Date();
          var stamp = now.getFullYear() +
            String(now.getMonth() + 1).padStart(2, '0') +
            String(now.getDate()).padStart(2, '0') + '_' +
            String(now.getHours()).padStart(2, '0') +
            String(now.getMinutes()).padStart(2, '0');
          nameInput.value = 'sketch_' + stamp;
        }
      };
      img.onerror = function () { setErr(errLine, t('sketch.chooseImage')); };
      img.src = rawUrl;
    };
    reader.readAsDataURL(file);
  }

  dropzone.addEventListener('click', function (e) {
    if (previewWrap.hidden) fileInput.click();          // a click on the photo belongs to the crop frame
  });

  fileInput.addEventListener('change', function () {
    if (fileInput.files && fileInput.files[0]) {
      handleImageFile(fileInput.files[0]);
    }
  });

  dropzone.addEventListener('dragover', function (e) {
    e.preventDefault();
    dropzone.classList.add('dragover');
  });

  dropzone.addEventListener('dragleave', function () {
    dropzone.classList.remove('dragover');
  });

  dropzone.addEventListener('drop', function (e) {
    e.preventDefault();
    dropzone.classList.remove('dragover');
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleImageFile(e.dataTransfer.files[0]);
    }
  });

  // Вставка из буфера обмена (Cmd+V / Ctrl+V)
  window.addEventListener('paste', function (e) {
    var items = (e.clipboardData || e.originalEvent.clipboardData || {}).items;
    if (!items) return;
    for (var i = 0; i < items.length; i++) {
      if (items[i].type.indexOf('image') === 0) {
        var file = items[i].getAsFile();
        if (file) {
          showTab('sketch');
          handleImageFile(file);
          break;
        }
      }
    }
  });

  clearBtn.addEventListener('click', function (e) {
    e.stopPropagation();
    resetImage();
  });

  if (refreshBtn) {
    refreshBtn.addEventListener('click', function () {
      loadSketchModels();
    });
  }

  function busy(text) {
    clear(statusSpan);
    if (text) statusSpan.appendChild(spinner(text));
    submitBtn.disabled = !!text;
  }
  function field(input, value, guessed) {
    input.value = value ? String(Math.round(value * 100) / 100) : '';
    input.classList.toggle('guessed', !!guessed);
  }
  function showTurned() { traced.src = window.BoardcamCrop.turned(sketchState.part, sketchState.rotate); }
  function shapeName() {
    var name = nameInput.value.trim();
    if (name && NAME_RE.test(name)) return name;
    setErr(errLine, t('sketch.badName'));
    reveal(errLine);
    return null;
  }

  /* One side may stay empty: it comes from the proportions of the drawing. */
  function payload() {
    var out = { image: sketchState.sent, cropped: sketchState.cropped, rotate: sketchState.rotate, pocket: pocketBox.checked, outer: outerBox.checked };
    var bad = Object.keys(inputs).filter(function (k) {
      var i = inputs[k], v = i.value.trim() === '' ? null : Number(i.value);
      out[k] = v;
      if (k === 'pocket_depth' && !pocketBox.checked) return false;
      if (v === null && !i.validity.badInput && (k === 'w' && inputs.h.value.trim() || k === 'h' && inputs.w.value.trim())) return false;
      return v === null || !isFinite(v) || v < Number(i.min) || v > Number(i.max);
    })[0];
    if (bad) {
      setErr(checkErr, t('sketch.badNumber', { what: $('span', inputs[bad].closest('label')).textContent, min: inputs[bad].min, max: inputs[bad].max }));
      return null;
    }
    out.size = [out.w, out.h];
    delete out.w; delete out.h;
    return out;
  }

  function renderCheck(res) {
    var ns = $('#sketch-overlay'), C = window.BoardcamCrop, read = sketchState.read;
    ns.setAttribute('viewBox', '0 0 ' + res.image[0] + ' ' + res.image[1]);
    $('#sketch-line-outline').setAttribute('d', C.path(res.outline));
    $('#sketch-line-pocket').setAttribute('d', C.path(res.pocket));
    stage.classList.remove('stale');
    inputs.w.placeholder = num(res.size[0], 1);
    inputs.h.placeholder = num(res.size[1], 1);
    inputs.pocket_depth.disabled = !pocketBox.checked;
    $('#sketch-outer-row').hidden = !res.outer_found;
    var facts = [t('sketch.factSize', { w: num(res.cut_size[0], 1), h: num(res.cut_size[1], 1) })];
    if (res.wall !== null) facts.push(t('sketch.factWall', { wall: num(res.wall, 1) }));
    $('#sketch-facts').textContent = facts.join(' ');
    var notes = clear($('#sketch-notes'));
    function note(level, text) { notes.appendChild(h('div', { class: msgClass(level), text: text })); }
    res.errors.forEach(function (e) { note('error', e); });
    var off = Math.round(Math.abs(1 - res.drawn_ratio) * 100);
    if (off > 3) note('warn', t('sketch.stretched', { percent: off }));
    res.warnings.forEach(function (w) { note('warn', w); });
    if (read) {
      if (read.skipped.length) note('warn', t('sketch.skipped', { what: read.skipped.join(', ') }));
      read.notes.forEach(function (n) { note('muted', n); });
      if (read.read.length) {
        note('muted', t('sketch.readList', { list: read.read.map(function (r) { return '\u201c' + r.label + '\u201d: ' + r.meaning; }).join('; ') }));
      }
    }
    makeBtn.disabled = !!res.errors.length;
  }

  /* Tracing runs on this computer, so it follows every edit. */
  async function trace() {
    makeBtn.disabled = true;
    stage.classList.add('stale');
    $('#sketch-make-ask').hidden = true;
    setErr(checkErr, '');
    var asked = ++sketchState.asked, body = payload();
    if (!body) return false;
    try {
      var res = await api('POST', '/api/sketch/trace', body);
      if (asked !== sketchState.asked) return false;
      renderCheck(res);
      return true;
    } catch (e) {
      if (asked !== sketchState.asked) return false;
      $('#sketch-line-outline').setAttribute('d', '');
      $('#sketch-line-pocket').setAttribute('d', '');
      clear($('#sketch-notes'));
      $('#sketch-facts').textContent = '';
      setErr(checkErr, t('sketch.processError', { msg: e.message }));
      $('#sketch-fallback').open = true;
      return false;
    }
  }

  submitBtn.addEventListener('click', async function () {
    if (!sketchState.image) {
      setErr(errLine, t('sketch.noPhoto'));
      return;
    }
    setErr(errLine, '');
    dropCheck();
    var asked = sketchState.asked, model = $('#sketch-model').value;
    var sent = window.BoardcamCrop.cut(sketchState.image, crop.box());
    var cropped = !window.BoardcamCrop.isFull(crop.box()), read = null;
    busy(t(model ? 'sketch.reading' : 'sketch.tracing'));
    try {
      var part = new Image();
      await new Promise(function (done, failed) { part.onload = done; part.onerror = failed; part.src = sent; });
      if (model) {
        try {
          read = await api('POST', '/api/sketch/read', { image: sent, model: model });
        } catch (e) {
          // the outline does not need the model: only the sizes are left to type
          if (asked === sketchState.asked) setErr(errLine, t('sketch.notRead', { msg: e.message }));
        }
      }
      if (asked !== sketchState.asked) return;
      sketchState.sent = sent; sketchState.cropped = cropped; sketchState.part = part;
      sketchState.read = read; sketchState.rotate = read ? read.rotate : 0;
      var known = read || { size: [200, 0], thickness: 22, pocket_depth: 12, guessed: ['size', 'thickness', 'pocket_depth'] };
      var guess = function (k) { return known.guessed.indexOf(k) >= 0; };
      field(inputs.w, known.size[0], guess('size'));
      field(inputs.h, known.size[1], guess('size'));
      field(inputs.thickness, known.thickness, guess('thickness'));
      field(inputs.pocket_depth, known.pocket_depth, guess('pocket_depth'));
      pocketBox.checked = true;
      outerBox.checked = false;
      showTurned();
      checkCard.hidden = false;
      $('#sketch-fallback').hidden = false;
      busy(t('sketch.tracing'));
      await trace();
      reveal(checkCard);
    } catch (e) {
      setErr(errLine, t('sketch.processError', { msg: e.message || t('sketch.chooseImage') }));
    } finally {
      busy('');
    }
  });

  var retrace = null;
  function edited(e) {
    if (e.target.classList) e.target.classList.remove('guessed');
    makeBtn.disabled = true;
    clearTimeout(retrace);
    retrace = setTimeout(trace, 300);
  }
  Object.keys(inputs).forEach(function (k) { inputs[k].addEventListener('input', edited); });
  pocketBox.addEventListener('change', edited);
  outerBox.addEventListener('change', edited);
  $('#sketch-turn').addEventListener('click', function () {
    if (!sketchState.part) return;
    sketchState.rotate = (sketchState.rotate + 90) % 360;
    // the board turns with the photo, and so do its sides
    var w = inputs.w.value;
    inputs.w.value = inputs.h.value;
    inputs.h.value = w;
    showTurned();
    trace();
  });

  /* The shape is written: show its code and go on to the job. */
  async function shapeMade(res) {
    sketchState.currentShape = res.name;
    sketchState.currentMtime = res.mtime;
    resCard.hidden = false;
    $('#sketch-result-title').textContent = t('sketch.resultPath', { name: res.name });
    codeView.textContent = res.code;
    watcherBadge.style.display = 'inline-flex';
    statusSpan.textContent = t('sketch.created');
    await loadShapes();
    if ($('#sketch-auto-open').checked) await openShape();
    if ($('#sketch-auto-job').checked) replaceJob(function () { createJobFromShape(res.name); });
  }

  /* send(overwrite) -> request; an existing shape is replaced only after a question. */
  async function make(send, askBox, overwrite) {
    var name = shapeName();
    if (!name) return;
    askBox.hidden = true;
    try {
      await shapeMade(await send(name, overwrite));
    } catch (e) {
      if (e.status === 409) {
        ask(askBox, t('errors.sketch.exists', { name: name }), t('sketch.replace'), function () { make(send, askBox, true); });
        return;
      }
      setErr(errLine, t('sketch.processError', { msg: e.message }));
      reveal(errLine);
    }
  }

  makeBtn.addEventListener('click', async function () {
    var body = payload();
    if (!body) return;
    setErr(errLine, '');
    makeBtn.disabled = true;
    await make(function (name, overwrite) {
      return api('POST', '/api/sketch/trace', Object.assign({ save: true, name: name, overwrite: !!overwrite }, body));
    }, $('#sketch-make-ask'));
    makeBtn.disabled = false;
  });

  /* When the outline cannot be traced, the model writes the whole shape by itself. */
  $('#sketch-draw').addEventListener('click', async function () {
    var btn = this, model = $('#sketch-model').value;
    if (!sketchState.image || !model) return;
    setErr(errLine, '');
    btn.disabled = true;
    await make(async function (name, overwrite) {
      busy(t('sketch.recognizing'));
      try {
        return await api('POST', '/api/sketch/process', { image: window.BoardcamCrop.cut(sketchState.image, crop.box()),
          name: name, model: model, open_scad: false, overwrite: !!overwrite });
      } finally { busy(''); }
    }, $('#sketch-draw-ask'));
    btn.disabled = false;
  });

  async function openShape() {
    try {
      await api('POST', '/api/sketch/open', { name: sketchState.currentShape });
    } catch (e) {
      setErr(errLine, t('sketch.openError', { msg: e.message }));
    }
  }

  if (openBtn) {
    openBtn.addEventListener('click', function () { if (sketchState.currentShape) openShape(); });
  }

  if (jobBtn) {
    jobBtn.addEventListener('click', function () {
      if (!sketchState.currentShape) return;
      replaceJob(function () { createJobFromShape(sketchState.currentShape); });
    });
  }

  if (jobFromSketch) {
    jobFromSketch.addEventListener('click', function () {
      showTab('sketch');
    });
  }
}

function createJobFromShape(shapeName) {
  newJob();
  state.job.shape = shapeName;
  state.job.name = shapeName + '-job';
  var s = findShape(shapeName);
  var presets = s && s.presets ? Object.keys(s.presets) : [];
  state.job.preset = presets[0] || '';
  state.job.overrides = {};
  fillEditor();
  showTab('jobs');
}

/* ---------- фоновый мониторинг изменений файлов shapes/ ---------- */
function startShapeWatcher() {
  var lastMtimes = {};

  setInterval(async function () {
    try {
      var res = await api('GET', '/api/shapes/mtime');
      var shapes = res.shapes || {};
      var hasChanges = false;
      var changedNames = [];

      Object.keys(shapes).forEach(function (name) {
        if (lastMtimes[name] !== undefined && lastMtimes[name] !== shapes[name]) {
          hasChanges = true;
          changedNames.push(name);
        }
        lastMtimes[name] = shapes[name];
      });

      // Проверяем удалённые или новые
      if (Object.keys(shapes).length !== Object.keys(lastMtimes).length) {
        hasChanges = true;
      }

      if (hasChanges) {
        await loadShapes();

        if (changedNames.length) { dropSheet(); BoardcamThumbs.refresh(); }
        // Если открыт редактор заданий и изменена текущая форма
        if (state.job && changedNames.indexOf(state.job.shape) >= 0) {
          dropResults();
          preview.lastUrl = '';       // параметры те же, а форма другая
          emit('sources');
          schedulePreview();
        }

        // Если в редакторе заданий открыт список форм — обновляем выпадающий список
        var shapeSel = $('#job-shape');
        if (shapeSel) {
          var curVal = shapeSel.value;
          clear(shapeSel);
          state.shapes.forEach(function (s) {
            shapeSel.appendChild(h('option', { value: s.name, text: s.name }));
          });
          shapeSel.value = curVal;
        }

        // Если изменена форма, открытая во вкладке скетча
        if (sketchState.currentShape && changedNames.indexOf(sketchState.currentShape) >= 0) {
          try {
            var info = await api('GET', '/api/shapes/mtime?name=' + enc(sketchState.currentShape) + '&code=1');
            if (info && info.code) {
              $('#sketch-code-view').textContent = info.code;
            }
            var wb = $('#sketch-watcher-badge');
            if (wb) {
              wb.textContent = t('sketch.updatedFrom', { time: new Date().toLocaleTimeString() });
            }
          } catch (_) {}
        }
      }
    } catch (_) {
      // сетевые паузы не крашат UI
    }
  }, 2000);
}

/* ---------- язык ---------- */
function initLangSwitcher() {
  var sel = $('#lang');
  if (!sel) return;
  var langs = BoardcamI18n.languages();
  clear(sel);
  langs.forEach(function (l) { sel.appendChild(h('option', { value: l.code, text: l.name })); });
  sel.value = BoardcamI18n.getLang();
  sel.addEventListener('change', function () { BoardcamI18n.setLang(sel.value); });
}


/* ---------- импорт формы из рисунка/фото ---------- */
var shapeImportInitDone = false;
function initShapeImport() {
  if (shapeImportInitDone) return;
  shapeImportInitDone = true;
  var card = $('#shape-import');
  if (!card) return;
  $('#job-new-shape').addEventListener('click', function () {
    card.hidden = false;
    setErr($('#jobs-error'), '');
    if (card.scrollIntoView) card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
  $('#import-close').addEventListener('click', function () { card.hidden = true; });
  $('#import-go').addEventListener('click', importShape);
  $('#import-file').addEventListener('change', function () {
    if (isDrawing(this.files && this.files[0])) $('#import-with-pocket').checked = true;
  });
}

function isDrawing(file) { return !!file && /\.(svg|dxf)$/i.test(file.name); }

async function importShape() {
  var file = $('#import-file').files && $('#import-file').files[0];
  var status = $('#import-status');
  if (!file) { status.textContent = t('import.noFile'); return; }
  setErr($('#jobs-error'), '');
  var name = ($('#import-name').value || '').trim() || ('shape_' + Date.now());
  status.textContent = t('import.working');
  var dataUrl;
  try {
    dataUrl = await new Promise(function (resolve, reject) {
      var r = new FileReader();
      r.onload = function () { resolve(r.result); };
      r.onerror = reject;
      r.readAsDataURL(file);
    });
    var res = await api('POST', '/api/shapes/import', {
      image: dataUrl, name: name, filename: file.name,
      size: $('#import-size').value.trim(),
      thickness: $('#import-thickness').value,
      pocket_depth: $('#import-pocket').value,
      pocket: $('#import-with-pocket').checked
    });
    await loadShapes();
    $('#shape-import').hidden = true;
    status.textContent = '';
    var said = isDrawing(file)
      ? [t('import.doneDrawing', { name: res.name, w: res.size[0], h: res.size[1], pockets: res.pockets })]
      : [t('import.done', { name: res.name, points: res.points })];
    if (res.skipped) said.push(t('import.skipped', { n: res.skipped }));
    (res.notes || []).forEach(function (n) { said.push(t(n.code, n.params)); });
    replaceJob(function () {
      state.job = normalizeJob({ name: res.name, shape: res.name, preset: '', _saved: false });
      hideResults(); fillEditor(); renderJobList();
      setErr($('#job-note'), said.join('\n'));
    });
  } catch (e) {
    status.textContent = '';
    setErr($('#jobs-error'), e.message);
  }
}

function reRenderTranslatables() {
  BoardcamI18n.translateStatic(document.body);
  BoardcamThumbs.refresh();
  renderJobList();
  preview.lastUrl = '';
  if (state.job) fillEditor();
  renderLibrary();
  renderRuns();
  loadSurfaceTools();
  loadReliefTools();
  loadSketchModels();
  loadDoctor();
  if (state.openRun && !$('#run-detail').hidden) openRun(state.openRun);
  if (state.lastPlan && !$('#plan-panel').hidden) renderPlan(state.lastPlan);
  if (state.lastGen && !$('#gen-panel').hidden) renderGenerate(state.lastGen.res, state.lastGen.seconds);
  if (state.sheet) state.sheet.render();
  if (state.lastSheet) state.lastSheet();
  var sel = $('#lang');
  if (sel) sel.value = BoardcamI18n.getLang();
  emit('lang');
}

/* ---------- разные детали на одной заготовке ---------- */
function initSheet() {
  var storage = null;
  try { storage = window.localStorage; } catch (e) { /* storage is switched off in the browser */ }
  state.sheet = window.BoardcamSheet.create({
    root: $('#tab-sheet'), h: h, t: t, api: api, setErr: setErr, spinner: spinner, storage: storage,
    jobs: function () { return state.jobs.filter(function (j) { return !j.error; }).map(function (j) { return j.name; }); },
    drop: dropSheet,
    show: function (res, seconds) {
      $('#sheet-gen-panel').hidden = false;
      $('#sheet-stale').hidden = true;
      state.lastSheet = function () { renderGenerate(res, seconds, $('#sheet-gen-body')); };
      state.lastSheet();
    }
  });
}

/* ---------- photo to relief ---------- */
var reliefInitDone = false;
function initRelief() {
  if (reliefInitDone) return;
  reliefInitDone = true;

  var fileInput = $('#relief-file-input');
  var dropzone = $('#relief-dropzone');
  var clearBtn = $('#relief-clear-file');
  var generateBtn = $('#relief-generate');
  var imgPreview = $('#relief-img-preview');
  var statusEl = $('#relief-status');
  var errorEl = $('#relief-error');
  var resultCard = $('#relief-result-card');
  var dataUrl = null;

  function resetImage() {
    dropRelief();
    dataUrl = null;
    fileInput.value = '';
    imgPreview.hidden = true;
    clearBtn.hidden = true;
    generateBtn.disabled = true;
    setErr(errorEl, '');
    drawReliefLayout();
  }

  function handleImageFile(file) {
    if (!file || !file.type.match(/^image\//)) {
      setErr(errorEl, t('relief.chooseImage'));
      return;
    }
    setErr(errorEl, '');
    var img = new Image();
    img.onload = function () {
      var maxDim = 512;
      var w = img.width, h = img.height;
      if (w > maxDim || h > maxDim) {
        var scale = Math.min(maxDim / w, maxDim / h);
        w = Math.round(w * scale);
        h = Math.round(h * scale);
      }
      var canvas = document.createElement('canvas');
      canvas.width = w;
      canvas.height = h;
      canvas.getContext('2d').drawImage(img, 0, 0, w, h);
      dropRelief();
      dataUrl = canvas.toDataURL('image/jpeg', 0.9);
      imgPreview.src = dataUrl;
      imgPreview.hidden = false;
      clearBtn.hidden = false;
      generateBtn.disabled = false;
      drawReliefLayout();
    };
    img.src = URL.createObjectURL(file);
  }

  dropzone.addEventListener('click', function () { fileInput.click(); });
  fileInput.addEventListener('change', function () {
    if (fileInput.files && fileInput.files[0]) handleImageFile(fileInput.files[0]);
  });
  clearBtn.addEventListener('click', resetImage);
  $('#relief-rough-tool').addEventListener('change', updateReliefHints);
  $('#relief-finish-tool').addEventListener('change', updateReliefHints);

  // Placement on the blank and clamp keep-out zones.
  var reliefKeepouts = [];
  function numVal(sel, dflt) {
    var v = parseFloat($(sel).value);
    return isFinite(v) ? v : dflt;
  }
  function reliefGeom() {
    return {
      w: numVal('#relief-width', 200), h: numVal('#relief-height', 200),
      bw: numVal('#relief-blank-width', 200), bh: numVal('#relief-blank-height', 200),
      ox: numVal('#relief-offset-x', 0), oy: numVal('#relief-offset-y', 0)
    };
  }
  function setOffset(x, y) {
    $('#relief-offset-x').value = x;
    $('#relief-offset-y').value = y;
  }
  var lastRelief = null, reliefEdits = 0;
  function dropRelief() {
    reliefEdits++;
    if (!lastRelief) return;
    lastRelief = null;
    resultCard.hidden = true;
    statusEl.textContent = t('results.again');
    emit('direct');
  }
  function drawReliefLayout() {
    var g = reliefGeom();
    g.zones = reliefKeepouts;
    g.img = dataUrl;
    g.labels = { origin: t('preview.origin_label'), operator: t('preview.operator') };
    window.BoardcamReliefLayout.render($('#relief-layout'), g, function (x, y) { dropRelief(); setOffset(x, y); }, function (i, z) {
      dropRelief();
      reliefKeepouts = reliefKeepouts.slice();
      reliefKeepouts[i] = z;
      renderReliefKeepouts();
      drawReliefLayout();
    }, function (box) {
      dropRelief();
      reliefKeepouts = window.BoardcamKeepouts.addDrawn(reliefKeepouts, box);
      renderReliefKeepouts();
      drawReliefLayout();
    });
  }
  function renderReliefKeepouts() {
    window.BoardcamKeepouts.renderEditor($('#relief-keepouts'), reliefKeepouts, function (list) {
      dropRelief();
      reliefKeepouts = list;
      drawReliefLayout();
    });
  }
  ['#relief-width', '#relief-height', '#relief-blank-width', '#relief-blank-height',
   '#relief-offset-x', '#relief-offset-y'].forEach(function (sel) {
    $(sel).addEventListener('input', drawReliefLayout);
  });
  ['input', 'change'].forEach(function (ev) { $('#tab-relief').addEventListener(ev, dropRelief); });
  $('#relief-center').addEventListener('click', function () {
    dropRelief();
    var g = reliefGeom();
    var c = window.BoardcamReliefLayout.clampOffset((g.bw - g.w) / 2, (g.bh - g.h) / 2, g.w, g.h, g.bw, g.bh);
    setOffset(Math.round(c.x * 2) / 2, Math.round(c.y * 2) / 2);
    drawReliefLayout();
  });
  renderReliefKeepouts();
  drawReliefLayout();

  function showReliefResult(res) {
    lastRelief = res;
    statusEl.textContent = t('relief.done');
    resultCard.hidden = false;

    $('#relief-depth-img').src = 'data:image/png;base64,' + res.depth_png;
    $('#relief-relief-img').src = 'data:image/png;base64,' + res.relief_png;
    $('#relief-machined-img').src = 'data:image/png;base64,' + res.machined_png;

    var s = res.summary || {};
    $('#relief-summary').innerHTML =
      '<p>' + t('relief.summaryDims', { w: s.width, h: s.height }) + '</p>' +
      '<p>' + t('relief.summaryBlank', { w: s.blank_width, h: s.blank_height, x: s.offset_x, y: s.offset_y }) + '</p>' +
      (s.keepouts ? '<p>' + t('relief.summaryKeepouts', { n: s.keepouts }) + '</p>' : '') +
      '<p>' + t('relief.summaryMaxDepth', { d: s.max_depth }) + '</p>' +
      '<p>' + t('relief.summaryRoughTool', { tool: s.rough_tool }) + '</p>' +
      '<p>' + t('relief.summaryTool', { tool: s.finish_tool }) + '</p>' +
      '<p>' + t('relief.summaryDetail', { d: s.detail_mm }) + '</p>' +
      '<p>' + t('relief.summaryTime', { m: s.est_time_min }) + '</p>' +
      '<p>' + t('relief.summaryLines', { n: s.nc_lines }) + '</p>';

    var warnEl = $('#relief-warnings');
    var warnings = res.warnings || [];
    warnEl.innerHTML = warnings.length
      ? '<p><strong>' + t('relief.warnings') + '</strong></p>' + warnings.map(function (w) { return '<p>' + t(w.code, w.params) + '</p>'; }).join('')
      : '';

    var errEl = $('#relief-errors');
    var errors = res.errors || [];
    errEl.innerHTML = errors.length
      ? '<p><strong>' + t('relief.errors') + '</strong></p>' + errors.map(function (e) { return '<p>' + t(e.code, e.params) + '</p>'; }).join('')
      : '';

    $('#relief-download-stl').setAttribute('href', res.download.stl);
    $('#relief-download-rough-nc').setAttribute('href', res.download.rough_nc);
    $('#relief-download-finish-nc').setAttribute('href', res.download.finish_nc);
    $('#relief-download-rough-nc').dataset.href = res.download.rough_nc;
    $('#relief-download-finish-nc').dataset.href = res.download.finish_nc;
    gateRun($('#relief-banner'), [$('#relief-download-rough-nc'), $('#relief-download-finish-nc')], res.safe !== false);
    $('#relief-preview').textContent = res.preview + '\n...';
    emit('direct');
  }

  BoardcamI18n.onLangChange(function () {
    renderReliefKeepouts();
    drawReliefLayout();
    if (lastRelief) showReliefResult(lastRelief);
  });

  generateBtn.addEventListener('click', async function () {
    setErr(errorEl, '');
    if (window.BoardcamKeepouts.errors(reliefKeepouts).length) {
      setErr(errorEl, t('keepouts.fixFirst'));
      return;
    }
    if (badNumber($('#tab-relief'))) return;
    var geom = reliefGeom();
    statusEl.textContent = t('relief.generating');
    generateBtn.disabled = true;
    try {
      var payload = {
        image: dataUrl,
        width: geom.w,
        height: geom.h,
        max_depth: parseFloat($('#relief-max-depth').value),
        stock_thickness: parseFloat($('#relief-stock-thickness').value),
        contrast: parseFloat($('#relief-contrast').value),
        invert: $('#relief-invert').checked,
        blur: parseFloat($('#relief-blur').value),
        edge_crop: parseInt($('#relief-edge-crop').value, 10),
        blank_width: geom.bw,
        blank_height: geom.bh,
        offset_x: geom.ox,
        offset_y: geom.oy,
        keepouts: reliefKeepouts,
        rough: {
          tool: $('#relief-rough-tool').value,
          allowance: parseFloat($('#relief-rough-allowance').value)
        },
        finish: {
          tool: $('#relief-finish-tool').value
        },
        raster_angle: parseInt($('#relief-raster-angle').value, 10) || 0
      };
      var asked = reliefEdits, res = await api('POST', '/api/relief', payload);
      if (asked !== reliefEdits) { statusEl.textContent = t('results.again'); return; }
      showReliefResult(res);
      reveal(resultCard, 'start');
    } catch (e) {
      setErr(errorEl, t('relief.error', { msg: e.message }));
      statusEl.textContent = '';
    } finally {
      generateBtn.disabled = !dataUrl;
    }
  });

  resetImage();
}


/* ---------- старт ---------- */
async function init() {
  $all('.tab').forEach(function (b) { b.addEventListener('click', function () { showTab(b.getAttribute('data-tab')); }); });
  initJobs(); initLibrary(); initRuns(); initSurface(); initSketch(); initRelief(); initSheet();
  await Promise.all([loadDoctor(), loadShapes(), loadLibrary()]);
  loadSurfaceTools();
  loadReliefTools();
  await loadJobs();
  startShapeWatcher();
  emit('ready');
}
/* То, чем пользуется новый вид: логика и проверки остаются здесь. */
window.BoardcamApp = {
  state: state, h: h, plan: planJob, generate: generateJob, save: saveJob, payload: jobPayload, gateRun: gateRun,
  showTab: showTab, openRun: openRun, loadRuns: loadRuns, msgLine: msgLine, verdictLabel: verdictLabel, roleLabel: roleLabel,
  minutes: minutes, normalize: normalizeJob, api: api, previewUrl: previewUrl, ask: ask, badNumber: badNumber, emit: emit, localized: localized, noMaterial: noMaterial,
  guard: function (f) { replaceJob = f; },
  restore: function (job) { state.job = normalizeJob(job); hideResults(); fillEditor(); renderJobList(); }
};
document.addEventListener('DOMContentLoaded', function () {
  BoardcamI18n.onLangChange(reRenderTranslatables);
  BoardcamI18n.init().then(start).catch(start);
  function start() {
    initLangSwitcher();
    initShapeImport();
    init().catch(function (e) { setErr($('#global-error'), t('errors.startup', { msg: e.message })); });
  }
});
})();
