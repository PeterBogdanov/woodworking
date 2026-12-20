/* ui/relief_layout.js — SVG top view of the CNC blank with a draggable relief rectangle. */
(function (global) {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';

  function isFin(v) { return typeof v === 'number' && isFinite(v); }
  function num(v) { return isFin(v) ? v : 0; }

  // Clamp relief offset so it stays inside the blank.
  function clampOffset(ox, oy, w, h, bw, bh) {
    var x = num(ox), y = num(oy);
    var maxX = Math.max(0, num(bw) - num(w));
    var maxY = Math.max(0, num(bh) - num(h));
    return {
      x: Math.min(Math.max(x, 0), maxX),
      y: Math.min(Math.max(y, 0), maxY)
    };
  }

  // Integer -> 0 decimals, otherwise 1 decimal.
  function fmt(v) {
    v = num(v);
    return Math.abs(v - Math.round(v)) < 1e-9 ? v.toFixed(0) : v.toFixed(1);
  }

  function el(tag, attrs, text) {
    var e = document.createElementNS(NS, tag), k;
    if (attrs) {
      for (k in attrs) {
        if (Object.prototype.hasOwnProperty.call(attrs, k) && attrs[k] != null) {
          e.setAttribute(k, attrs[k]);
        }
      }
    }
    if (text != null) e.textContent = text;
    return e;
  }

  function render(container, s, onMove) {
    if (!container) return;
    container.innerHTML = '';
    if (!s) return;

    var bw = s.bw, bh = s.bh, w = num(s.w), h = num(s.h);
    if (!isFin(bw) || !isFin(bh) || bw <= 0 || bh <= 0) return;

    var m = 0.04 * Math.max(bw, bh);
    var svg = el('svg', {
      'class': 'rl-svg',
      width: '100%',
      viewBox: (-m) + ' ' + (-m) + ' ' + (bw + 2 * m) + ' ' + (bh + 2 * m),
      preserveAspectRatio: 'xMidYMid meet',
      style: 'max-height:360px;display:block'
    });

    // Blank (stock) rectangle in svg coords.
    svg.appendChild(el('rect', { 'class': 'rl-blank', x: 0, y: 0, width: bw, height: bh }));

    // Clamp keep-out zones; invalid ones are skipped silently.
    var zones = s.zones || [], i, j, z, node, pts, ok, p;
    for (i = 0; i < zones.length; i++) {
      z = zones[i];
      if (!z || typeof z !== 'object') continue;
      node = null;
      if (z.kind === 'rect') {
        if (!isFin(z.x0) || !isFin(z.y0) || !isFin(z.x1) || !isFin(z.y1)) continue;
        var xa = Math.min(z.x0, z.x1), xb = Math.max(z.x0, z.x1);
        var ya = Math.min(z.y0, z.y1), yb = Math.max(z.y0, z.y1);
        node = el('rect', {
          'class': 'rl-zone', x: xa, y: bh - yb, width: xb - xa, height: yb - ya
        });
      } else if (z.kind === 'circle') {
        if (!isFin(z.cx) || !isFin(z.cy) || !isFin(z.r)) continue;
        node = el('circle', { 'class': 'rl-zone', cx: z.cx, cy: bh - z.cy, r: z.r });
      } else if (z.kind === 'polygon') {
        if (!z.points || typeof z.points.length !== 'number' || z.points.length < 3) continue;
        pts = []; ok = true;
        for (j = 0; j < z.points.length; j++) {
          p = z.points[j];
          if (!p || !isFin(p[0]) || !isFin(p[1])) { ok = false; break; }
          pts.push(p[0] + ',' + (bh - p[1]));
        }
        if (!ok) continue;
        node = el('polygon', { 'class': 'rl-zone', points: pts.join(' ') });
      }
      if (!node) continue;
      node.appendChild(el('title', null,
        String(z.id == null ? '' : z.id) + ' \u00b7 ' + fmt(z.z) + ' mm'));
      svg.appendChild(node);
    }

    // Relief rectangle.
    var start = clampOffset(s.ox, s.oy, w, h, bw, bh);
    var cur = { x: start.x, y: start.y };
    var padX = m * 0.15, padY = m * 0.55;
    var fs = m * 0.6;

    var relief = el('rect', {
      'class': 'rl-relief',
      x: cur.x,
      y: bh - cur.y - h,
      width: w,
      height: h,
      style: 'cursor:move'
    });
    svg.appendChild(relief);

    // Origin marker (front-left of the blank).
    svg.appendChild(el('circle', { 'class': 'rl-origin', cx: 0, cy: bh, r: m * 0.25 }));

    // Blank size label above the blank.
    svg.appendChild(el('text', {
      'class': 'rl-label', x: 0, y: -m * 0.3, 'font-size': fs, 'text-anchor': 'start'
    }, fmt(bw) + ' \u00d7 ' + fmt(bh)));

    // Relief offset label inside the relief rectangle.
    var label = el('text', {
      'class': 'rl-label',
      x: cur.x + padX,
      y: bh - cur.y - h + padY,
      'font-size': fs,
      'text-anchor': 'start'
    }, 'X ' + fmt(cur.x) + ' \u00b7 Y ' + fmt(cur.y));
    svg.appendChild(label);

    container.appendChild(svg);

    function toSvg(ev) {
      var pt = svg.createSVGPoint();
      pt.x = ev.clientX;
      pt.y = ev.clientY;
      var ctm = svg.getScreenCTM();
      if (!ctm) return { x: pt.x, y: pt.y };
      var q = pt.matrixTransform(ctm.inverse());
      return { x: q.x, y: q.y };
    }

    function place(x, y) {
      relief.setAttribute('x', x);
      relief.setAttribute('y', bh - y - h);
      label.setAttribute('x', x + padX);
      label.setAttribute('y', bh - y - h + padY);
      label.textContent = 'X ' + fmt(x) + ' \u00b7 Y ' + fmt(y);
    }

    var drag = null;

    relief.addEventListener('pointerdown', function (ev) {
      if (ev.button !== undefined && ev.button !== 0) return;
      ev.preventDefault();
      var q = toSvg(ev);
      drag = { px: q.x, py: q.y, ox: cur.x, oy: cur.y, id: ev.pointerId };
      if (relief.setPointerCapture && ev.pointerId != null) {
        try { relief.setPointerCapture(ev.pointerId); } catch (e) {}
      }
    });

    relief.addEventListener('pointermove', function (ev) {
      if (!drag) return;
      ev.preventDefault();
      var q = toSvg(ev);
      // Machine Y goes away from the operator, screen Y goes down.
      var nx = Math.round((drag.ox + (q.x - drag.px)) * 2) / 2;
      var ny = Math.round((drag.oy - (q.y - drag.py)) * 2) / 2;
      var c = clampOffset(nx, ny, w, h, bw, bh);
      cur = c;
      place(c.x, c.y);
      if (typeof onMove === 'function') onMove(c.x, c.y);
    });

    function endDrag(ev) {
      if (!drag) return;
      if (relief.releasePointerCapture && drag.id != null) {
        try { relief.releasePointerCapture(drag.id); } catch (e) {}
      }
      drag = null;
      if (ev && ev.preventDefault) ev.preventDefault();
    }

    relief.addEventListener('pointerup', endDrag);
    relief.addEventListener('pointercancel', endDrag);
  }

  global.BoardcamReliefLayout = { render: render, clampOffset: clampOffset };
})(typeof window !== 'undefined' ? window : this);
