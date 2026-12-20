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
    svg.appendChild(relief);

    // Clamp keep-out zones; invalid ones are skipped silently.
    var zones = s.zones || [], i, j, z, node, pts, ok, p;
    for (i = 0; i < zones.length; i++) {
      z = zones[i];
      if (!z || typeof z !== 'object') continue;
      node = null;

      var left = 0, right = 0, top = 0;

      if (z.kind === 'rect') {
        if (!isFin(z.x0) || !isFin(z.y0) || !isFin(z.x1) || !isFin(z.y1)) continue;
        var xa = Math.min(z.x0, z.x1), xb = Math.max(z.x0, z.x1);
        var ya = Math.min(z.y0, z.y1), yb = Math.max(z.y0, z.y1);
        node = el('rect', {
          'class': 'rl-zone',
          x: xa,
          y: bh - yb,
          width: xb - xa,
          height: yb - ya,
          fill: 'url(#rl-hatch)',
          'pointer-events': 'none'
        });
        left = xa;
        right = xb;
        top = bh - yb;
      } else if (z.kind === 'circle') {
        if (!isFin(z.cx) || !isFin(z.cy) || !isFin(z.r)) continue;
        node = el('circle', {
          'class': 'rl-zone',
          cx: z.cx,
          cy: bh - z.cy,
          r: z.r,
          fill: 'url(#rl-hatch)',
          'pointer-events': 'none'
        });
        left = z.cx - z.r;
        right = z.cx + z.r;
        top = bh - z.cy - z.r;
      } else if (z.kind === 'polygon') {
        if (!z.points || typeof z.points.length !== 'number' || z.points.length < 3) continue;
        pts = []; ok = true;
        var minX = Infinity, maxX = -Infinity, minY = Infinity;
        for (j = 0; j < z.points.length; j++) {
          p = z.points[j];
          if (!p || !isFin(p[0]) || !isFin(p[1])) { ok = false; break; }
          var px = p[0], py = bh - p[1];
          pts.push(px + ',' + py);
          if (px < minX) minX = px;
          if (px > maxX) maxX = px;
          if (py < minY) minY = py;
        }
        if (!ok) continue;
        node = el('polygon', {
          'class': 'rl-zone',
          points: pts.join(' '),
          fill: 'url(#rl-hatch)',
          'pointer-events': 'none'
        });
        left = minX;
        right = maxX;
        top = minY;
      }

      if (!node) continue;

      node.appendChild(el('title', null,
        String(z.id == null ? '' : z.id) + ' \u00b7 ' + fmt(z.z) + ' mm'));
      svg.appendChild(node);

      var zoneId = z.id == null ? '' : String(z.id);
      var zoneText = (zoneId ? zoneId + ' ' : '') + 'z=' + num(z.z).toFixed(0);
      svg.appendChild(el('text', {
        'class': 'rl-zone-label',
        x: (left + right) / 2,
        y: top - m * 0.3,
        'font-size': m * 0.8,
        'text-anchor': 'middle',
        'pointer-events': 'none'
      }, zoneText));
    }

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
    svg.appendChild(label);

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
  }

  global.BoardcamReliefLayout = { render: render, clampOffset: clampOffset };
})(typeof window !== 'undefined' ? window : this);
