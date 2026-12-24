/* ui/direct.js — surfacing, relief and laser in the new look, laid out like a job: the drawing on the left, the fields on the
   right, one main button at the bottom. It only moves the elements of index.html; the calculation, the checks and the
   gate of the downloads stay in app.js, which says with the event `direct` that a result has appeared or is void. */
(function () {
'use strict';
window.BoardcamDirect = function (opt) {
  var h = window.BoardcamApp.h, text = opt.text, more = opt.more;
  function $(sel, from) { return (from || document).querySelector(sel); }
  /* 'id' or ['id', 'key of a shorter name']: under a heading the long name of the classic page is not needed */
  function field(f) {
    var label = $('#' + [].concat(f)[0]).closest('label');
    if (Array.isArray(f)) $('span', label).setAttribute('data-i18n', f[1]);
    return label;
  }
  function grid(fields) { return h('div', { class: fields.length === 3 ? 'grid2 n-three' : 'grid2' }, fields.map(field)); }
  function part(id) { return $('#laser-' + id); }
  function hint(key) { return text('p', key, 'hint'); }

  /* o.views: [{title, hint, node}], the first one is the blank, the others belong to the result. */
  function page(name, o) {
    var view = 0, shown = false, links = o.links.map(function (id) { return $('#' + id); });
    var make = $('#' + o.make), card = $('#' + o.card), note = h('p', { class: 'hint n-caption' });
    var tabs = o.views.map(function (v, i) {
      return h('button', { type: 'button', 'data-i18n': v.title, onclick: function () { view = i; draw(); } });
    });
    var clamps = more('new.clamps', [hint(o.clampsHint || 'relief.keepoutsHint'), $('#' + o.clamps)]);
    links.forEach(function (a, i) { a.className = 'btn primary'; if (o.names) a.setAttribute('data-i18n', o.names[i]); });
    var work = h('div', { class: 'n-work' }, [
      h('div', { class: 'n-canvas' }, [
        h('div', { class: 'n-tools' }, h('div', { class: 'n-seg' }, tabs)),
        h('div', { class: 'n-view-top' }, o.views.map(function (v) { return v.node; }).concat(note))]),
      h('div', { class: 'n-panel' }, [
        h('div', { class: 'n-scroll n-step' }, [card].concat(o.body, clamps)),
        h('div', { class: 'n-foot' }, [$('#' + o.error), $('#' + o.status), h('div', { class: 'n-act' }, [make].concat(links))])])
    ]);
    $('#tab-' + name).appendChild(work);
    // what has to be corrected is not left inside a closed fold
    make.addEventListener('click', function () { if ($('.ko-errors:not([hidden])', clamps)) clamps.open = true; });

    function draw() {
      var ready = !card.hidden, safe = ready && links.every(function (a) { return a.getAttribute('href'); });
      if (ready !== shown) { shown = ready; view = ready ? 1 : 0; }
      tabs.forEach(function (b, i) {
        b.disabled = i > 0 && !ready;
        b.setAttribute('aria-pressed', String(i === view));
        o.views[i].node.hidden = i !== view;
      });
      var key = o.views[view].hint;
      note.hidden = !key;
      if (key) note.setAttribute('data-i18n', key); else note.removeAttribute('data-i18n');
      note.textContent = key && window.BoardcamI18n.has(key) ? window.BoardcamI18n.t(key) : '';      // at the start the texts are not there yet
      // the program is there: the main button hands it over; any edit brings the calculation back
      make.hidden = safe;
      links.forEach(function (a) { a.hidden = !safe; });
    }
    document.addEventListener('boardcam', function (e) { if (e.detail === 'direct') draw(); });
    draw();
  }

  page('surface', {
    make: 'surf-generate', card: 'surf-result-card', links: ['surf-download'], error: 'surf-error', status: 'surf-status', clamps: 'surf-keepouts',
    views: [{ title: 'new.view.blank', hint: 'surface.layoutHint', node: $('#surf-layout') }, { title: 'new.view.path', node: $('#surf-preview-img') }],
    body: [hint('surface.description'), text('h3', 'new.blankSize'), grid([['surf-width', 'new.blankX'], ['surf-height', 'new.blankY']]),
      text('h3', 'new.toCut'), grid([['surf-depth', 'new.cutDepth'], ['surf-step', 'new.cutStep']]), field('surf-tool'),
      more('new.more.surface', field('surf-overlap'))]
  });
  page('laser', {
    make: 'laser-generate', card: 'laser-result-card', links: ['laser-download'], error: 'laser-error', status: 'laser-status', clamps: 'laser-keepouts',
    clampsHint: 'laser.ui.clampsHint',
    views: [{ title: 'new.view.blank', hint: 'surface.layoutHint', node: $('#laser-layout') }, { title: 'laser.ui.burn', node: $('#laser-picture') }],
    body: [$('#laser-about')].concat(['what', 'source-box', 'src-text', 'src-art', 'src-shape'].map(part), text('h3', 'new.blankSize'), part('blank'),
      text('h3', 'laser.ui.beamTitle'), ['head', 'beam', 'grid-values', 'hatching', 'cutting'].map(part),
      text('h3', 'laser.ui.placeTitle'), part('place'), $('#laser-place-hint'), part('turn'), part('wood'))
  });
  page('relief', {
    make: 'relief-generate', card: 'relief-result-card', links: ['relief-download-rough-nc', 'relief-download-finish-nc'], names: ['new.downloadRough', 'new.downloadFinish'],
    error: 'relief-error', status: 'relief-status', clamps: 'relief-keepouts',
    views: [{ title: 'new.view.blank', hint: 'relief.layoutHint', node: $('#relief-layout') },
      { title: 'new.view.machined', hint: 'relief.machinedHint', node: $('#relief-machined-img') },
      { title: 'relief.depthPreview', node: $('#relief-depth-img') }, { title: 'new.view.relief', node: $('#relief-relief-img') }],
    body: [$('#relief-file-input'), $('#relief-dropzone'), h('div', { class: 'n-photo' }, [$('#relief-img-preview'), $('#relief-clear-file')]),
      text('h3', 'new.reliefSize'), grid([['relief-width', 'new.blankX'], ['relief-height', 'new.blankY'], ['relief-max-depth', 'new.reliefDepth']]),
      text('h3', 'new.blankSize'), grid([['relief-blank-width', 'new.blankX'], ['relief-blank-height', 'new.blankY'], ['relief-stock-thickness', 'new.blankZ']]),
      h('div', { class: 'btns' }, $('#relief-center')),
      text('h3', 'new.step.bits'), field(['relief-rough-tool', 'relief.roughTool']), $('#relief-rough-hint'),
      field(['relief-finish-tool', 'relief.finishTool']), $('#relief-finish-hint'),
      more('relief.params', [grid(['relief-contrast', 'relief-blur', 'relief-edge-crop']), $('#relief-invert').closest('label')]),
      more('new.more.relief', [grid(['relief-offset-x', 'relief-offset-y', 'relief-rough-allowance', 'relief-raster-angle']), hint('relief.rasterHint')])]
  });
};
})();
