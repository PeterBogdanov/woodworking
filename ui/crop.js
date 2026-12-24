/* Crop frame over a photo preview. The box is in fractions of the picture: {x0, y0, x1, y1}. */
(function (global) { 'use strict';

var MIN = 0.05;                       // the smallest side of the frame
var FULL_SIDE = 3200, SENT_SIDE = 1600;

function full() { return { x0: 0, y0: 0, x1: 1, y1: 1 }; }
function isFull(b) { return b.x0 <= 0 && b.y0 <= 0 && b.x1 >= 1 && b.y1 >= 1; }
function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }

/* mode: 'move', or the corner that is dragged: 'nw', 'ne', 'sw', 'se' */
function dragged(box, mode, dx, dy) {
  var b = { x0: box.x0, y0: box.y0, x1: box.x1, y1: box.y1 };
  if (mode === 'move') {
    dx = clamp(dx, -b.x0, 1 - b.x1); dy = clamp(dy, -b.y0, 1 - b.y1);
    return { x0: b.x0 + dx, y0: b.y0 + dy, x1: b.x1 + dx, y1: b.y1 + dy };
  }
  if (mode.indexOf('w') >= 0) b.x0 = clamp(b.x0 + dx, 0, b.x1 - MIN); else b.x1 = clamp(b.x1 + dx, b.x0 + MIN, 1);
  if (mode.indexOf('n') >= 0) b.y0 = clamp(b.y0 + dy, 0, b.y1 - MIN); else b.y1 = clamp(b.y1 + dy, b.y0 + MIN, 1);
  return b;
}

/* Frame drawn from one point to another; null when it is only a tap. */
function drawn(a, c) {
  var b = { x0: clamp(Math.min(a.x, c.x), 0, 1), y0: clamp(Math.min(a.y, c.y), 0, 1),
            x1: clamp(Math.max(a.x, c.x), 0, 1), y1: clamp(Math.max(a.y, c.y), 0, 1) };
  return b.x1 - b.x0 < MIN || b.y1 - b.y0 < MIN ? null : b;
}

function fit(w, h, side) {
  var k = Math.min(1, side / Math.max(w, h));
  return { w: Math.max(1, Math.round(w * k)), h: Math.max(1, Math.round(h * k)) };
}

function pixels(box, w, h) {
  var x = Math.round(box.x0 * w), y = Math.round(box.y0 * h);
  return { x: x, y: y, w: Math.max(1, Math.round(box.x1 * w) - x), h: Math.max(1, Math.round(box.y1 * h) - y) };
}

function canvasOf(size) {
  var c = document.createElement('canvas');
  c.width = size.w; c.height = size.h;
  var ctx = c.getContext('2d');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, size.w, size.h);
  return { el: c, ctx: ctx };
}

/* The framed part as a JPEG data URL. The canvas keeps only pixels, so the place of shooting never leaves the browser.
   The whole photo is drawn first: that turns it upright by EXIF before the frame is cut out. */
function cut(img, box) {
  var size = fit(img.naturalWidth || img.width, img.naturalHeight || img.height, FULL_SIDE);
  var whole = canvasOf(size);
  whole.ctx.drawImage(img, 0, 0, size.w, size.h);
  var p = pixels(box, size.w, size.h), to = fit(p.w, p.h, SENT_SIDE);
  var part = canvasOf(to);
  part.ctx.drawImage(whole.el, p.x, p.y, p.w, p.h, 0, 0, to.w, to.h);
  return part.el.toDataURL('image/jpeg', 0.92);
}

/* The picture turned counter-clockwise by 0, 90, 180 or 270 degrees, as the server turns it before tracing. */
function turned(img, deg) {
  var side = deg % 180 !== 0, w = img.width, h = img.height;
  var c = canvasOf(side ? { w: h, h: w } : { w: w, h: h });
  c.ctx.translate(c.el.width / 2, c.el.height / 2);
  c.ctx.rotate(-deg * Math.PI / 180);
  c.ctx.drawImage(img, -w / 2, -h / 2);
  return c.el.toDataURL('image/jpeg', 0.92);
}

/* Closed polygon [[x, y], ...] as the data of an SVG path. */
function path(pts) { return pts.length ? 'M' + pts.map(function (p) { return p[0] + ' ' + p[1]; }).join('L') + 'Z' : ''; }

/* stage: positioned element that wraps the picture tightly. -> {box(), reset()} */
function mount(stage, onChange) {
  var box = full(), drag = null;
  var frame = document.createElement('div');
  frame.className = 'crop-frame';
  ['nw', 'ne', 'sw', 'se'].forEach(function (c) {
    var grip = document.createElement('span');
    grip.className = 'crop-grip crop-' + c;
    grip.setAttribute('data-corner', c);
    frame.appendChild(grip);
  });
  stage.appendChild(frame);

  function show(b) {
    box = b;
    frame.style.left = b.x0 * 100 + '%'; frame.style.top = b.y0 * 100 + '%';
    frame.style.width = (b.x1 - b.x0) * 100 + '%'; frame.style.height = (b.y1 - b.y0) * 100 + '%';
    if (onChange) onChange(isFull(b));
  }
  function at(e) {
    var r = stage.getBoundingClientRect();
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  }
  stage.addEventListener('pointerdown', function (e) {
    if (drag || e.button) return;
    e.preventDefault();
    var p = at(e), corner = e.target.getAttribute && e.target.getAttribute('data-corner');
    var inside = p.x > box.x0 && p.x < box.x1 && p.y > box.y0 && p.y < box.y1;
    // a full frame has nowhere to move, so a drag inside it draws a new one
    drag = { id: e.pointerId, from: p, box: box, mode: corner || (inside && !isFull(box) ? 'move' : 'draw') };
    stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener('pointermove', function (e) {
    if (!drag || e.pointerId !== drag.id) return;
    var p = at(e);
    show(drag.mode === 'draw' ? drawn(drag.from, p) || drag.box
                              : dragged(drag.box, drag.mode, p.x - drag.from.x, p.y - drag.from.y));
  });
  function end(e) { if (drag && e.pointerId === drag.id) drag = null; }
  stage.addEventListener('pointerup', end);
  stage.addEventListener('pointercancel', end);
  show(box);
  return { box: function () { return box; }, reset: function () { drag = null; show(full()); } };
}

var api = { full: full, isFull: isFull, dragged: dragged, drawn: drawn, fit: fit, pixels: pixels, cut: cut,
            turned: turned, path: path, mount: mount };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
global.BoardcamCrop = api;
})(typeof window !== 'undefined' ? window : globalThis);
