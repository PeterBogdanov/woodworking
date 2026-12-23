/* ui/drawing.js — what the new look adds to the drawing: dimension lines over the top view, the section
   under it and the list of clamps. new.js places the nodes and calls draw() after every change.
   The state of a clamp is the answer of the server (POST /api/clamps, the check of the plan) and is shown only
   for the parameters it was given for; there is no geometry of clamps here. */
(function () {
'use strict';

var NS = 'http://www.w3.org/2000/svg', t = window.t;
var NOTES_BELOW = 38;      // preview units below the blank taken by "X0Y0" and "operator side", see preview/topview.py
var SECTION_HEIGHT = 84;   // px, the most the thickness takes on the screen

/* state of a clamp -> icon, color */
var LOOK = { free: ['i-ok', 'ok'], bridge: ['i-warning', 'warn'], part: ['i-stop', 'bad'], edge: ['i-stop', 'bad'],
             engrave: ['i-stop', 'bad'], unknown: ['i-warning', 'plain'] };
var LABEL = { free: 'drawing.clamp.free', bridge: 'drawing.clamp.bridge', part: 'drawing.clamp.part', edge: 'drawing.clamp.edge',
              engrave: 'drawing.clamp.engrave', unknown: 'drawing.clamp.unknown' };

function $(sel, from) { return (from || document).querySelector(sel); }
function clear(node) { node.textContent = ''; return node; }
function num(v) { return typeof v === 'number' && isFinite(v) ? Math.round(v * 10) / 10 : '—'; }    // t() writes numbers the local way
function local(v) { return new Intl.NumberFormat(window.BoardcamI18n.getLang()).format(num(v)); }
function s(tag, attrs, text) {
  var node = document.createElementNS(NS, tag);
  Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
  if (text !== undefined) node.textContent = text;
  return node;
}
function line(x1, y1, x2, y2, cls) { return s('line', { x1: x1, y1: y1, x2: x2, y2: y2, class: cls }); }
function why(e) {
  var err = e.data && e.data.error;
  return err && err.code ? t(err.code, err.params) : e.message;
}

/* opt: icon(id) -> node, step() -> id of the step on the screen, editor: <details> with the fields of the clamps */
window.BoardcamDrawing = function (opt) {
  var app = window.BoardcamApp, state = app.state, h = app.h, K = window.BoardcamKeepouts;
  var job = null, serial = 0;            // serial: the library or the file of the shape changed, old answers are void

  document.addEventListener('boardcam', function (e) { if (e.detail === 'sources') serial++; });

  /* ---------- clamps ---------- */
  var clamps = h('div', { class: 'n-clamps' });
  var answer = null, asking = false, askTimer = null;

  function zones() { return state.job.options.keepouts || []; }
  function keyNow() {
    var p = app.payload();
    delete p.name; delete p.notes;
    return serial + JSON.stringify(p);
  }
  /* The number of parts goes into the job when its field is left; until then the screen shows another number. */
  function typing() { return $('#job-count').value !== String(state.job.options.count); }
  function current() { return answer && !typing() && answer.key === keyNow() ? answer : null; }
  function stateOf(i, now, broken) {
    var c = now && now.res && now.res.clamps[i], id = zones()[i].id || 'zone' + (i + 1);
    if (!c || c.id !== id || !LOOK[c.state]) return 'unknown';
    return broken && (c.state === 'free' || c.state === 'bridge') ? 'unknown' : c.state;
  }

  function checkSoon() {
    clearTimeout(askTimer);
    if (opt.step() !== 'blank' || !zones().length || asking || current() || typing() || K.errors(zones()).length) return;
    askTimer = setTimeout(ask, 400);
  }
  function ask() {
    if (!state.job || asking) return;
    var key = keyNow(), body = Object.assign(app.payload(), { name: 'job', notes: '' });
    asking = true;
    app.api('POST', '/api/clamps', body).then(function (res) {
      if (!res || !Array.isArray(res.clamps)) throw new Error(t('common.serverRefused'));
      answer = { key: key, res: res };
    }).catch(function (e) { answer = { key: key, failed: why(e) }; }).then(function () { asking = false; opt.refresh(); });
  }

  function sizeOf(z) {
    var b = K.bbox(z), size = { w: num(b.x1 - b.x0), h: num(b.y1 - b.y0), d: num(2 * z.r), z: num(z.z) };
    return t(z.kind === 'circle' ? 'drawing.clamp.round' : 'drawing.clamp.size', size);
  }
  function edit(i) {
    opt.editor.open = true;
    var card = opt.editor.querySelectorAll('.ko-card')[i], input = card && $('.ko-num', card);
    if (input) input.focus();
  }
  function drawClamps(r) {
    var now = current(), broken = r.status === 'bad', invalid = K.errors(zones()).length > 0, open = 0;
    clear(clamps);
    zones().forEach(function (z, i) {
      var st = stateOf(i, now, broken);
      if (st === 'unknown') open++;
      clamps.appendChild(h('button', { type: 'button', class: 'n-clamp', 'data-state': st, title: t('drawing.clamp.edit'), onclick: function () { edit(i); } }, [
        opt.icon('i-clamp'),
        h('span', { class: 'n-name' }, [h('b', { text: z.id || String(i + 1) }), h('small', { text: sizeOf(z) })]),
        h('span', { class: 'n-state ' + LOOK[st][1] }, [opt.icon(LOOK[st][0]), h('span', { text: t(LABEL[st]) })])]));
    });
    if (!zones().length) return;
    var text = invalid ? t('drawing.clamp.fix') : !now ? t('drawing.clamp.checking') : now.failed ? t('drawing.clamp.failed', { why: now.failed }) :
      !open ? '' : t(broken ? 'drawing.clamp.bad' : 'drawing.clamp.refused');
    if (text) clamps.appendChild(h('p', { class: 'hint n-why', text: text }));
    if (!now) return;
    if (now.failed) {
      clamps.appendChild(h('button', { type: 'button', class: 'btn small', text: t('drawing.clamp.again'), onclick: function () { answer = null; opt.refresh(); } }));
      return;
    }
    now.res.refusals.concat(now.res.notes).forEach(function (m) { clamps.appendChild(app.msgLine(m)); });
  }

  /* ---------- the line of the section and the dimension lines: an overlay in screen pixels ---------- */
  var y = null;                          // mm from the front edge; null: the middle, the server says where it is
  var cut = null, loading = false, cutTimer = null;
  var dims = s('g'), cutLine = s('line', { class: 'n-cutline' });
  var grip = s('g', { class: 'n-grip', tabindex: '0', role: 'slider', 'aria-valuemin': '0' });
  grip.appendChild(s('circle', { r: 16, class: 'n-grip-hit' }));
  grip.appendChild(s('circle', { r: 9 }));
  grip.appendChild(s('path', { d: 'M-3.5 -2L0 -5.5L3.5 -2M-3.5 2L0 5.5L3.5 2' }));
  var over = s('svg', { class: 'n-over' });
  [dims, cutLine, grip].forEach(function (n) { over.appendChild(n); });

  function preview() {
    var svg = $('#job-preview svg'), m = svg && svg.getScreenCTM && svg.getScreenCTM();
    var size = ((svg && svg.getAttribute('data-blank')) || '').split(' ').map(Number);
    var v = ['k', 'x0', 'y0'].map(function (a) { return svg ? parseFloat(svg.getAttribute('data-mm-' + a)) : NaN; });
    if (!m || size.length !== 3 || !size.concat(v).every(isFinite)) return null;
    return { svg: svg, m: m, w: size[0], h: size[1], k: v[0], x0: v[1], y0: v[2] };
  }
  /* What the clamps take on the drawing, with their labels: the dimension lines stay outside of it. */
  function zoneBox(svg) {
    var g = $('.rl-zones', svg), b = g && g.getBBox && g.firstChild ? g.getBBox() : null;
    return b && (b.width || b.height) ? b : null;
  }
  /* The section belongs to the shape of the part; on the other steps the line would lie over the clamps. */
  function cutting() { return opt.step() === 'part'; }
  function cutY(p) { return Math.min(y !== null ? y : cut && cut.res && cut.key === cutKey() ? cut.res.y : p.h / 2, p.h); }
  function drawOver() {
    var p = preview(), box = over.getBoundingClientRect();
    clear(dims);
    over.setAttribute('class', 'n-over' + (p && box.width ? '' : ' n-off'));
    cutLine.style.display = grip.style.display = cutting() ? '' : 'none';
    if (!p || !box.width) return;
    function X(v) { return p.m.a * v + p.m.e - box.left; }
    function Y(v) { return p.m.d * v + p.m.f - box.top; }
    var left = X(p.x0), right = X(p.x0 + p.w * p.k), top = Y(p.y0 - p.h * p.k), bottom = Y(p.y0), z = zoneBox(p.svg);
    var below = Math.min(Math.max(Y(p.y0 + NOTES_BELOW), z ? Y(z.y + z.height) : 0) + 14, box.height - 10);
    var aside = Math.max(Math.min(left, z ? X(z.x) : left) - 22, 12);
    var gap = 8 * p.m.a;                 // clear of the dot at X0Y0
    var from = Math.min(Math.max(bottom + gap, z ? Y(z.y + z.height) + 2 : 0), below), to = Math.max(Math.min(left - gap, z ? X(z.x) - 2 : left), aside);
    [line(left, from, left, below + 5, 'n-dim'), line(right, from, right, below + 5, 'n-dim'),
     line(left, below, right, below, 'n-dim'), line(to, top, aside - 5, top, 'n-dim'),
     line(to, bottom, aside - 5, bottom, 'n-dim'), line(aside, top, aside, bottom, 'n-dim'),
     s('text', { x: (left + right) / 2, y: below, class: 'n-dim-text' }, t('drawing.dimX', { v: num(p.w) })),
     s('text', { transform: 'translate(' + aside + ' ' + (top + bottom) / 2 + ') rotate(-90)', class: 'n-dim-text' }, t('drawing.dimY', { v: num(p.h) }))
    ].forEach(function (n) { dims.appendChild(n); });
    var at = cutY(p), py = Y(p.y0 - at * p.k), px = Math.min(Math.max(right, z ? X(z.x + z.width) : right) + 24, box.width - 18);
    [['x1', left - 10], ['x2', px - 9], ['y1', py], ['y2', py]].forEach(function (a) { cutLine.setAttribute(a[0], a[1]); });
    grip.setAttribute('transform', 'translate(' + px + ' ' + py + ')');
    grip.setAttribute('aria-label', t('drawing.moveCut'));
    grip.setAttribute('aria-valuemax', num(p.h));
    grip.setAttribute('aria-valuenow', num(at));
    if (document.activeElement !== field) field.value = num(at);
  }

  function moveTo(v) {
    var p = preview();
    if (!p || !isFinite(v)) return;
    y = Math.min(Math.max(Math.round(v), 0), p.h);
    drawOver();
    drawCut();
    loadCut();
  }
  var dragging = false;
  grip.addEventListener('pointerdown', function (e) {
    if (e.button) return;
    e.preventDefault();
    grip.focus();
    dragging = true;
    try { grip.setPointerCapture(e.pointerId); } catch (err) { /* moves only while the pointer is over it */ }
  });
  grip.addEventListener('pointermove', function (e) {
    var p = dragging && preview();
    if (p) moveTo((p.y0 - (e.clientY - p.m.f) / p.m.d) / p.k);
  });
  ['pointerup', 'pointercancel'].forEach(function (name) { grip.addEventListener(name, function () { dragging = false; }); });
  grip.addEventListener('keydown', function (e) {
    var p = preview(), by = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 10, PageDown: -10 }[e.key];
    if (!p || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'Home' || e.key === 'End') by = e.key === 'Home' ? -p.h : p.h;
    if (!by) return;
    e.preventDefault();
    moveTo(cutY(p) + by);
  });

  /* ---------- the section ---------- */
  var field = h('input', { type: 'number', min: 0, step: 1, 'data-i18n-aria-label': 'drawing.moveCut' });
  field.addEventListener('input', function () { if (field.value !== '') moveTo(Number(field.value)); });
  field.addEventListener('change', function () { var p = preview(); if (p) field.value = num(cutY(p)); });
  // The height is always the same: an empty box would let the top view grow, and the scale is taken from it.
  var PAD = 8, picture = h('div', { class: 'n-cut-picture', style: 'min-height:' + (SECTION_HEIGHT + 2 * PAD) + 'px' }), note = h('p', { class: 'hint' });
  var section = h('div', { class: 'n-cut' }, [
    h('label', {}, [h('span', { 'data-i18n': 'drawing.section' }), field, h('span', { 'data-i18n': 'drawing.sectionScale' })]), picture, note]);

  /* The section is built from the parameters of the top view; engravings are not drawn, so they are not sent. */
  function cutKey() {
    var url = app.previewUrl();
    return url && url.replace('/api/preview.svg?', '/api/section?').replace(/&engrave=[^&]*/, '') + '#' + serial;
  }
  function loadCut() {
    var key = cutKey();
    if (!key || !section.clientWidth || loading || (cut && cut.key === key && cut.y === y)) return;
    clearTimeout(cutTimer);
    cutTimer = setTimeout(function () { fetchCut(cutKey(), y); }, cut && cut.key === key ? 0 : 450);     // after the top view
  }
  function fetchCut(key, at) {
    if (!key || loading) return;
    loading = true;
    app.api('GET', key.split('#')[0] + (at === null ? '' : '&section_y=' + at)).then(
      function (res) { cut = { key: key, y: at, res: res }; }, function (e) { cut = { key: key, y: at, failed: why(e) }; }
    ).then(function () { loading = false; if (state.job) { drawOver(); drawCut(); loadCut(); } });
  }
  function drawCut() {
    var key = cutKey(), c = cut && cut.key === key ? cut : null, width = picture.clientWidth;
    clear(picture);
    section.hidden = !key || !cutting();
    note.textContent = !c ? t('drawing.sectionWait') : c.failed ? t('drawing.sectionFailed', { why: c.failed }) :
      (c.res.part.length ? '' : t('drawing.sectionMissed') + ' ') + t('drawing.sectionNote');
    if (!c || c.failed || !width) return;
    var d = c.res, up = Math.max(d.top, 0), xs = d.part.reduce(function (a, p) { return a.concat(p.map(function (q) { return q[0]; })); }, [0, d.size[0]]);
    var x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs);
    // One scale for both axes, that of the top view, and exactly under it; smaller only when the board is too thick for the box.
    var p = preview(), most = Math.min((width - 64) / (x1 - x0), SECTION_HEIGHT / (d.thick + up));
    var k = p ? Math.min(p.k * p.m.a, most) : most;
    var left = p ? p.m.a * (p.x0 + p.w * p.k / 2) + p.m.e - picture.getBoundingClientRect().left - d.size[0] * k / 2 : 1;
    function X(v) { return left + v * k; }
    function Z(v) { return PAD + (up - v) * k; }
    var svg = s('svg', { role: 'img', class: c.y === y ? '' : 'n-old', 'aria-label': t('drawing.sectionOf', { y: num(d.y), levels: d.levels.map(local).join('; ') || '—', z: num(d.thick) }) });
    d.blank.forEach(function (b) {
      svg.appendChild(s('rect', { class: 'n-cut-blank', x: X(b[0]), y: Z(d.top), width: (b[1] - b[0]) * k, height: Math.max(d.thick + d.top, 0) * k }));
    });
    d.part.forEach(function (p) {
      svg.appendChild(s('path', { class: 'n-cut-part', d: 'M' + p.map(function (q) { return X(q[0]).toFixed(2) + ' ' + Z(q[1]).toFixed(2); }).join('L') + 'Z' }));
    });
    var last = -Infinity, end = X(x1);
    (d.top > 0 ? [d.top] : []).concat([0], d.levels.map(function (v) { return -v; }), [-d.thick]).forEach(function (v) {
      var at = Z(v), text = last = Math.max(at, last + 14);      // labels of close depths are moved apart
      svg.appendChild(s('path', { class: 'n-dim', d: 'M' + (end + 3) + ' ' + at + 'h7L' + (end + 20) + ' ' + text + 'h4' }));
      svg.appendChild(s('text', { class: 'n-dim-text n-level', x: end + 28, y: text }, (v < 0 ? '\u2212' : v > 0 ? '+' : '') + local(Math.abs(v))));
    });
    svg.setAttribute('width', width);
    svg.setAttribute('height', SECTION_HEIGHT + 2 * PAD);
    picture.appendChild(svg);
  }

  if (window.ResizeObserver) new window.ResizeObserver(function () { if (state.job) { drawOver(); drawCut(); loadCut(); } }).observe(over);

  return {
    overlay: over, section: section, clamps: clamps,
    draw: function (r) {
      if (state.job !== job) {
        job = state.job;
        y = answer = null;
        opt.editor.open = !zones().length;
      }
      drawClamps(r);
      checkSoon();
      drawOver();
      drawCut();
      loadCut();
    }
  };
};
})();
