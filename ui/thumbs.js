/* ui/thumbs.js — small pictures next to the names of things that have a shape. Every function returns a box of a
   fixed size at once, the picture comes into it later, or an icon with the reason in its title.
   Runs show the preview file of the run. Jobs, shapes and drawings come from /api/thumb.svg: only what is on the
   screen and one at a time, because the server does one thing at a time and a click has to get through.
   Bits and clamps are drawn here from their sizes. */
(function (global) {
'use strict';

var NS = 'http://www.w3.org/2000/svg', BOX = 64;
var script = global.document && global.document.currentScript;
var VERSION = (script && script.src.split('?v=')[1]) || '';

function svg(tag, attrs, children) {
  var e = document.createElementNS(NS, tag);
  Object.keys(attrs).forEach(function (k) { e.setAttribute(k, attrs[k]); });
  (children || []).forEach(function (c) { e.appendChild(c); });
  return e;
}
function holder(cls) {
  var e = document.createElement('span');
  e.className = 'thumb' + (cls ? ' ' + cls : '');
  return e;
}
/* An icon in place of the picture; why - what to say about it, nothing while the picture is on its way.
   The sign of a warning is for what does not work, the sign of a part - for what is merely not there. */
function placeholder(box, why, icon) {
  box.textContent = '';
  box.appendChild(svg('svg', { 'class': 'ic', 'aria-hidden': 'true' }, [svg('use', { href: '/ui/icons.svg?v=' + VERSION + '#' + (icon || (why ? 'i-warning' : 'i-part')) })]));
  if (!why) return box;
  box.title = why;
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', why);
  return box;
}
function picture(box, src, lazy) {
  var img = document.createElement('img');
  img.setAttribute('alt', '');                 // the name is written next to it
  if (lazy) img.setAttribute('loading', 'lazy');
  img.addEventListener('error', function () { placeholder(box, t('thumb.broken')); });
  img.setAttribute('src', src);
  box.textContent = '';
  box.title = '';
  box.removeAttribute('role');
  box.removeAttribute('aria-label');
  box.appendChild(img);
  return box;
}

/* ---------- drawn by the server ---------- */
var known = {};             // address -> { src } or { error }; old: true - shown, but asked again
var waiting = [], busy = false, watcher = null;

function fromServer(query) {
  var box = placeholder(holder()), url = '/api/thumb.svg?' + query;
  box.setAttribute('data-thumb', url);
  if (known[url]) fill(box, known[url]);
  if (!known[url] || known[url].old) whenSeen(box);
  return box;
}
function fill(box, answer) {
  if (answer.src) picture(box, answer.src); else placeholder(box, answer.error);
}
function whenSeen(box) {
  if (!global.IntersectionObserver) return ask(box);
  watcher = watcher || new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (!e.isIntersecting) return;
      watcher.unobserve(e.target);
      ask(e.target);
    });
  });
  watcher.observe(box);
}
function ask(box) {
  if (waiting.indexOf(box) < 0) waiting.push(box);
  next();
}
function next() {
  if (busy) return;
  waiting = waiting.filter(function (b) { return b.isConnected !== false; });     // lists are drawn anew, old rows are gone
  if (!waiting.length) return;
  var url = waiting[0].getAttribute('data-thumb');
  busy = true;
  load(url).then(function (answer) {
    known[url] = answer;
    waiting = waiting.filter(function (b) {
      if (b.getAttribute('data-thumb') !== url) return true;
      fill(b, answer);
      return false;
    });
    busy = false;
    next();
  });
}
function load(url) {
  return fetch(url, { headers: { 'Accept-Language': BoardcamI18n.getLang() } }).then(function (r) {
    return r.text().then(function (text) {
      if (r.ok) return { src: 'data:image/svg+xml,' + encodeURIComponent(text) };
      var e = JSON.parse(text).error;
      return { error: t(e.code, e.params) };
    });
  }).catch(function (e) { return { error: t('thumb.broken') + ' ' + e.message, old: true }; });
}
/* A job, a shape or the language has changed: pictures stay on the screen and are asked for again.
   The server knows what is out of date, the rest it answers from its cache. */
function refresh() {
  Object.keys(known).forEach(function (url) { known[url].old = true; });
  Array.prototype.forEach.call(document.querySelectorAll('[data-thumb]'), whenSeen);
}

/* ---------- drawn here ---------- */
var SCALE = 1.6;            // pixels per mm, the same for every bit, so their sizes can be compared
var WIDEST = 30, LONGEST = 50, SHANK = 9;       // pixels: half of the width, length of the flutes, visible part of the shank

