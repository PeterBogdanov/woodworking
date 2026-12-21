(function (global) { 'use strict';

var FIELDS = { rect: ['x0', 'y0', 'x1', 'y1'], circle: ['cx', 'cy', 'r'] };

function newZone(list) {
  var ids = {};
  if (list) {
    for (var i = 0; i < list.length; i++) {
      ids[list[i].id] = true;
    }
  }
  var n = 1;
  while (ids['clamp-' + n]) { n++; }
  return {id: 'clamp-' + n, kind: 'rect', x0: 0, y0: 0, x1: 30, y1: 30, z: 10};
}

function bbox(zone) {
  /* Bounding box of any zone kind: {x0, y0, x1, y1}. */
  if (zone.kind === 'circle') {
    return { x0: zone.cx - zone.r, y0: zone.cy - zone.r, x1: zone.cx + zone.r, y1: zone.cy + zone.r };
  }
  if (zone.kind === 'polygon') {
    var b = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
    (zone.points || []).forEach(function (p) {
      b.x0 = Math.min(b.x0, p[0]); b.x1 = Math.max(b.x1, p[0]);
      b.y0 = Math.min(b.y0, p[1]); b.y1 = Math.max(b.y1, p[1]);
    });
    return b;
  }
  return { x0: zone.x0, y0: zone.y0, x1: zone.x1, y1: zone.y1 };
}

function changeKind(zone, kind) {
  var from = zone.kind || 'rect';
  var out = { id: zone.id, z: zone.z };
  var k;
  if (kind === from || (kind !== 'rect' && kind !== 'circle')) {
    for (k in zone) out[k] = zone[k];
    return out;
  }
  var b = bbox(zone);
  out.kind = kind;
  if (kind === 'rect') {
    out.x0 = b.x0; out.y0 = b.y0; out.x1 = b.x1; out.y1 = b.y1;
  } else {
    out.cx = (b.x0 + b.x1) / 2;
    out.cy = (b.y0 + b.y1) / 2;
    out.r = Math.min(b.x1 - b.x0, b.y1 - b.y0) / 2;
  }
  return out;
}

function isNum(v) {
  return typeof v === 'number' && isFinite(v);
}

function errors(list) {
  var result = [];
  if (!list) return result;
  var ids = {};
  for (var i = 0; i < list.length; i++) {
    var z = list[i];
    var params = {n: i + 1};
    if (!z.id || typeof z.id !== 'string' || !z.id.trim()) {
      result.push({index: i, key: 'keepouts.err.id', params: params});
      continue;
    }
    if (ids[z.id]) {
      result.push({index: i, key: 'keepouts.err.id', params: params});
      continue;
    }
    ids[z.id] = true;
    var kind = z.kind || 'rect';
    if (kind !== 'rect' && kind !== 'circle' && kind !== 'polygon') {
      result.push({index: i, key: 'keepouts.err.kind', params: params});
      continue;
    }
    if (kind === 'rect' || kind === 'circle') {
      var bad = FIELDS[kind].filter(function (f) { return !isNum(z[f]); })[0];
      if (bad) {
        result.push({index: i, key: 'keepouts.err.number', params: {field: bad, n: i + 1}});
        continue;
      }
      if (kind === 'rect') {
        if (z.x1 <= z.x0 || z.y1 <= z.y0) {
          result.push({index: i, key: 'keepouts.err.rect', params: params});
          continue;
        }
      } else if (kind === 'circle') {
        if (z.r <= 0) {
          result.push({index: i, key: 'keepouts.err.radius', params: params});
          continue;
        }
      }
    } else if (kind === 'polygon') {
      if (!Array.isArray(z.points) || z.points.length < 3) {
        result.push({index: i, key: 'keepouts.err.polygon', params: params});
        continue;
      }
    }
    if (!isNum(z.z) || z.z < 0) {
      result.push({index: i, key: 'keepouts.err.z', params: params});
    }
  }
  return result;
}

function parseNum(s) {
  s = (s || '').trim();
  if (s === '') return null;
  var n = Number(s);
  return isNaN(n) ? null : n;
}

function el(tag, attrs, children) {
  var e = document.createElement(tag);
  if (attrs) {
    for (var k in attrs) {
      if (k === 'text') {
        e.textContent = attrs[k];
      } else if (k.indexOf('on') === 0) {
        e.addEventListener(k.substring(2), attrs[k]);
      } else if (k === 'class' || k === 'className') {
        e.className = attrs[k];
      } else {
        e.setAttribute(k, attrs[k]);
      }
    }
  }
  if (children) {
    if (!Array.isArray(children)) children = [children];
    for (var i = 0; i < children.length; i++) {
      var c = children[i];
      if (typeof c === 'string') {
        e.appendChild(document.createTextNode(c));
      } else {
        e.appendChild(c);
      }
    }
  }
  return e;
}

function refreshErrors(containerDiv, zones) {
  var errBox = containerDiv.querySelector('.ko-errors');
  if (!errBox) {
    errBox = el('div', {class: 'errline ko-errors'});
    containerDiv.appendChild(errBox);
  }

  errBox.innerHTML = '';
  var errs = errors(zones);
  for (var i = 0; i < errs.length; i++) {
    var e = errs[i];
    var msg = t('keepouts.zone', {n: e.params.n}) + ': ' + t(e.key, e.params);
    errBox.appendChild(el('div', {}, msg));
  }
  errBox.hidden = (errs.length === 0);

  var cards = containerDiv.querySelectorAll('.ko-card');
  for (var j = 0; j < cards.length; j++) {
    var hasError = false;
    for (var k = 0; k < errs.length; k++) {
      if (errs[k].index === j) {
        hasError = true;
        break;
      }
    }
    if (hasError) {
      cards[j].classList.add('ko-bad');
    } else {
      cards[j].classList.remove('ko-bad');
    }
  }
}

function renderEditor(container, list, onChange) {
  var zones = (list || []).map(function(z) { var r = {}; for (var k in z) r[k] = z[k]; return r; });
  var containerDiv = el('div');
  container.innerHTML = '';
  container.appendChild(containerDiv);

  function commit(rebuild) {
    if (onChange) onChange(zones.map(function(z) { var r = {}; for (var k in z) r[k] = z[k]; return r; }));
    if (rebuild) renderEditor(container, zones, onChange);
    else refreshErrors(containerDiv, zones);
  }

  if (zones.length === 0) {
    containerDiv.appendChild(el('div', {class: 'muted'}, t('keepouts.empty')));
  } else {
    var listDiv = el('div', {class: 'ko-list'});
    zones.forEach(function (zone, i) {
      var card = el('div', {class: 'ko-card'});

      var head = el('div', {class: 'ko-head'});
      var idInput = el('input', {type: 'text', class: 'ko-id', value: zone.id || '', title: t('keepouts.col.id')});
      idInput.addEventListener('input', function() {
        zone.id = this.value.trim();
        commit(false);
      });
      head.appendChild(idInput);

      var kindSelect = el('select', {class: 'ko-kind', title: t('keepouts.col.kind')});
      kindSelect.appendChild(el('option', {value: 'rect'}, t('keepouts.kind.rect')));
      kindSelect.appendChild(el('option', {value: 'circle'}, t('keepouts.kind.circle')));
      if (zone.kind === 'polygon') {
        kindSelect.appendChild(el('option', {value: 'polygon'}, t('keepouts.kind.polygon')));
      }
      kindSelect.value = zone.kind || 'rect';
      kindSelect.addEventListener('change', function() {
        zones[i] = changeKind(zone, this.value);
        commit(true);
      });
      head.appendChild(kindSelect);

      var deleteBtn = el('button', {type: 'button', class: 'btn small ko-del', title: t('keepouts.delete')}, '×');
      deleteBtn.addEventListener('click', function() {
        zones.splice(i, 1);
        commit(true);
      });
      head.appendChild(deleteBtn);
      card.appendChild(head);

      var grid = el('div', {class: 'ko-grid'});
      function numField(name, key, extra) {
        var label = el('label', {class: 'ko-field'});
        label.appendChild(el('span', {}, name));
        var attrs = {type: 'number', step: 'any', class: 'ko-num', value: isNum(zone[key]) ? zone[key] : ''};
        if (extra) for (var a in extra) attrs[a] = extra[a];
        var input = el('input', attrs);
        input.addEventListener('input', function() {
          zone[key] = parseNum(this.value);
          commit(false);
        });
        label.appendChild(input);
        grid.appendChild(label);
      }
      if (zone.kind === 'polygon') {
        grid.appendChild(el('span', {class: 'ko-poly'}, t('keepouts.polygonPoints', {n: zone.points.length})));
      } else {
        FIELDS[zone.kind || 'rect'].forEach(function (f) { numField(f, f); });
      }
      numField('z', 'z', {min: 0, title: t('keepouts.col.z')});
      card.appendChild(grid);

      listDiv.appendChild(card);
    });
    containerDiv.appendChild(listDiv);
  }

  var addButton = el('button', {type: 'button', class: 'btn small ko-add'}, t('keepouts.add'));
  addButton.addEventListener('click', function() {
    zones.push(newZone(zones));
    commit(true);
  });
  containerDiv.appendChild(addButton);

  refreshErrors(containerDiv, zones);
}

function renderStatus(container, planKeepouts) {
  if (!planKeepouts || !Array.isArray(planKeepouts) || planKeepouts.length === 0) {
    container.innerHTML = '';
    return;
  }

  container.innerHTML = '';
  container.appendChild(el('h3', {}, t('keepouts.title')));

  var table = el('table', {class: 'tbl'});
  var thead = el('thead');
  var headerRow = el('tr');
  headerRow.appendChild(el('th', {}, t('keepouts.col.id')));
  headerRow.appendChild(el('th', {}, t('keepouts.col.z')));
  headerRow.appendChild(el('th', {}, t('keepouts.col.status')));
  thead.appendChild(headerRow);
  table.appendChild(thead);

  var tbody = el('tbody');
  planKeepouts.forEach(function (item) {
    var row = el('tr');
    var idCell = el('td', {}, item.id);
    var zCell = el('td', {}, Number(item.z || 0).toFixed(1));
    var status = item.status || 'ok';
    var statusCell = el('td', {class: 'ko-status ko-' + status}, t('keepouts.status.' + status));
    row.appendChild(idCell);
    row.appendChild(zCell);
    row.appendChild(statusCell);
    tbody.appendChild(row);
  });
  table.appendChild(tbody);
  container.appendChild(table);
}

global.BoardcamKeepouts = {
  FIELDS: FIELDS,
  newZone: newZone,
  changeKind: changeKind,
  errors: errors,
  renderEditor: renderEditor,
  renderStatus: renderStatus
};

})(typeof window !== 'undefined' ? window : this);
