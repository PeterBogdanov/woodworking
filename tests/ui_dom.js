'use strict';
/* A small stand-in for the browser: enough DOM to run index.html with the real scripts of ui/ in node.
   Usage: node ui_dom.js ROOT TREE LOOK [clamps|save|sketch|laser], TREE is index.html as [tag, attributes, children] (see test_ui_new.py);
   "clamps" runs the scenario of the clamp list and the section instead of the five steps, "save" that of names,
   unsaved work and results made for other numbers, "sketch" that of the check of a traced sketch, "laser" the Laser tab.
   Layout, styles, WebGL and the server are not here: requests get fixed answers. */
const fs = require('fs'), vm = require('vm'), [,, ROOT, TREE, UI, SCENE] = process.argv;
class Ev { constructor(type, o) { Object.assign(this, { type, defaultPrevented: false }, o); } preventDefault() { this.defaultPrevented = true; } stopPropagation() { this.stopped = true; } }
class Text { constructor(s) { this.data = String(s); this.parentNode = null; } get textContent() { return this.data; } get nodeValue() { return this.data; } set nodeValue(v) { this.data = v; } remove() { this.parentNode && this.parentNode.removeChild(this); } }
function camel(s) { return s.replace(/-(\w)/g, (_, c) => c.toUpperCase()); }
function dash(s) { return s.replace(/[A-Z]/g, c => '-' + c.toLowerCase()); }
function compound(sel) { const o = { cls: [], attr: [] }; sel.replace(/^([\w-]+)|#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:="([^"]*)")?\]/g, (m, t, i, c, a, v) => { if (t) o.tag = t; if (i) o.id = i; if (c) o.cls.push(c); if (a) o.attr.push([a, v]); return ''; }); return o; }
const cache = {};
function parse(s) { return cache[s] = cache[s] || s.split(',').map(p => p.trim().replace(/\s*>\s*/g, ' > ').split(/\s+(?![^\[]*\])/).map(x => x === '>' ? '>' : compound(x))); }
function hit(e, c) { return (!c.tag || e.tag === c.tag) && (!c.id || e.id === c.id) && c.cls.every(k => e.classList.contains(k)) && c.attr.every(([a, v]) => e.getAttribute(a) !== null && (v === undefined || e.getAttribute(a) === v)); }
function match(e, parts) { let i = parts.length - 1; if (!hit(e, parts[i])) return false; let n = e.parentNode; i--; while (i >= 0) { const direct = parts[i] === '>'; if (direct) i--; while (n && n.tag && !hit(n, parts[i])) { if (direct) return false; n = n.parentNode; } if (!n || !n.tag) return false; n = n.parentNode; i--; } return true; }
class El {
  constructor(tag) { this.tag = tag; this.tagName = tag.toUpperCase(); this.attrs = {}; this.childNodes = []; this.parentNode = null; this.on = {}; this.style = { }; this.ownerDocument = document; this._v = undefined;
    const me = this; this.dataset = new Proxy({}, { get: (_, k) => me.attrs['data-' + dash(String(k))], set: (_, k, v) => { me.attrs['data-' + dash(k)] = String(v); return true; } });
    this.classList = { contains: c => me.className.split(/\s+/).includes(c), toggle: (c, on) => { const s = new Set(me.className.split(/\s+/).filter(Boolean)); (on === undefined ? !s.has(c) : on) ? s.add(c) : s.delete(c); me.className = [...s].join(' '); }, add: c => me.classList.toggle(c, true), remove: c => me.classList.toggle(c, false) }; }
  get id() { return this.attrs.id || ''; } set id(v) { this.attrs.id = v; }
  get className() { return this.attrs.class || ''; } set className(v) { this.attrs.class = v; }
  get hidden() { return 'hidden' in this.attrs; } set hidden(v) { if (v) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  get children() { return this.childNodes.filter(n => n instanceof El); } get firstChild() { return this.childNodes[0] || null; }
  get options() { return this.querySelectorAll('option'); } get selectedOptions() { const v = this.value; return this.options.filter(o => o.value === v).slice(0, 1); }
  get value() { if (this.tag === 'select') { const o = this.options; return o.some(x => x.value === this._v) ? this._v : o.length ? o[0].value : ''; } return this._v !== undefined ? this._v : (this.attrs.value !== undefined ? this.attrs.value : this.tag === 'option' ? this.textContent : ''); } set value(v) { this._v = String(v); }
  get textContent() { return this.childNodes.map(n => n.textContent).join(''); } set textContent(s) { this.childNodes.forEach(n => n.parentNode = null); this.childNodes = []; if (s !== '' && s !== null && s !== undefined) this.appendChild(new Text(s)); }
  set innerHTML(s) { this.textContent = ''; const m = /<svg([^>]*)>/.exec(s); if (m) { const e = new El('svg'); m[1].replace(/([\w-]+)="([^"]*)"/g, (_, k, v) => { e.attrs[k] = v; return ''; }); this.appendChild(e); } }
  appendChild(n) { return this.insertBefore(n, null); }
  insertBefore(n, ref) { if (!n || typeof n !== 'object') throw new TypeError('insertBefore: not a node ' + n); if (n.parentNode) n.parentNode.removeChild(n); const i = ref ? this.childNodes.indexOf(ref) : this.childNodes.length; if (i < 0) throw new Error('no reference node'); this.childNodes.splice(i, 0, n); n.parentNode = this; return n; }
  removeChild(n) { this.childNodes.splice(this.childNodes.indexOf(n), 1); n.parentNode = null; return n; } remove() { this.parentNode && this.parentNode.removeChild(this); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; } setAttribute(k, v) { this.attrs[k] = String(v); } removeAttribute(k) { delete this.attrs[k]; } setAttributeNS(_, k, v) { this.setAttribute(k, v); }
  walk(f) { this.childNodes.forEach(n => { if (n instanceof El) { f(n); n.walk(f); } }); }
  querySelectorAll(s) { const p = parse(s), r = []; this.walk(e => { if (p.some(x => match(e, x))) r.push(e); }); return r; } querySelector(s) { return this.querySelectorAll(s)[0] || null; }
  closest(s) { const p = parse(s); let n = this; while (n && n.tag) { if (p.some(x => match(n, x))) return n; n = n.parentNode; } return null; }
  addEventListener(t, f, c) { (this.on[t] = this.on[t] || []).push([f, !!c]); } removeEventListener() {}
  dispatchEvent(e) { e.target = e.target || this; const path = []; for (let n = this; n; n = n.parentNode) path.push(n); const run = (n, cap) => (n.on[e.type] || []).filter(x => x[1] === cap).forEach(([f]) => { e.currentTarget = n; f.call(n, e); }); path.slice().reverse().every(n => { run(n, true); return !e.stopped; }); if (e.stopped) return !e.defaultPrevented; if (e.bubbles) path.every(n => { run(n, false); return !e.stopped; }); else run(this, false); return !e.defaultPrevented; }
  get clientWidth() { return 800; } getScreenCTM() { return { a: 1, d: 1, e: 0, f: 0 }; }
  click() { if (!this.disabled) this.dispatchEvent(new Ev('click', { bubbles: true })); } focus() { doc.activeElement = this; } get validity() { return { badInput: false }; } scrollIntoView() {} get min() { return this.attrs.min || ''; } get max() { return this.attrs.max || ''; } getContext() { return null; } getBoundingClientRect() { return { left: 0, top: 0, width: 100, height: 100 }; } setPointerCapture() {}
}
let document = null;
const doc = document = new El('#document'); doc.ownerDocument = null;
function build(t) { if (typeof t === 'string') return new Text(t); const e = new El(t[0]); Object.assign(e.attrs, t[1]); if ('checked' in t[1]) e.checked = true; if ('disabled' in t[1]) e.disabled = true; t[2].forEach(c => e.appendChild(build(c))); return e; }
JSON.parse(fs.readFileSync(TREE))[2].filter(x => typeof x !== 'string').forEach(x => doc.appendChild(build(x)));
Object.assign(doc, { createElement: t => new El(t), createElementNS: (_, t) => new El(t), createTextNode: s => new Text(s), getElementById: i => doc.querySelector('#' + i) });
doc.documentElement = doc.querySelector('html'); doc.body = doc.querySelector('body'); doc.documentElement.dataset.ui = UI; doc.documentElement.dataset.theme = 'dark';
const mem = () => { const m = {}; return { getItem: k => k in m ? m[k] : null, setItem: (k, v) => { m[k] = String(v); }, removeItem: k => { delete m[k]; } }; };
const read = f => JSON.parse(fs.readFileSync(ROOT + '/' + f, 'utf8')), calls = [];
const job = { schema: 1, name: 'j1', shape: 'tray', preset: '', material: 'walnut', overrides: {}, tools: {}, options: { flatten: 'auto', profile_mode: 'auto', roundover: 'off', count: 1 }, notes: '' };
const plan = { ok: true, refusals: [], notes: [], reasons: {}, tools: { rough: { id: 'a', num: 5, title: 'Jenny', dia: 6.35, rpm: 16000, dial: 2.6 }, profile: { id: 'a', num: 5, title: 'Jenny', dia: 6.35, rpm: 16000, dial: 2.6 } }, ops: [{ kind: 'rough', role: 'rough', filename: '01.nc', title: 'x' }, { kind: 'profile', role: 'profile', filename: '03.nc', title: 'y' }], keepouts: [] };
if (SCENE === 'clamps') job.options.keepouts = [{ id: 'a', kind: 'rect', x0: 0, y0: 0, x1: 30, y1: 30, z: 10 }, { id: 'b', kind: 'circle', cx: 200, cy: 150, r: 20, z: 12 }];
const world = { clamps: zones => ({ clamps: zones.map(z => ({ id: z.id, z: z.z, state: z.x0 < 100 ? 'free' : 'part' })), refusals: [], notes: [] }), hold: null, plan, gen: { ok: true, verdict: 'ok', report: 'R', files: [{ name: '01.nc', url: '/runs/j1/s/nc/01.nc', size: 9, minutes: 18 }, { name: '03.nc', url: '/runs/j1/s/nc/03.nc', size: 9, minutes: 5 }], run: { job: 'j1', stamp: 's', url: '/runs/j1/s/' }, plan } };
function answer(m, url, body) {
  if (url === '/api/locales') return { languages: [{ code: 'en', name: 'English' }, { code: 'ru', name: 'Russian' }] };
  if (url.startsWith('/locales/')) return read(url.slice(1).split('?')[0]);
  if (url === '/api/shapes') return [{ name: 'tray', presets: {}, params: [{ name: 'blank_x', default: 400 }, { name: 'blank_y', default: 300 }, { name: 'blank_thick', default: 22 }, { name: 'length', default: 360 }] }];
  if (url === '/api/library') return { tools: read('data/tools.json'), materials: read('data/materials.json'), machine: read('data/machine.json'), dials: {}, clamps: read('data/clamps.json').clamps };
  if (url === '/api/jobs' && m === 'GET') return [{ name: 'j1', shape: 'tray', source: 'user' }, { name: 'j2', shape: 'gone', source: 'user' }]; if (url === '/api/jobs') return { ok: true, name: 'j1' };
  if (url === '/api/jobs/j1') return JSON.parse(JSON.stringify(job)); if (url === '/api/doctor') return { openscad: {}, restart: false };
  if (url === '/api/clamps') return world.clamps(JSON.parse(body).options.keepouts);
  if (url.startsWith('/api/section')) return { y: +(url.split('section_y=')[1] || 150), size: [400, 300], thick: 22, top: 0, levels: [12], part: [[[20, 0], [380, 0], [380, -22], [20, -22]]], blank: [[0, 20], [380, 400]] };
  if (url === '/api/sketch/models') return [{ id: 'm1', name: 'M1', host: 'example.org', free: false, is_default: true }];
  if (url === '/api/sketch/read') return world.sizes; if (url === '/api/sketch/trace') { const b = JSON.parse(body); world.traced.push(b); return world.trace(b); }
  if (url === '/api/laser') return m === 'GET' ? Object.assign(read('data/laser.json'), { limits: { blank: [800, 800], speed: [10, 15240] }, modes: read('data/laser.json').modes.map(x => Object.assign({ kerf: 0.2 }, x)) }) : world.laser(JSON.parse(body));
  if (url === '/api/surface') return { tool: 'T', lines: 9, size_bytes: 9, preview: 'G0', download_url: '/runs/surface/s/nc/01.nc', safe: world.safe !== false };
  if (url === '/api/plan') return { plan: world.plan, design: {} }; if (url === '/api/generate') return world.gen;
  if (url.startsWith('/api/thumb.svg')) return /job=j2/.test(url) ? { status: 422, error: { code: 'thumb.notBuilt', params: { why: 'no shape' } } } : '<svg/>';
  if (url === '/api/runs') return [Object.assign({ preview: '/runs/j1/s/preview.svg', has_stl: false, has_heightmap: false, seconds: 3 }, world.gen, world.gen.run)]; if (url.startsWith('/api/runs/')) return { design: { blank: { origin: 'corner', size_x: 1, size_y: 1, thick: 1 } }, plan: world.plan };
  if (url.startsWith('/api/preview.svg')) return '<svg data-part="1 2 3" data-blank="400 300 22" data-mm-k="1" data-mm-x0="0" data-mm-y0="0">'; if (url.startsWith('/api/')) return {}; return 'G0 X0';
}
const drawing = { now: 0, most: 0 };
/* Timers and requests of the page that are not finished; a request held by the scenario does not count. */
const busy = new Set();
const errors = [], box = { document: doc, console, setTimeout: (f, ms) => { const id = setTimeout(() => { busy.delete(id); f(); }, Math.min(ms, 5)); busy.add(id); return id; }, clearTimeout: id => { busy.delete(id); clearTimeout(id); }, setInterval: () => 0, clearInterval() {}, Promise, JSON, Math, Node: Object, Event: Ev, CustomEvent: Ev, FileReader: class {}, navigator: { language: 'ru', languages: ['ru'] }, localStorage: mem(), sessionStorage: mem(), location: { pathname: '/', search: '', assign(u) { calls.push(['assign', u]); } }, getComputedStyle: () => ({ getPropertyValue: () => '' }), requestAnimationFrame() {}, encodeURIComponent, addEventListener(t, f) { (box.on[t] = box.on[t] || []).push(f); }, on: {}, matchMedia: () => ({ matches: false, addEventListener() {} }),
  fetch: (u, o) => { const m = (o && o.method) || 'GET', a = answer(m, u, o && o.body), status = a.status || 200, thumb = u.startsWith('/api/thumb'), mine = {}; calls.push([m, u]);
    if (!(u === '/api/clamps' && world.hold)) busy.add(mine); setTimeout(function done() { if (mine.over) busy.delete(mine); else if (busy.has(mine)) setTimeout(done, 1); }, 1);
    if (thumb) drawing.most = Math.max(drawing.most, ++drawing.now); return new Promise(r => thumb ? setTimeout(() => { drawing.now--; r(); }, 3) : r(u === '/api/clamps' && world.hold)).then(() => { if (u === '/api/clamps' && a && a.status) throw new Error('no connection'); }).then(() => ({ ok: status === 200, status, statusText: '', text: () => Promise.resolve(typeof a === 'string' ? a : JSON.stringify(a)), json: () => Promise.resolve(a), arrayBuffer: () => Promise.resolve(new ArrayBuffer(0)) })).finally(() => { mine.over = true; }); } };
Object.defineProperty(box, 'Node', { value: class { static [Symbol.hasInstance](x) { return x instanceof El || x instanceof Text; } } });
box.window = box; process.on('unhandledRejection', e => errors.push(String(e && e.stack || e)));
vm.createContext(box);
for (const s of doc.querySelectorAll('script')) { const src = (s.getAttribute('src') || '').split('?')[0]; if (!src) continue; doc.currentScript = { src: src + '?v=9' }; vm.runInContext(fs.readFileSync(ROOT + src, 'utf8'), box, { filename: src }); }

/* ---------- the scenario; prints what was seen as JSON ---------- */
const $ = s => doc.querySelector(s), $$ = s => doc.querySelectorAll(s), sleep = ms => new Promise(r => setTimeout(r, ms));
/* A short wait looks at the page in the middle of its work, a long one lets the page finish, however slow the computer is. */
const wait = async ms => { await sleep(ms); for (let quiet = 0, end = Date.now() + 20000; ms >= 20 && quiet < 3 && Date.now() < end;) { quiet = busy.size ? 0 : quiet + 1; await sleep(2); } };
const vis = e => { for (; e && e.tag; e = e.parentNode) if (e.hidden) return false; return true; };
const steps = () => $$('.n-steps button').map(b => b.dataset.state || '');
const step = async i => { $$('.n-steps button')[i].click(); await wait(80); };
const primary = async () => { $$('.n-act .btn')[1].click(); await wait(100); };
const links = () => $$('.n-program a').concat($$('.n-editor .n-act a')).map(a => a.getAttribute('href'));
/* The clamp list and the section. `seen` notes the states on the screen; the server of this scenario calls a clamp
   free when it starts left of x = 100. An answer waits while world.hold is an unresolved promise. */
const states = () => $$('.n-clamp').map(b => b.dataset.state).join();
const asked = () => calls.filter(c => c[1] === '/api/clamps').length;
const field = async (sel, v, type) => { const i = $(sel); i.value = v; i.dispatchEvent(new Ev(type || 'input', { bubbles: true })); await wait(1); };
async function clampScene(out) {
  let release; const hold = () => { world.hold = new Promise(r => { release = r; }); };
  const x0 = '#job-keepouts .ko-num', folds = () => $$('#job-keepouts .ko-coords').map(d => !!d.open);
  out.folds = [folds(), $$('#job-keepouts .ko-card').map(c => c.querySelectorAll('.ko-num').length - c.querySelectorAll('.ko-coords .ko-num').length)];
  hold(); $$('.n-steps button')[1].click(); await wait(40);
  out.waiting = states(); release(); await wait(40);
  out.answered = states(); out.icons = $$('.n-state').map(e => e.className);
  hold(); await field(x0, '5'); out.edited = states(); await wait(40);
  await field(x0, '7'); release(); world.hold = null; await wait(3); out.late = states();    // the answer is for 5
  await wait(60); out.again = states();
  const before = asked(); await field(x0, ''); await wait(40); out.invalid = [states(), asked() - before]; out.folds.push(folds());
  await field(x0, '8'); await wait(40); out.fixed = states();
  hold(); await field('#job-count', '2'); await wait(40); out.typing = states();             // the field is not left yet
  await field('#job-count', '2', 'change'); out.count = states(); release(); await wait(60); out.counted = states();
  hold(); doc.dispatchEvent(new Ev('boardcam', { detail: 'sources' })); await wait(3); out.library = states(); release(); await wait(60); out.rechecked = states();
  const good = world.clamps;
  world.clamps = () => ({ status: 500 }); await field(x0, '9'); await wait(40); out.failed = [states(), $('.n-why').textContent];
  world.clamps = good; $('.n-clamps .btn').click(); await wait(60); out.retried = states();
  world.clamps = () => ({}); await field(x0, '10'); await wait(40); out.empty = states();
  world.clamps = z => ({ clamps: z.map(c => ({ id: c.id, state: 'ok' })), refusals: [], notes: [] }); await field(x0, '11'); await wait(40); out.strange = states();
  world.clamps = z => ({ clamps: z.map(c => ({ id: c.id + 'x', state: 'free' })), refusals: [], notes: [] }); await field(x0, '12'); await wait(40); out.others = states();
  world.clamps = good; world.gen = Object.assign({}, world.gen, { ok: false, verdict: 'bad' });
  await field(x0, '13'); await wait(40); out.before = states(); await step(3); await primary(); await step(1); out.badRun = states();
  out.dims = $$('.n-over text').map(e => e.textContent);
  const last = () => calls.filter(c => c[1].startsWith('/api/section')).slice(-1)[0][1].split('section_y=')[1];
  $('.n-grip').dispatchEvent(new Ev('keydown', { key: 'ArrowUp' })); await wait(40); out.cut = [last(), $('.n-cut input').value];
  await field('.n-cut input', '900'); await wait(40); out.cut.push(last());
  out.levels = $$('.n-cut text').map(e => e.textContent);
}
async function saveScene(out) {
  const at = () => $$('.n-steps button').findIndex(b => b.classList.contains('on'));
  const click = async s => { $(s).click(); await wait(60); };
  const saves = () => calls.filter(c => c[0] === 'POST' && c[1] === '/api/jobs').length;
  const question = s => { const q = $(s); return q.hidden ? null : q.childNodes[0].textContent; };
  // another job in place of the open one
  await field('#job-notes', 'x'); await click('.n-back');
  const read = () => calls.filter(c => c[1] === '/api/jobs/j1').length, before = read();
  await click('#job-list .row.sel'); out.back = [$('#job-notes').value, read() - before, vis($('#job-editor'))]; await click('.n-back');
  await click('#job-new');
  out.leave = question('.n-list .confirm'); out.kept = $('#job-name').value;
  $$('.n-list .confirm button')[1].click(); await wait(20); out.stayed = [question('.n-list .confirm'), $('#job-name').value];
  await click('#job-new'); await click('.n-list .confirm button');
  out.fresh = $('#job-name').value;
  // no name, a bad name: the step with the field opens
  await step(2); await click('#job-save'); out.noName = [$('#job-error').textContent, at(), doc.activeElement.id, saves()];
  await field('#job-name', 'a/b', 'change'); await step(1); await click('#job-save'); out.badName = [$('#job-error').textContent, at(), saves()];
  const asks = () => { const e = new Ev('beforeunload'); (box.on.beforeunload || []).forEach(f => f(e)); return e.defaultPrevented; };
  out.closing = [asks()];
  // the name of another job
  await field('#job-name', 'j1', 'change'); await click('#job-save'); out.replace = [question('#job-ask'), saves()];
  $$('#job-ask button')[1].click(); await wait(20); out.cancelled = [question('#job-ask'), saves()];
  await click('#job-save'); await click('#job-ask button'); out.replaced = [question('#job-ask'), saves()];
  await field('#job-notes', 'y'); await click('#job-save'); out.own = [question('#job-ask'), saves()];
  out.closing.push(asks()); await field('#job-notes', 'z'); out.closing.push(asks());
  // surfacing: a result belongs to its numbers, an empty field is not replaced by a number
  $$('.tab')[3].click(); const main = () => $$('#tab-surface .n-act > *').filter(vis).map(e => e.id + ' ' + (e.getAttribute('href') || '')).join();
  out.main = [main()]; await click('#surf-generate'); out.main.push(main()); out.surface = [vis($('#surf-result-card'))]; out.shown = [vis($('#surf-preview-img')), vis($('#surf-layout'))];
  await field('#surf-depth', '3'); out.main.push(main());
  world.safe = false; await click('#surf-generate'); out.main.push(main()); world.safe = true;      // a program that failed the check
  await field('#surf-depth', ''); out.surface.push(vis($('#surf-result-card')));
  await click('#surf-generate'); const wrong = () => $$('.number-error').map(e => e.closest('label').querySelector('input').id + ': ' + e.textContent).join(); out.empty = [wrong(), doc.activeElement.id, calls.filter(c => c[1] === '/api/surface').length];
  await field('#surf-depth', '0'); await click('#surf-generate'); out.empty.push(wrong());
  await field('#surf-depth', '2'); $('#surf-generate').click(); await field('#surf-depth', '3'); await wait(60); out.surface.push(vis($('#surf-result-card'))); out.empty.push(wrong());
  // without a material nothing is calculated, the step with its field opens; saving is allowed
  const count = u => calls.filter(c => c[1] === u).length, was = [count('/api/plan'), count('/api/generate')];
  $$('.tab')[0].click(); await wait(20); await field('#job-material', '', 'change'); await step(2); const says = s => $(s).textContent;
  out.material = [at(), says('.n-bits .n-refusal .msg') || says('.n-bits .n-refusal')]; await step(3); await primary(); out.material.push(at(), says('#job-error'), doc.activeElement.id);
  await primary(); out.material.push(at(), count('/api/plan') - was[0], count('/api/generate') - was[1]);
  await field('#job-material', 'walnut', 'change'); out.material.push(says('#job-error')); await primary(); out.material.push(at(), count('/api/plan') - was[0]);
  // a name in any language, spaces are replaced
  await field('#job-name', ' \u0417\u0432\u0435\u0437\u0434\u0430  2 '); out.anyName = [box.BoardcamApp.state.job.name, saves()]; await click('#job-save'); out.anyName.push($('#job-error').textContent, saves());
}
async function sketchScene(out) {
  const C = box.BoardcamCrop, sent = () => world.traced.slice(-1)[0], note = () => $('#sketch-notes').children.map(e => e.className + ' ' + e.textContent);
  C.cut = () => 'cut'; C.turned = (_, deg) => 'turned ' + deg;
  const files = []; box.Image = class { set src(v) { files.push(v); setTimeout(() => this.onload(), 1); } }; box.FileReader = class { readAsDataURL(f) { this.onload({ target: { result: f.url } }); } };
  world.traced = [];
  world.sizes = { rotate: 90, size: [150, 0], thickness: 18, pocket_depth: 12, guessed: ['pocket_depth'], read: [{ label: '150', meaning: 'width' }], notes: [], skipped: ['hole'] };
  world.trace = b => b.save && b.name === 'old' && !b.overwrite ? { status: 409, error: { code: 'errors.sketch.exists', params: { name: 'old' } } } : Object.assign({ image: [90, 60], outline: [[1, 2], [3, 4], [5, 6]], pocket: [], pocket_found: false, size: [150, 100], cut_size: [149.8, 99.9], drawn_ratio: 1, wall: null, warnings: ['w'], errors: b.thickness < 5 ? ['thin'] : [] }, b.save ? { name: b.name, code: 'CODE', mtime: 1 } : {});
  const click = async s => { $(s).click(); await wait(60); };
  $$('.tab')[0].click(); await click('#job-from-sketch');
  const load = async url => { $('#sketch-file-input').files = [{ type: 'image/png', url }]; $('#sketch-file-input').dispatchEvent(new Ev('change')); await wait(40); };
  await load('photo'); out.before = [vis($('#sketch-check')), vis($('#sketch-fallback'))];
  await click('#sketch-submit');
  out.read = ['#sketch-w', '#sketch-h', '#sketch-thick', '#sketch-depth'].map(s => $(s).value); out.holder = $('#sketch-h').placeholder;
  out.guessed = $$('#sketch-check input.guessed').map(e => e.id); out.sent = Object.assign({}, sent()); out.turned = $('#sketch-traced').src;
  out.path = $('#sketch-line-outline').getAttribute('d'); out.notes = note(); out.ready = !$('#sketch-make').disabled;
  await field('#sketch-w', ''); await wait(40); out.noSize = [$('#sketch-make').disabled, $('#sketch-check-error').textContent, world.traced.length];
  await field('#sketch-w', '160'); out.waiting = $('#sketch-make').disabled; await wait(40); out.edited = [sent().size, $('#sketch-make').disabled];
  await field('#sketch-thick', '4'); await wait(40); out.refused = [$('#sketch-make').disabled, note()[0]]; await field('#sketch-thick', '18'); await wait(40);
  await field('#sketch-h', '80'); await wait(40); await click('#sketch-turn'); out.turn = [sent().rotate, sent().size];
  $('#sketch-auto-job').checked = false; $('#sketch-name').value = 'old'; await click('#sketch-make'); out.ask = [$('#sketch-make-ask').childNodes[0].textContent, vis($('#sketch-result-card'))];
  await click('#sketch-make-ask button'); out.made = [sent().overwrite, vis($('#sketch-result-card')), $('#sketch-code-view').textContent];
  await load('another'); out.after = [vis($('#sketch-check')), $('#sketch-make').disabled];
  world.sizes = { status: 502, error: { code: 'errors.sketch.recognition', params: { err: 'busy' } } }; await click('#sketch-submit');
  out.unread = [vis($('#sketch-check')), $('#sketch-error').textContent, $$('#sketch-check input.guessed').length, $('#sketch-make').disabled];
  const reads = () => calls.filter(c => c[1] === '/api/sketch/read').length, was = reads();
  $('#sketch-model').value = ''; $('#sketch-model').dispatchEvent(new Ev('change')); await click('#sketch-submit'); out.byHand = [reads() - was, $('#sketch-draw').disabled, $('#sketch-error').textContent];
}
async function laserScene(out) {
  const L = id => $('#laser-' + id), sent = []; const set = (id, v) => field('#laser-' + id, v, 'change'); const go = async () => { L('generate').click(); await wait(60); };
  const main = () => $$('#tab-laser .n-act > *').filter(vis).map(e => e.id + ' ' + (e.getAttribute('href') || '')).join();
  world.bad = false;
  world.laser = b => { sent.push(b); const ok = !world.bad; return { ok, safe: ok, refused: !ok, saved: ok, files: ok ? [{ url: '/runs/laser/s/nc/01.nc' }] : undefined, warnings: [], errors: ok ? [] : [{ code: 'laser.lint.g0_beam', params: { ln: 7, n: 1 } }], preview_svg: '<svg/>', preview: 'G0', summary: { mode: b.mode, est_time_min: 1, beam_min: 1, path_m: 1, overscan: 0 } }; };
  $('.tab[data-tab="laser"]').click(); await wait(60);
  out.empty = [L('power').value, L('speed').value, L('mode').value];
  await go(); out.noPower = [sent.length, $$('.number-error').map(e => e.closest('label').querySelector('input').id).join()];
  await set('power', '30'); await set('speed', '3000'); await go(); out.noText = [sent.length, L('error').textContent];
  await set('text', 'Ok'); await go(); out.fill = sent[0]; out.main = [main()];
  await set('power', '31'); out.main.push(main(), vis(L('result-card')));
  world.bad = true; await go(); out.main.push(main()); out.reason = L('messages').textContent; world.bad = false;
  await set('op', 'cut'); await set('preset', 'plywood-6-cut'); await go(); out.cut = sent.slice(-1)[0];
  await set('op', 'grid'); out.hidden = [vis(L('text')), vis(L('power')), vis(L('powers'))]; await go(); out.grid = sent.slice(-1)[0];
}
const edit = async v => { const c = $('#job-count'); c.value = v; c.dispatchEvent(new Ev('change', { bubbles: true })); await wait(40); };
(async () => {
  const out = {};
  doc.dispatchEvent(new Ev('DOMContentLoaded')); await wait(150);
  const srcs = s => $$(s + ' .thumb img').map(e => e.getAttribute('src'));
  out.thumbs = { jobs: srcs('#job-list'), failed: $$('#job-list .thumb').map(e => e.getAttribute('aria-label')), most: drawing.most,
    bits: $$('#tools-body .thumb path').length === read('data/tools.json').length, clamps: $$('#clamps-body .thumb rect').length };
  $$('#job-list .row')[0].click(); await wait(100);
  out.thumbs.shape = srcs('#job-shape-thumb').length;
  $('.tab[data-tab="runs"]').click(); await wait(50); out.thumbs.runs = srcs('#runs-body'); $$('.tab')[0].click(); await wait(20);
  out.rail = !!$('.n-rail');
  out.editor = vis($('#job-editor'));
  if (SCENE === 'clamps') await clampScene(out);
  else if (SCENE === 'save') await saveScene(out);
  else if (SCENE === 'sketch') await sketchScene(out);
  else if (SCENE === 'laser') await laserScene(out);
  else if (UI === 'new') {
    out.leftBehind = $$('#tab-jobs > .cols input, #tab-jobs > .cols select, #tab-jobs > .cols textarea, #tab-jobs > .cols button').map(e => e.id);
    out.blank = $$('.n-blank tr').map(r => r.dataset.param);
    out.leftOut = ['surface', 'relief', 'laser'].map(n => $$('#tab-' + n + ' > .cols').map(c => c.querySelectorAll('input').concat(c.querySelectorAll('select'), c.querySelectorAll('button'), c.querySelectorAll('a')).map(e => e.id)).flat());
    // the menu, the three ways to begin a job, the sketch page without a tab
    $$('.n-menu .n-seg button')[1].click(); out.theme = [doc.documentElement.dataset.theme, box.localStorage.getItem('boardcam.theme'), !!$('.n-menu #lang'), $$('.n-menu .ui-mode button').length];
    $('.n-back').click(); await wait(20); const ways = () => vis($('.n-ways')); out.ways = [ways()]; $('.n-create').click(); out.ways.push(ways()); $('#job-from-sketch').click(); await wait(20);
    out.sketch = [vis($('#sketch-dropzone')), vis($('.tab[data-tab="sketch"]')), $('.tab[data-tab="jobs"]').classList.contains('active'), $('.n-title').textContent];
    $('.n-back').click(); await wait(20); out.ways.push(ways()); $('#job-list .row.sel').click(); await wait(60); out.returned = vis($('.n-editor'));
    await step(2);
    out.bits = $$('.n-bits .n-op').length;
    out.plans = calls.filter(c => c[1] === '/api/plan').length;
    await step(3); await primary();
    out.checked = steps();
    await step(4);
    out.settings = [$$('.n-set').length, $('.n-facts').querySelectorAll('dd').length];
    out.links = links(); out.viewer = !!$('.n-view-3d #run-viewer');
    $('.tab[data-tab="runs"]').click(); await wait(50); out.viewerInRuns = !!$('#run-detail #run-viewer');
    $$('.tab')[0].click(); await wait(50);
    await edit('3');
    out.edited = { steps: steps(), links: links(), note: vis($('#job-stale')), tag: $('.n-tag').textContent !== '' };
    world.gen = Object.assign({}, world.gen, { ok: false, verdict: 'bad' });
    plan.tools.profile = Object.assign({}, plan.tools.profile, { rpm: 18000, dial: 3.24 });
    await step(3); await primary(); await step(4);
    out.twoSettings = $$('.n-set').map(e => e.textContent.replace(/[^\d. ]/g, '').trim().split(/\s+/));
    out.bad = { steps: steps(), links: links(), banner: $('.n-canvas .banner').className };
    world.plan = { ok: false, tools: {}, ops: [], notes: [], refusals: [{ level: 'error', code: 'selection.keepout_over_part', params: {} }] };
    await edit('4'); await step(3);
    await primary();
    out.refused = { steps: steps(), generated: calls.filter(c => c[1] === '/api/generate').length };
    $('.n-refusal button').click(); await wait(20);
    out.fixOn = $$('.n-steps button').findIndex(b => b.classList.contains('on'));
  }
  out.asked = calls.filter(c => /clamps|section/.test(c[1])).length;
  $$('.ui-mode button')[UI === 'new' ? 1 : 0].click();
  out.draft = JSON.parse(box.sessionStorage.getItem('boardcam.draft')).job.options.count;
  out.moving = (() => { const e = new Ev('beforeunload'); (box.on.beforeunload || []).forEach(f => f(e)); return e.defaultPrevented; })();
  out.saved = box.localStorage.getItem('boardcam.ui');
  out.errors = errors;
  console.log(JSON.stringify(out));
})().catch(e => { console.error(e.stack); process.exit(1); });
