# -*- coding: utf-8 -*-
"""UI keepouts: тесты для ui/keepouts.js в node.

Тест гоняет ui/keepouts.js в node с минимальными заглушками DOM.
"""

import os
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")

HARNESS = r"""
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function Node(tag) {
  this.tagName = String(tag).toUpperCase(); this.children = []; this.attrs = {}; this.listeners = {};
  this.className = ''; this.textContent = ''; this.value = ''; this.hidden = false; this.title = '';
  var self = this;
  this.classList = {
    add: function (c) { var a = self.className.split(' ').filter(Boolean); if (a.indexOf(c) < 0) a.push(c); self.className = a.join(' '); },
    remove: function (c) { self.className = self.className.split(' ').filter(function (x) { return x && x !== c; }).join(' '); },
    contains: function (c) { return self.className.split(' ').indexOf(c) >= 0; }
  };
}
Node.prototype.appendChild = function (c) { this.children.push(c); if (typeof c === 'object') c.parentNode = this; return c; };
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); if (k === 'value') this.value = String(v); };
Node.prototype.addEventListener = function (ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); };
Node.prototype.fire = function (ev) { var self = this; (this.listeners[ev] || []).forEach(function (fn) { fn.call(self, { target: self }); }); };
Object.defineProperty(Node.prototype, 'innerHTML', { set: function () { this.children = []; }, get: function () { return ''; } });
Node.prototype.all = function (pred, out) { out = out || []; this.children.forEach(function (c) { if (c instanceof Node) { if (pred(c)) out.push(c); c.all(pred, out); } }); return out; };
Node.prototype.querySelectorAll = function (sel) {
  if (sel === 'tbody tr' || sel === '.ko-table tr') { var tb = this.all(function (n) { return n.tagName === (sel === 'tbody tr' ? 'TBODY' : 'TABLE'); })[0]; return tb ? tb.all(function (n) { return n.tagName === 'TR'; }) : []; }
  var cls = sel.replace(/^\./, ''); return this.all(function (n) { return n.classList.contains(cls); });
};
Node.prototype.querySelector = function (sel) { return this.querySelectorAll(sel)[0] || null; };
function textOf(n) { return typeof n === 'string' ? n : (n.textContent || '') + n.children.map(textOf).join(''); }
const document = { createElement: function (t) { return new Node(t); }, createTextNode: function (s) { return s; } };
const sandbox = { document: document, console: console, t: function (k, p) { return k + (p ? JSON.stringify(p) : ''); } };
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(process.argv[2], 'ui', 'keepouts.js'), 'utf8'), sandbox);
const K = sandbox.BoardcamKeepouts;

function deepEqual(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

function check(name, got, want) {
  if (!deepEqual(got, want)) {
    console.error('FAIL ' + name + ': got ' + JSON.stringify(got) + ', want ' + JSON.stringify(want));
    return false;
  } else {
    console.log('ok   ' + name);
    return true;
  }
}

const checks = [];

checks.push(['newZone', K.newZone([]).id === 'clamp-1']);
checks.push(['newZone with existing ids', K.newZone([{id:'clamp-1'},{id:'clamp-3'}]).id === 'clamp-2']);

checks.push(['fromPreset puts clamps side by side', function () {
  var p = {id: 'a', title: 'A', kind: 'rect', size: [30, 20], z: 25};
  var one = K.fromPreset([], p);
  var two = K.fromPreset([one], p);
  return check('one', one, {id:'a-1',kind:'rect',x0:0,y0:0,x1:30,y1:20,z:25}) &&
    check('two', two, {id:'a-2',kind:'rect',x0:35,y0:0,x1:65,y1:20,z:25}) &&
    check('circle', K.fromPreset([], {id:'c',kind:'circle',r:10,z:5}), {id:'c-1',kind:'circle',cx:10,cy:10,r:10,z:5});
}]);

checks.push(['drawn zone takes the tallest clamp height', function () {
  K.setPresets([{id:'p',title:'P',kind:'rect',size:[30,20],z:25}]);
  var l = K.addDrawn([{id:'clamp-1',kind:'rect',x0:0,y0:0,x1:9,y1:9,z:12}], {x0:50,y0:5,x1:80,y1:25});
  K.setPresets([]);
  return l.length === 2 && check('drawn', l[1], {id:'clamp-2',kind:'rect',x0:50,y0:5,x1:80,y1:25,z:25});
}]);

checks.push(['turn swaps the sides', check('turn',
  K.turn({id:'a',kind:'rect',x0:10,y0:5,x1:40,y1:25,z:9}), {id:'a',kind:'rect',x0:10,y0:5,x1:30,y1:35,z:9})]);

checks.push(['presets reach editors that are already open', function () {
  var got = null, box = document.createElement('div');
  K.renderEditor(box, [], function (l) { got = l; });
  if (box.querySelector('ko-preset')) return false;
  K.setPresets([{id:'a',title:'A',kind:'rect',size:[30,20],z:25,measured:false}]);
  var sel = box.querySelector('ko-preset');
  if (textOf(sel).indexOf('keepouts.unmeasured') < 0) return false;
  sel.value = 'a'; sel.fire('change');
  K.setPresets([]);
  return got.length === 1 && got[0].z === 25;
}]);

checks.push(['changeKind rect->circle', check('changeKind rect->circle',
  K.changeKind({id:'a',kind:'rect',x0:0,y0:0,x1:20,y1:10,z:5}, 'circle'),
  {id:'a',z:5,kind:'circle',cx:10,cy:5,r:5}
)]);

checks.push(['changeKind circle->rect', check('changeKind circle->rect',
  K.changeKind({id:'a',kind:'circle',cx:10,cy:5,r:5,z:5}, 'rect'),
  {id:'a',z:5,kind:'rect',x0:5,y0:0,x1:15,y1:10}
)]);

checks.push(['changeKind polygon->rect', check('changeKind polygon->rect',
  K.changeKind({id:'p',kind:'polygon',points:[[0,0],[30,0],[30,10]],z:1}, 'rect'),
  {id:'p',z:1,kind:'rect',x0:0,y0:0,x1:30,y1:10}
)]);

checks.push(['errors no errors', K.errors([{id:'a',kind:'rect',x0:0,y0:0,x1:1,y1:1,z:0}]).length === 0]);

checks.push(['errors invalid x1', K.errors([{id:'a',x0:0,y0:0,x1:null,y1:1,z:0}]).length === 1 &&
  K.errors([{id:'a',x0:0,y0:0,x1:null,y1:1,z:0}])[0].key === 'keepouts.err.number' &&
  K.errors([{id:'a',x0:0,y0:0,x1:null,y1:1,z:0}])[0].params.field === 'x1'
]);

checks.push(['errors duplicate id', check('errors duplicate id',
  K.errors([{id:'a',x0:0,y0:0,x1:1,y1:1,z:0},{id:'a',x0:0,y0:0,x1:1,y1:1,z:0}]),
  [{index: 1, key: 'keepouts.err.id', params: {n: 2}}]
)]);

checks.push(['errors invalid radius', K.errors([{id:'a',kind:'circle',cx:0,cy:0,r:-1,z:0}])[0].key === 'keepouts.err.radius']);

checks.push(['errors invalid z', K.errors([{id:'a',kind:'rect',x0:0,y0:0,x1:1,y1:1,z:-1}])[0].key === 'keepouts.err.z']);

checks.push(['renderEditor closure regression', function () {
  var got = null;
  var box = document.createElement('div');
  K.renderEditor(box, [{id:'a',kind:'rect',x0:0,y0:0,x1:10,y1:10,z:5},{id:'b',kind:'rect',x0:100,y0:0,x1:110,y1:10,z:5}], function (l) { got = l; });
  var nums = box.querySelectorAll('ko-num');
  nums[0].value = '3'; nums[0].fire('input');
  return got[0].x0 === 3 && got[1].x0 === 100 && got[1].y1 === 10;
}]);

checks.push(['error box appears after bad edit', function () {
  var got = null;
  var box = document.createElement('div');
  K.renderEditor(box, [{id:'a',kind:'rect',x0:0,y0:0,x1:10,y1:10,z:5},{id:'b',kind:'rect',x0:100,y0:0,x1:110,y1:10,z:5}], function (l) { got = l; });
  var nums = box.querySelectorAll('ko-num');
  nums[2].value = ''; nums[2].fire('input');
  var eb = box.querySelector('ko-errors');
  var rows = box.querySelectorAll('.ko-card');
  return eb.hidden === false &&
    textOf(eb).indexOf('keepouts.err.number') >= 0 &&
    rows[0].classList.contains('ko-bad') && !rows[1].classList.contains('ko-bad');
}]);

checks.push(['delete removes right row', function () {
  var got = null;
  var box = document.createElement('div');
  K.renderEditor(box, [{id:'a',x0:0,y0:0,x1:1,y1:1,z:0,kind:'rect'},{id:'b',x0:0,y0:0,x1:1,y1:1,z:0,kind:'rect'}], function (l) { got = l; });
  var dels = box.querySelectorAll('btn').filter(function (b) { return b.textContent === '×' || textOf(b) === '×'; });
  dels[0].fire('click');
  return got.length === 1 && got[0].id === 'b';
}]);

checks.push(['renderStatus empty', function () {
  var box = document.createElement('div');
  K.renderStatus(box, []);
  return box.children.length === 0;
}]);

checks.push(['renderStatus with status', function () {
  var box = document.createElement('div');
  K.renderStatus(box, [{id:'a',z:10,status:'over_part'}]);
  return box.querySelector('.ko-over_part') !== null;
}]);

let bad = 0;
checks.forEach(function (c) {
  const name = c[0];
  const got = typeof c[1] === 'function' ? c[1]() : c[1];
  if (got !== true) {
    bad++;
    console.error('FAIL ' + name + ': ' + JSON.stringify(got));
  } else {
    console.log('ok   ' + name);
  }
});
process.exit(bad ? 1 : 0);
"""


@pytest.mark.skipif(NODE is None, reason="node не установлен")
def test_ui_keepouts():
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(HARNESS)
        harness = f.name
    try:
        res = subprocess.run([NODE, harness, ROOT], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(harness)
    assert res.returncode == 0, "ui/keepouts.js: тесты не пройдены\n" + res.stdout + res.stderr