function size(v) { v = Number(v); return isFinite(v) && v > 0 ? v : 0; }
/* Half of the profile of the flutes, from the tip up: [distance from the axis, height], mm. */
function profile(tool) {
  var R = size(tool.dia) / 2, c = Math.min(size(tool.corner_r), R), long = size(tool.loc), angle = size(tool.angle) * Math.PI / 180;
  var out = [], last = Math.PI / 2, i, a;
  if (tool.type === 'vee' && angle && angle < Math.PI) {
    out = [[0, 0], [R, R / Math.tan(angle / 2)]];
  } else if (tool.type === 'roundover' && c) {
    for (i = 0; i <= 8; i++) { a = i / 8 * last; out.push([R - c * Math.cos(a), c * Math.sin(a)]); }
  } else if (c) {
    if (tool.type === 'ball' && angle < last) last -= angle;                      // a tapered bit: angle is that of its side
    for (i = 0; i <= 8; i++) { a = i / 8 * last; out.push([R - c + c * Math.sin(a), c - c * Math.cos(a)]); }
    if (tool.type === 'ball' && angle && long > out[8][1]) out.push([Math.max(out[8][0], Math.min(size(tool.shank) / 2, out[8][0] + (long - out[8][1]) * Math.tan(angle))), long]);
  } else {
    out = [[R, 0]];
  }
  var top = out[out.length - 1];
  if (long > top[1]) out.push([top[0], long]);
  return out;
}
function bit(tool) {
  var pts = profile(tool), tip = BOX - 2, axis = BOX / 2, cut = false;
  var half = pts.map(function (p) {
    var x = p[0] * SCALE, y = p[1] * SCALE;
    cut = cut || x > WIDEST || y > LONGEST;
    return [Math.min(x, WIDEST), Math.min(y, LONGEST)];
  });
  function point(side) { return function (p) { return (axis + side * p[0]).toFixed(1) + ' ' + (tip - p[1]).toFixed(1); }; }
  var top = half[half.length - 1][1], shank = Math.min(size(tool.shank) / 2 * SCALE, WIDEST);
  var box = holder();
  box.appendChild(svg('svg', { viewBox: '0 0 ' + BOX + ' ' + BOX, 'aria-hidden': 'true' }, [
    svg('rect', { 'class': 'th-shank', x: (axis - shank).toFixed(1), y: (tip - top - SHANK).toFixed(1), width: (2 * shank).toFixed(1), height: SHANK }),
    svg('path', { 'class': 'th-bit', d: 'M' + half.map(point(-1)).concat(half.slice().reverse().map(point(1))).join('L') + 'Z' })
  ]));
  if (cut) box.title = t('thumb.cut');
  return box;
}
/* list - all the clamps of the table: the largest one fills the box, the others keep their proportion to it. */
function clampSize(c) { return c.kind === 'circle' ? [2 * size(c.r), 2 * size(c.r)] : (c.size || []).map(size); }
function clamp(c, list) {
  var most = Math.max.apply(null, [1].concat.apply([1], list.map(clampSize)));
  var k = Math.min(SCALE, (BOX - 8) / most), s = clampSize(c), w = (s[0] || 0) * k, d = (s[1] || 0) * k;
  var box = holder();
  box.appendChild(svg('svg', { viewBox: '0 0 ' + BOX + ' ' + BOX, 'aria-hidden': 'true' }, [svg('rect', {
    'class': 'th-clamp', x: ((BOX - w) / 2).toFixed(1), y: ((BOX - d) / 2).toFixed(1), width: w.toFixed(1), height: d.toFixed(1),
    rx: c.kind === 'circle' ? (w / 2).toFixed(1) : 2
  })]));
  return box;
}

global.BoardcamThumbs = {
  run: function (r) { return r.preview ? picture(holder('paper'), r.preview, true) : placeholder(holder(), t('thumb.noPicture'), 'i-part'); },
  job: function (name) { return name ? fromServer('job=' + encodeURIComponent(name)) : placeholder(holder()); },
  shape: function (name, preset) {
    return fromServer('shape=' + encodeURIComponent(name) + (preset ? '&preset=' + encodeURIComponent(preset) : ''));
  },
  art: function (file) { return fromServer('art=' + encodeURIComponent(file)); },
  none: function (why) { return placeholder(holder(), why); },
  bit: bit, clamp: clamp, profile: profile, refresh: refresh
};
})(typeof window !== 'undefined' ? window : this);
