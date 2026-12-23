/* ui/sheet.js — tab "Sheet": several saved jobs on one blank. Form, layout drawing, requests. */
(function (global) {
'use strict';

var NS = 'http://www.w3.org/2000/svg', KEY = 'boardcam.sheet';

function defaults() {
  return { name: 'sheet', parts: [{ job: '', count: 1 }], blank: [600, 400, 20], gap: 0, rotate: true, programs: 'separate', keepouts: [] };
}
function isNum(v) { return typeof v === 'number' && isFinite(v); }

/* Saved form (JSON text) -> form; anything damaged falls back to the defaults field by field. */
function restore(text) {
  var out = defaults(), s = null;
  try { s = JSON.parse(text); } catch (e) { return out; }
  if (!s || typeof s !== 'object') return out;
  if (typeof s.name === 'string') out.name = s.name;
  if (Array.isArray(s.blank) && s.blank.length === 3 && s.blank.every(isNum)) out.blank = s.blank;
  if (isNum(s.gap)) out.gap = s.gap;
  if (typeof s.rotate === 'boolean') out.rotate = s.rotate;
  if (s.programs === 'single') out.programs = 'single';
  if (Array.isArray(s.keepouts)) out.keepouts = s.keepouts.filter(function (z) { return z && typeof z === 'object'; });
  var parts = (Array.isArray(s.parts) ? s.parts : []).filter(function (p) { return p && typeof p.job === 'string' && isNum(p.count); });
  if (parts.length) out.parts = parts.map(function (p) { return { job: p.job, count: p.count }; });
  return out;
}

/* Form -> request: rows without a job are not sent. */
function request(s) {
  return { name: s.name, parts: s.parts.filter(function (p) { return p.job; }), blank: s.blank, gap: s.gap,
           rotate: s.rotate, programs: s.programs, keepouts: s.keepouts };
}

/* Rings in mm from the front-left corner -> path of an SVG whose Y goes down from the far edge. */
function ringsPath(rings, height) {
  return rings.map(function (ring) {
    return 'M' + ring.map(function (p) { return p[0] + ' ' + (height - p[1]); }).join('L') + 'Z';
  }).join('');
}

function listed(names) {
  var n = {};
  names.forEach(function (x) { n[x] = (n[x] || 0) + 1; });
  return Object.keys(n).map(function (x) { return n[x] > 1 ? x + ' × ' + n[x] : x; }).join(', ');
}

/* opts: root (section of the tab), h, t, api(method, path, body), setErr(node, text), spinner(text), jobs() -> [names],
   storage (localStorage or null), show(answer, seconds): result of a generation, drop(force): it is outdated. */
function create(opts) {
  var h = opts.h, t = opts.t, form = restore(read()), answer = null, busy = false;
  function $(id) { return opts.root.querySelector('#sheet-' + id); }
  function read() { try { return opts.storage.getItem(KEY) || ''; } catch (e) { return ''; } }
  function changed() {
    answer = null;                    // the drawing must not show places of another form
    try { opts.storage.setItem(KEY, JSON.stringify(form)); } catch (e) { /* the form works without a storage */ }
    opts.setErr($('error'), '');
    opts.drop(false);
    draw();
  }

  function thumb(job, names) {
    if (job && names.indexOf(job) < 0) return global.BoardcamThumbs.none(t('errors.job.not_found', { name: job }));
    return global.BoardcamThumbs.job(job);
  }
  function renderParts() {
    var box = $('parts'), names = opts.jobs();
    box.textContent = '';
    form.parts.forEach(function (p, i) {
      var known = [''].concat(names);
      if (known.indexOf(p.job) < 0) known.push(p.job);
      var select = h('select', { onchange: function () { p.job = this.value; row.replaceChild(thumb(p.job, names), row.firstChild); changed(); } }, known.map(function (n) {
        return h('option', { value: n, text: n ? n + (names.indexOf(n) < 0 ? ' (?)' : '') : '—' });
      }));
      select.value = p.job;
      var row = h('div', { class: 'sheet-part' }, [
        thumb(p.job, names),
        h('label', { class: 'sheet-job' }, [h('span', { text: t('sheetjob.job') }), select]),
        h('label', {}, [h('span', { text: t('sheetjob.count') }), h('input', {
          type: 'number', min: 1, max: 99, step: 1, value: p.count,
          onchange: function () { p.count = Math.min(99, Math.max(1, parseInt(this.value, 10) || 1)); this.value = p.count; changed(); }
        })]),
        h('button', { type: 'button', class: 'btn small', text: '×', title: t('common.delete'), onclick: function () {
          form.parts.splice(i, 1);
          if (!form.parts.length) form.parts.push({ job: '', count: 1 });
          renderParts();
          changed();
        } })
      ]);
      box.appendChild(row);
    });
  }
  function renderKeepouts() {
    global.BoardcamKeepouts.renderEditor($('keepouts'), form.keepouts, function (list) { form.keepouts = list; changed(); });
  }
  function setKeepouts(list) { form.keepouts = list; renderKeepouts(); changed(); }

  function draw() {
    var box = $('layout'), X = form.blank[0], Y = form.blank[1];
    global.BoardcamReliefLayout.render(box, {
      bw: X, bh: Y, w: 0, h: 0, relief: false, zones: form.keepouts,
      labels: { origin: t('preview.origin_label'), operator: t('preview.operator') }
    }, null, function (i, z) {
      var list = form.keepouts.slice();
      list[i] = z;
      setKeepouts(list);
    }, function (zone) { setKeepouts(global.BoardcamKeepouts.addDrawn(form.keepouts, zone)); });
    var svg = box.querySelector('svg');
    $('summary').textContent = answer ? t('sheetjob.placed', { n: answer.placed.length, total: answer.total, used: answer.used,
                                                             gap: answer.gap, border: answer.border }) : '';
    if (!svg || !answer) return;
    var g = document.createElementNS(NS, 'g'), size = Math.max(X, Y) / 40;
    g.setAttribute('class', 'sheet-places');
    answer.placed.forEach(function (p) {
      function node(tag, attrs, text) {
        var e = document.createElementNS(NS, tag);
        Object.keys(attrs).forEach(function (k) { e.setAttribute(k, attrs[k]); });
        if (text) e.textContent = text;
        return e;
      }
      var xs = p.outline.map(function (q) { return q[0]; }), ys = p.outline.map(function (q) { return q[1]; });
      var outline = node('path', { 'class': 'sheet-outline', d: ringsPath([p.outline], Y) });
      outline.appendChild(node('title', {}, '#' + p.n + ' ' + p.job + ', ' + p.angle + '°'));
      g.appendChild(outline);
      p.pockets.forEach(function (rings) { g.appendChild(node('path', { 'class': 'sheet-pocket', d: ringsPath(rings, Y) })); });
      g.appendChild(node('text', {
        'class': 'sheet-label', 'text-anchor': 'middle', 'font-size': size,
        x: (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2, y: Y - (Math.min.apply(null, ys) + Math.max.apply(null, ys)) / 2
      }, '#' + p.n + ' ' + p.job));
    });
    svg.insertBefore(g, svg.querySelector('.rl-zones'));
  }

  async function send(action) {
    if (busy) return;
    var body = request(form), sent = JSON.stringify(form), t0 = Date.now(), status = $('status');
    opts.setErr($('error'), '');
    if (!body.parts.length) return opts.setErr($('error'), t('errors.sheet.empty'));
    if (global.BoardcamKeepouts.errors(form.keepouts).length) return opts.setErr($('error'), t('keepouts.fixFirst'));
    setBusy(true);
    status.appendChild(opts.spinner(t(action === 'generate' ? 'generate.working' : 'plan.working')));
    try {
      var res = await opts.api('POST', '/api/sheet/' + action, body);
      var same = sent === JSON.stringify(form);
      if (same) {
        answer = res;
        draw();
        if (res.left.length) opts.setErr($('error'), t('errors.sheet.fit', { list: listed(res.left) }));
      }
      if (action !== 'generate') return;
      if (same) opts.show(res, Math.round((Date.now() - t0) / 1000));
      else opts.drop(true);
    } catch (e) {
      opts.setErr($('error'), e.message);
    } finally {
      status.textContent = '';
      setBusy(false);
    }
  }
  function setBusy(on) { busy = on; $('lay-out').disabled = $('generate').disabled = on; }

  function render() {
    $('name').value = form.name;
    $('gap').value = form.gap;
    ['x', 'y', 'z'].forEach(function (k, i) { $('blank-' + k).value = form.blank[i]; });
    $('rotate').checked = form.rotate;
    $('programs').value = form.programs;
    renderParts();
    renderKeepouts();
    draw();
  }
  $('name').addEventListener('input', function () { form.name = this.value.normalize('NFC').trim().replace(/\s+/g, '_'); changed(); });
  $('gap').addEventListener('input', function () { form.gap = Math.max(0, parseFloat(this.value) || 0); changed(); });
  ['x', 'y', 'z'].forEach(function (k, i) {
    $('blank-' + k).addEventListener('input', function () {
      var v = parseFloat(this.value);
      if (v > 0) { form.blank[i] = v; changed(); }
    });
  });
  $('rotate').addEventListener('change', function () { form.rotate = this.checked; changed(); });
  $('programs').addEventListener('change', function () { form.programs = this.value; changed(); });
  $('add').addEventListener('click', function () { form.parts.push({ job: '', count: 1 }); renderParts(); changed(); });
  $('lay-out').addEventListener('click', function () { send('layout'); });
  $('generate').addEventListener('click', function () { send('generate'); });
  render();
  return { render: render, refreshJobs: renderParts };
}

global.BoardcamSheet = { create: create, restore: restore, request: request, ringsPath: ringsPath, listed: listed };
})(typeof window !== 'undefined' ? window : this);
