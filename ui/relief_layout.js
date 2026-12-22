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

  function snap(v) { return Math.round(v * 2) / 2; }

  function copyZone(z) {
    var r = {}, k;
    for (k in z) if (Object.prototype.hasOwnProperty.call(z, k)) r[k] = z[k];
    if (z.points) r.points = z.points.map(function (p) { return [p[0], p[1]]; });
    return r;
  }

  // Translate a zone by (dx, dy) machine mm, snapped to 0.5 mm.
  function moveZone(z, dx, dy) {
    var r = copyZone(z);
    dx = snap(dx); dy = snap(dy);
    if (z.kind === 'circle') {
      r.cx = z.cx + dx; r.cy = z.cy + dy;
    } else if (z.kind === 'polygon') {
      r.points = z.points.map(function (p) { return [p[0] + dx, p[1] + dy]; });
    } else {
      r.x0 = z.x0 + dx; r.x1 = z.x1 + dx; r.y0 = z.y0 + dy; r.y1 = z.y1 + dy;
    }
    return r;
  }

  // Move one rect corner to machine point (x, y); handle is e.g. 'x0y1'.
  // The opposite corner stays put; the result is normalized with size >= 0.5 mm.
  function resizeRect(z, handle, x, y) {
    var r = copyZone(z);
    var fx = handle.slice(0, 2) === 'x0' ? Math.max(z.x0, z.x1) : Math.min(z.x0, z.x1);
    var fy = handle.slice(2) === 'y0' ? Math.max(z.y0, z.y1) : Math.min(z.y0, z.y1);
    x = snap(x); y = snap(y);
    if (Math.abs(x - fx) < 0.5) x = fx + (handle.slice(0, 2) === 'x0' ? -0.5 : 0.5);
    if (Math.abs(y - fy) < 0.5) y = fy + (handle.slice(2) === 'y0' ? -0.5 : 0.5);
    r.x0 = Math.min(x, fx); r.x1 = Math.max(x, fx);
    r.y0 = Math.min(y, fy); r.y1 = Math.max(y, fy);
    return r;
  }

  // Set circle radius from the distance to machine point (x, y), min 0.5 mm.
  function resizeCircle(z, x, y) {
    var r = copyZone(z);
    r.r = Math.max(0.5, snap(Math.sqrt((x - z.cx) * (x - z.cx) + (y - z.cy) * (y - z.cy))));
    return r;
  }

  // Rectangle between two machine points, snapped to 0.5 mm; null when it is just a click.
  var MIN_DRAW = 3;
  function drawnRect(a, b) {
    var r = { x0: snap(Math.min(a.x, b.x)), y0: snap(Math.min(a.y, b.y)),
              x1: snap(Math.max(a.x, b.x)), y1: snap(Math.max(a.y, b.y)) };
    return r.x1 - r.x0 < MIN_DRAW || r.y1 - r.y0 < MIN_DRAW ? null : r;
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

  // Keep-out zones layer: draws zones into group g of svg and, when
  // opts.onZone is a function, lets the user move them and resize rects
  // (corner handles) and circles (radius handle).
  // Machine (mm) -> svg: X = x0 + mx * k, Y = y0 - my * k.
  // opts: zones, k, x0, y0, unit (svg size for labels/handles), hatch (fill), onZone(i, zone),
  // onDraw({x0, y0, x1, y1}): a new rectangle dragged over an empty place.
  function zoneLayer(svg, g, opts) {
    var zones = opts.zones || [];
    var k = opts.k || 1, X0 = num(opts.x0), Y0 = num(opts.y0), u = opts.unit || 10;
    var onZone = opts.onZone;
    var editable = typeof onZone === 'function';
    var hs = u * 0.45;
    var groups = [];

    function X(mx) { return X0 + mx * k; }
    function Y(my) { return Y0 - my * k; }

    function handle(i, mode, x, y) {
      return el('rect', {
        'class': 'rl-handle', x: x - hs / 2, y: y - hs / 2, width: hs, height: hs,
        'data-zone': i, 'data-mode': mode
      });
    }

    function draw(zg, z, i) {
      while (zg.firstChild) zg.removeChild(zg.firstChild);
      if (!z || typeof z !== 'object') return false;
      var node = null, left = 0, right = 0, top = 0, j, p, pts, ok, xa, xb, ya, yb;
      var at = { 'class': 'rl-zone' + (editable ? ' rl-zone-edit' : ''), fill: opts.hatch || 'none',
                 'data-zone': i, 'data-mode': 'move' };
      if (!editable) at['pointer-events'] = 'none';

      if (z.kind === 'circle') {
        if (!isFin(z.cx) || !isFin(z.cy) || !isFin(z.r)) return false;
        at.cx = X(z.cx); at.cy = Y(z.cy); at.r = z.r * k;
        node = el('circle', at);
        left = X(z.cx - z.r); right = X(z.cx + z.r); top = Y(z.cy + z.r);
      } else if (z.kind === 'polygon') {
        if (!z.points || typeof z.points.length !== 'number' || z.points.length < 3) return false;
        pts = []; ok = true; left = Infinity; right = -Infinity; top = Infinity;
        for (j = 0; j < z.points.length; j++) {
          p = z.points[j];
          if (!p || !isFin(p[0]) || !isFin(p[1])) { ok = false; break; }
          var px = X(p[0]), py = Y(p[1]);
          pts.push(px + ',' + py);
          left = Math.min(left, px); right = Math.max(right, px); top = Math.min(top, py);
        }
        if (!ok) return false;
        at.points = pts.join(' ');
        node = el('polygon', at);
      } else if (z.kind === 'rect' || z.kind == null) {
        if (!isFin(z.x0) || !isFin(z.y0) || !isFin(z.x1) || !isFin(z.y1)) return false;
        xa = Math.min(z.x0, z.x1); xb = Math.max(z.x0, z.x1);
        ya = Math.min(z.y0, z.y1); yb = Math.max(z.y0, z.y1);
        at.x = X(xa); at.y = Y(yb); at.width = (xb - xa) * k; at.height = (yb - ya) * k;
        node = el('rect', at);
        left = X(xa); right = X(xb); top = Y(yb);
      }
      if (!node) return false;

      node.appendChild(el('title', null,
        String(z.id == null ? '' : z.id) + ' \u00b7 ' + fmt(z.z) + ' mm'));
      zg.appendChild(node);

      var zoneId = z.id == null ? '' : String(z.id);
      zg.appendChild(el('text', {
        'class': 'rl-zone-label',
        x: (left + right) / 2,
        y: top - u * 0.3,
        'font-size': u * 0.8,
        'text-anchor': 'middle',
        'pointer-events': 'none'
      }, (zoneId ? zoneId + ' ' : '') + 'z=' + num(z.z).toFixed(0)));

      if (editable) {
        if (z.kind === 'circle') {
          zg.appendChild(handle(i, 'radius', X(z.cx + z.r), Y(z.cy)));
        } else if (z.kind !== 'polygon') {
          zg.appendChild(handle(i, 'x0y0', X(xa), Y(ya)));
          zg.appendChild(handle(i, 'x1y0', X(xb), Y(ya)));
          zg.appendChild(handle(i, 'x0y1', X(xa), Y(yb)));
          zg.appendChild(handle(i, 'x1y1', X(xb), Y(yb)));
        }
      }
      return true;
    }

    var i;
    for (i = 0; i < zones.length; i++) {
      var zg = el('g', { 'class': 'rl-zone-g' });
      draw(zg, zones[i], i);
      g.appendChild(zg);
      groups.push(zg);
    }
    if (!editable) return function () {};

    function toSvg(ev) {
      var pt = svg.createSVGPoint();
      pt.x = ev.clientX;
      pt.y = ev.clientY;
      var ctm = svg.getScreenCTM();
      if (!ctm) return { x: pt.x, y: pt.y };
      var q = pt.matrixTransform(ctm.inverse());
      return { x: q.x, y: q.y };
    }
    function mm(q) { return { x: (q.x - X0) / k, y: (Y0 - q.y) / k }; }

    var drag = null;

    function down(ev) {
      var t = ev.target;
      if (!t || !t.getAttribute) return;
      var idx = t.getAttribute('data-zone'), mode = t.getAttribute('data-mode');
      if (ev.button !== undefined && ev.button !== 0) return;
      if (idx == null || !mode || !g.contains || !g.contains(t)) {
        // the relief rectangle has its own drag; a finger scrolls the page
        if (typeof opts.onDraw !== 'function' || t.getAttribute('class') === 'rl-relief' || ev.pointerType === 'touch') return;
        ev.preventDefault();
        drag = { mode: 'draw', start: mm(toSvg(ev)), cur: null, id: ev.pointerId, node: el('g', { 'class': 'rl-zone-g' }) };
        g.appendChild(drag.node);
        if (svg.setPointerCapture && ev.pointerId != null) {
          try { svg.setPointerCapture(ev.pointerId); } catch (e) {}
        }
        return;
      }
      ev.preventDefault();
      var zi = +idx;
      drag = { i: zi, mode: mode, start: mm(toSvg(ev)), orig: copyZone(zones[zi]), cur: null, id: ev.pointerId };
      if (svg.setPointerCapture && ev.pointerId != null) {
        try { svg.setPointerCapture(ev.pointerId); } catch (e) {}
      }
    }

    function move(ev) {
      if (!drag) return;
      ev.preventDefault();
      var q = mm(toSvg(ev)), z = drag.orig, nz;
      if (drag.mode === 'draw') {
        drag.cur = drawnRect(drag.start, q);
        while (drag.node.firstChild) drag.node.removeChild(drag.node.firstChild);
        if (drag.cur) {
          drag.node.appendChild(el('rect', { 'class': 'rl-zone', fill: opts.hatch || 'none', 'pointer-events': 'none',
            x: X(drag.cur.x0), y: Y(drag.cur.y1), width: (drag.cur.x1 - drag.cur.x0) * k, height: (drag.cur.y1 - drag.cur.y0) * k }));
          drag.node.appendChild(el('text', { 'class': 'rl-zone-label', x: X((drag.cur.x0 + drag.cur.x1) / 2), y: Y(drag.cur.y1) - u * 0.3,
            'font-size': u * 0.8, 'text-anchor': 'middle', 'pointer-events': 'none' },
            fmt(drag.cur.x1 - drag.cur.x0) + ' \u00d7 ' + fmt(drag.cur.y1 - drag.cur.y0)));
        }
        return;
      }
      if (drag.mode === 'move') nz = moveZone(z, q.x - drag.start.x, q.y - drag.start.y);
      else if (drag.mode === 'radius') nz = resizeCircle(z, q.x, q.y);
      else nz = resizeRect(z, drag.mode, q.x, q.y);
      drag.cur = nz;
      draw(groups[drag.i], nz, drag.i);
    }

    function end(ev) {
      if (!drag) return;
      if (svg.releasePointerCapture && drag.id != null) {
        try { svg.releasePointerCapture(drag.id); } catch (e) {}
      }
      var d = drag;
      drag = null;
      if (ev && ev.preventDefault) ev.preventDefault();
      if (d.mode === 'draw') {
        g.removeChild(d.node);
        if (d.cur && ev.type !== 'pointercancel') opts.onDraw(d.cur);
        return;
      }
      if (d.cur) onZone(d.i, d.cur);
    }
    if (typeof opts.onDraw === 'function') svg.style.cursor = 'crosshair';
    svg.addEventListener('pointerdown', down);
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerup', end);
    svg.addEventListener('pointercancel', end);
    // Detach: call before drawing a new layer into the same svg.
    return function () {
      svg.removeEventListener('pointerdown', down);
      svg.removeEventListener('pointermove', move);
      svg.removeEventListener('pointerup', end);
      svg.removeEventListener('pointercancel', end);
    };
  }

  function render(container, s, onMove, onZone, onDraw) {
    if (!container) return;
    container.innerHTML = '';
    if (!s) return;

    var bw = s.bw, bh = s.bh, w = num(s.w), h = num(s.h);
    if (!isFin(bw) || !isFin(bh) || bw <= 0 || bh <= 0) return;

    var m = 0.04 * Math.max(bw, bh);
    var labels = s.labels || {};
    var originLabel = labels.origin != null ? labels.origin : 'X0Y0';
    var operatorLabel = labels.operator != null ? labels.operator : 'Operator side';

    var svg = el('svg', {
      'class': 'rl-svg',
      width: '100%',
      viewBox: (-m) + ' ' + (-m) + ' ' + (bw + 2 * m) + ' ' + (bh + 3.8 * m),
      preserveAspectRatio: 'xMidYMid meet',
      style: 'max-height:360px;display:block'
    });

    // Definitions: arrow marker and hatch pattern.
    var defs = el('defs');
    var marker = el('marker', {
      id: 'rl-arrow',
      viewBox: '0 0 10 10',
      refX: 9,
      refY: 5,
      markerWidth: 7,
      markerHeight: 7,
      orient: 'auto-start-reverse'
    });
    marker.appendChild(el('path', {
      d: 'M0,0 L10,5 L0,10 z',
      fill: '#d00'
    }));
    defs.appendChild(marker);

    var hatch = el('pattern', {
      id: 'rl-hatch',
      width: m * 0.35,
      height: m * 0.35,
      patternUnits: 'userSpaceOnUse',
      patternTransform: 'rotate(45)'
    });
    hatch.appendChild(el('line', {
      x1: 0,
      y1: 0,
      x2: 0,
      y2: m * 0.35,
      stroke: '#ff9500',
      'stroke-width': m * 0.12
    }));
    defs.appendChild(hatch);
    svg.appendChild(defs);

    // Blank (stock) rectangle in svg coords.
    svg.appendChild(el('rect', { 'class': 'rl-blank', x: 0, y: 0, width: bw, height: bh }));

    // Relief rectangle state.
    var start = clampOffset(s.ox, s.oy, w, h, bw, bh);
    var cur = { x: start.x, y: start.y };
    var padX = m * 0.15, padY = m * 0.95;
    var fs = m * 0.9;

    // Relief image (under the draggable relief rect).
    var img = null;
    if (s.img) {
      img = el('image', {
        'class': 'rl-img',
        x: cur.x,
        y: bh - cur.y - h,
        width: w,
        height: h,
        preserveAspectRatio: 'none',
        'pointer-events': 'none'
      });
      img.setAttribute('href', s.img);
      svg.appendChild(img);
    }

    var relief = el('rect', {
      'class': 'rl-relief',
      x: cur.x,
      y: bh - cur.y - h,
      width: w,
      height: h,
      style: 'cursor:move'
    });
    // s.relief === false: blank and zones only (surfacing), no relief to place.
    var showRelief = s.relief !== false;
    if (showRelief) svg.appendChild(relief);

    // Clamp keep-out zones (above the relief so they win the pointer).
    var zoneLayerG = el('g', { 'class': 'rl-zones' });
    svg.appendChild(zoneLayerG);

    // Axes from the origin (front-left of the blank).
    var L = m * 3.2;
    var axes = el('g', { 'class': 'rl-axes', 'pointer-events': 'none' });
    axes.appendChild(el('line', {
      'class': 'rl-axis',
      x1: 0,
      y1: bh,
      x2: L,
      y2: bh,
      'marker-end': 'url(#rl-arrow)'
    }));
    axes.appendChild(el('line', {
      'class': 'rl-axis',
      x1: 0,
      y1: bh,
      x2: 0,
      y2: bh - L,
      'marker-end': 'url(#rl-arrow)'
    }));
    axes.appendChild(el('text', {
      'class': 'rl-axis-label',
      x: L + m * 0.5,
      y: bh + m * 0.35,
      'font-size': m * 1.0
    }, 'X'));
    axes.appendChild(el('text', {
      'class': 'rl-axis-label',
      x: 0,
      y: bh - L - m * 0.4,
      'font-size': m * 1.0,
      'text-anchor': 'middle'
    }, 'Y'));
    svg.appendChild(axes);

    // Origin marker and label.
    svg.appendChild(el('circle', { 'class': 'rl-origin', cx: 0, cy: bh, r: m * 0.3 }));
    svg.appendChild(el('text', {
      'class': 'rl-axis-label',
      x: m * 0.3,
      y: bh + m * 1.3,
      'font-size': m * 0.8
    }, originLabel));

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
    if (showRelief) svg.appendChild(label);

    // Operator side label.
    svg.appendChild(el('text', {
      'class': 'rl-label',
      x: bw / 2,
      y: bh + m * 2.6,
      'text-anchor': 'middle',
      'font-size': m * 0.85
    }, '\u2193 ' + operatorLabel));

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
      if (img) {
        img.setAttribute('x', x);
        img.setAttribute('y', bh - y - h);
      }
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

    zoneLayer(svg, zoneLayerG, {
      zones: s.zones || [], k: 1, x0: 0, y0: bh, unit: m,
      hatch: 'url(#rl-hatch)', onZone: onZone, onDraw: onDraw
    });
  }

  global.BoardcamReliefLayout = {
    render: render, clampOffset: clampOffset,
    zoneLayer: zoneLayer, moveZone: moveZone, resizeRect: resizeRect, resizeCircle: resizeCircle,
    drawnRect: drawnRect
  };
})(typeof window !== 'undefined' ? window : this);
