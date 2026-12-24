/* ui/laser.js — the Laser tab: cut, lines, fill and the test grid. The server makes the program and checks it;
   the page only collects the fields. Power and speed have no default: the page must not look like it knows them. */
(function () {
'use strict';
var app = window.BoardcamApp, I = window.BoardcamI18n, h = app.h, t = I.t;
function $(id) { return document.getElementById('laser-' + id); }
var tab = document.getElementById('tab-laser');
if (!tab) return;

var info = null, zones = [], art = null, result = null, edits = 0;

function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }
function error(msg) { $('error').textContent = msg || ''; $('error').hidden = !msg; }
function value(id) { var s = $(id).value.trim(); return s === '' ? null : Number(s); }
function list(id) { return $(id).value.split(/[\s,;]+/).filter(Boolean).map(Number); }
function options(sel, items, keep) {
  var old = keep === undefined ? sel.value : keep;
  clear(sel);
  items.forEach(function (i) { sel.appendChild(h('option', { value: i[0], text: i[1] })); });
  if (items.some(function (i) { return i[0] === old; })) sel.value = old;
}
function byId(items, id) { return items.filter(function (i) { return i.id === id; })[0]; }

/* Fields of another operation or source are hidden and take no part in the check of the numbers. */
function arrange() {
  var op = $('op').value, kind = $('source').value;
  Array.prototype.forEach.call(tab.querySelectorAll('[data-laser]'), function (box) {
    var on = box.getAttribute('data-laser').split(' ').some(function (w) { return w === op || (op !== 'grid' && w === 'src-' + kind); });
    box.hidden = !on;
    Array.prototype.forEach.call(box.querySelectorAll('input, select, button'), function (i) { i.disabled = !on; });
  });
  if (!info) return;
  options($('preset'), [['', t('laser.ui.ownValues')]].concat(info.presets.filter(function (p) { return p.op === op; }).map(function (p) {
    return [p.id, app.localized(p, 'title') + (p.verified ? '' : ' — ' + t('laser.ui.unverified'))];
  })));
  options($('mode'), info.modes.map(function (m) { return [m.id, app.localized(m, 'title')]; }), $('mode').value || 'half');
  var mode = byId(info.modes, $('mode').value);
  $('kerf').placeholder = mode ? String(mode.kerf) : '';
  $('step').placeholder = mode ? String(Math.min.apply(null, mode.spot)) : '';
}

function fillPresetsOfShape() {
  var s = app.state.shapes.filter(function (x) { return x.name === $('shape').value; })[0];
  options($('shape-preset'), [['', t('jobs.noPreset')]].concat(Object.keys(s && s.presets || {}).map(function (p) { return [p, p]; })));
}

async function load() {
  options($('shape'), app.state.shapes.map(function (s) { return [s.name, s.name]; }));
  fillPresetsOfShape();
  try {
    info = await app.api('GET', '/api/laser');
    error('');
    $('w').max = info.limits.blank[0]; $('h').max = info.limits.blank[1];
    $('speed').min = info.limits.speed[0]; $('speed').max = info.limits.speed[1];
  } catch (e) { error(e.message); }
  arrange();
}

function drop() {
  edits++;
  if (!result) return;
  result = null;
  $('result-card').hidden = true;
  $('status').textContent = t('results.again');
  app.emit('direct');
}

function drawBlank() {
  var w = value('w'), d = value('h');
  window.BoardcamReliefLayout.render($('layout'), {
    bw: w > 0 ? w : 200, bh: d > 0 ? d : 200, w: 0, h: 0, relief: false, zones: zones,
    labels: { origin: t('preview.origin_label'), operator: t('preview.operator') }
  }, null, function (i, z) { zones = zones.slice(); zones[i] = z; zonesChanged(); },
  function (box) { zones = window.BoardcamKeepouts.addDrawn(zones, box); zonesChanged(); });
}
function drawZones() {
  window.BoardcamKeepouts.renderEditor($('keepouts'), zones, function (all) { zones = all; drop(); drawBlank(); });
}
function zonesChanged() { drop(); drawZones(); drawBlank(); }

function payload() {
  var op = $('op').value, kind = $('source').value;
  var out = { op: op, blank: [value('w'), value('h'), value('z')], mode: $('mode').value, passes: value('passes'), keepouts: zones,
              source: {}, material: $('material').value.trim() };
  if (value('x') !== null) out.source.x = value('x');
  if (value('y') !== null) out.source.y = value('y');
  if (op === 'grid') {
    out.grid = { powers: list('powers'), speeds: list('speeds'), cell: value('cell'), gap: value('gap'),
                 squares: ['fill', 'cut'].filter(function (s) { return $('square-' + s).checked; }) };
  } else {
    out.power = value('power'); out.speed = value('speed');
    if ($('preset').value) out.preset = $('preset').value;
    out.source.kind = kind;
    out.source.angle = value('angle') || 0;
    if (kind === 'text') {
      out.source.text = $('text').value; out.source.size = value('text-size');
      if ($('font').value.trim()) out.source.font = $('font').value.trim();
    } else if (kind === 'art') {
      out.source.file = art && art.file;
      if (value('art-size') !== null) out.source.size = value('art-size');
    } else {
      out.source.shape = $('shape').value;
      if ($('shape-preset').value) out.source.preset = $('shape-preset').value;
    }
  }
  if (op === 'cut') {
    if (value('kerf') !== null) out.kerf = value('kerf');
    if (value('bridges')) out.bridges = { count: value('bridges'), length: value('bridge-length') };
  }
  if (op === 'fill' || op === 'grid') {
    out.fill = { angle: Number($('hatch').value) };
    if (value('step') !== null) out.fill.step = value('step');
  }
  return out;
}

function missing(p) {
  if (p.op === 'grid') return p.grid.squares.length ? null : 'laser.ui.needSquares';
  if (p.source.kind === 'text' && !p.source.text.trim()) return 'laser.ui.needText';
  if (p.source.kind === 'art' && !p.source.file) return 'laser.ui.needFile';
  return p.source.kind === 'shape' && !p.source.shape ? 'laser.ui.needShape' : null;
}

function show() {
  var res = result, s = res.summary, box = clear($('messages')), file = (res.files || [])[0], link = $('download');
  $('status').textContent = '';
  $('result-card').hidden = false;
  $('summary').textContent = t('laser.ui.summary', { total: s.est_time_min, lit: s.beam_min, path: s.path_m }) +
    (s.overscan ? ' ' + t('laser.ui.overscan', { over: s.overscan }) : '');
  res.errors.forEach(function (m) { box.appendChild(app.msgLine({ level: 'error', code: m.code, params: m.params })); });
  if (res.ok) box.appendChild(h('div', { class: 'msg warn', text: t('laser.ui.beforeRun', { mode: app.localized(byId(info.modes, s.mode), 'title') }) }));
  res.warnings.forEach(function (m) { box.appendChild(app.msgLine({ level: 'warn', code: m.code, params: m.params })); });
  $('picture').src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(res.preview_svg);
  $('picture').hidden = false;
  $('code').textContent = res.preview + '\n...';
  link.removeAttribute('href');
  delete link.dataset.href;
  if (file) link.dataset.href = file.url;
  app.gateRun($('banner'), [link], !!(res.ok && res.saved && file));
  app.emit('direct');
}

async function make() {
  error('');
  if (window.BoardcamKeepouts.errors(zones).length) { error(t('keepouts.fixFirst')); return; }
  if (app.badNumber(tab)) return;
  var body = payload(), lack = missing(body), asked = edits;
  if (lack) { error(t(lack)); return; }
  $('status').textContent = t('laser.ui.working');
  $('generate').disabled = true;
  try {
    var res = await app.api('POST', '/api/laser', body);
    if (asked !== edits) { $('status').textContent = t('results.again'); return; }
    result = res;
    show();
  } catch (e) {
    $('status').textContent = '';
    error(e.message);
  } finally { $('generate').disabled = false; }
}

async function upload(file) {
  if (!file) return;
  error('');
  art = null;
  drop();
  $('art-status').textContent = t('import.working');
  try {
    var data = await new Promise(function (done, failed) {
      var r = new FileReader();
      r.onload = function () { done(r.result); };
      r.onerror = failed;
      r.readAsDataURL(file);
    });
    art = await app.api('POST', '/api/artwork', { name: file.name, data: data });
    $('art-size').placeholder = String(art.height);
    $('art-status').textContent = [t('laser.ui.artAdded', { file: art.file, w: art.width, h: art.height })]
      .concat(art.notes.map(function (n) { return t(n.code, n.params); })).join(' ');
  } catch (e) { $('art-status').textContent = e.message; }
}

$('generate').addEventListener('click', make);
$('art-choose').addEventListener('click', function () { $('art-file').click(); });
$('art-file').addEventListener('change', function () { upload(this.files && this.files[0]); this.value = ''; });
['input', 'change'].forEach(function (ev) { tab.addEventListener(ev, function (e) { if (e.target !== $('art-file')) drop(); }); });
['w', 'h'].forEach(function (id) { $(id).addEventListener('input', drawBlank); });
['op', 'source', 'mode'].forEach(function (id) { $(id).addEventListener('change', arrange); });
$('shape').addEventListener('change', fillPresetsOfShape);
$('preset').addEventListener('change', function () {
  var p = info && byId(info.presets, this.value);
  if (!p) return;
  $('mode').value = p.mode; $('power').value = p.power; $('speed').value = p.speed; $('passes').value = p.passes;
  $('z').value = p.thickness;
  var keep = p.id;
  arrange();
  $('preset').value = keep;
});
document.addEventListener('boardcam', function (e) { if (e.detail === 'tab' && app.state.tab === 'laser') load(); });
I.onLangChange(function () {
  arrange(); drawZones(); drawBlank();
  if (result) show();
});
arrange(); drawZones(); drawBlank();
})();
