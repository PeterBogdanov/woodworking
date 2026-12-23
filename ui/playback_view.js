(function () {
  'use strict';

  function resolvePlayback() {
    if (typeof window !== 'undefined' && window.BoardcamPlayback) {
      return window.BoardcamPlayback;
    }
    if (typeof globalThis !== 'undefined' && globalThis.BoardcamPlayback) {
      return globalThis.BoardcamPlayback;
    }
    if (typeof require === 'function') {
      try {
        return require('./playback.js');
      } catch (e) {
        return null;
      }
    }
    return null;
  }

  function getGlobalObject() {
    if (typeof window !== 'undefined') return window;
    if (typeof globalThis !== 'undefined') return globalThis;
    return null;
  }

  function parseHexColor(value) {
    if (typeof value !== 'string') return null;
    var h = value.replace(/^\s+|\s+$/g, '');
    if (h.charAt(0) === '#') h = h.substring(1);
    if (/^[0-9a-fA-F]{6}$/.test(h)) {
      return [
        parseInt(h.substring(0, 2), 16) / 255,
        parseInt(h.substring(2, 4), 16) / 255,
        parseInt(h.substring(4, 6), 16) / 255
      ];
    }
    if (/^[0-9a-fA-F]{3}$/.test(h)) {
      return [
        parseInt(h.charAt(0) + h.charAt(0), 16) / 255,
        parseInt(h.charAt(1) + h.charAt(1), 16) / 255,
        parseInt(h.charAt(2) + h.charAt(2), 16) / 255
      ];
    }
    return null;
  }

  function pad2(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function formatTime(seconds) {
    if (!(seconds > 0)) seconds = 0;
    var s = Math.floor(seconds);
    var m = Math.floor(s / 60);
    s = s % 60;
    return m + ':' + pad2(s);
  }

  function toText(value) {
    if (value === null || value === undefined) return '';
    return String(value);
  }

  function setElementText(el, value) {
    var text = toText(value);
    if (el.textContent !== text) el.textContent = text;
  }

  function setNodeText(node, value) {
    var text = toText(value);
    if (node.nodeValue !== text) node.nodeValue = text;
  }

  function messageOf(err) {
    if (err === null || err === undefined) return 'Error';
    if (typeof err === 'string') return err;
    if (err.message !== undefined && err.message !== null) return String(err.message);
    return String(err);
  }

  var STOP_EPS = 1e-6;

  function BoardcamPlaybackView(opts) {
    opts = opts || {};

    var root = opts.root;
    var viewer = opts.viewer || {};
    var translate = opts.t || function (key) { return key; };
    var files = opts.files || [];
    var load = opts.load;
    var PB = resolvePlayback();

    if (!PB) throw new Error('BoardcamPlayback is not loaded');

    var doc = root.ownerDocument || (typeof document !== 'undefined' ? document : null);

    while (root.firstChild) root.removeChild(root.firstChild);

    var panel = doc.createElement('div');
    panel.className = 'playback';

    var programLabel = doc.createElement('label');
    programLabel.appendChild(doc.createTextNode(translate('playback.program')));
    var programSelect = doc.createElement('select');
    for (var fi = 0; fi < files.length; fi++) {
      var fileOption = doc.createElement('option');
      fileOption.value = files[fi].name;
      fileOption.textContent = files[fi].name;
      programSelect.appendChild(fileOption);
    }
    programLabel.appendChild(programSelect);
    panel.appendChild(programLabel);

    var playButton = doc.createElement('button');
    playButton.type = 'button';
    playButton.className = 'btn';
    playButton.textContent = translate('playback.play');
    panel.appendChild(playButton);

    var range = doc.createElement('input');
    range.type = 'range';
    range.className = 'playback-seek';
    range.min = '0';
    range.max = '1000';
    range.step = '1';
    range.value = '0';
    range.setAttribute('aria-label', translate('playback.title'));
    panel.appendChild(range);

    var speedLabel = doc.createElement('label');
    speedLabel.appendChild(doc.createTextNode(translate('playback.speed')));
    var speedSelect = doc.createElement('select');
    var speedOptions = [1, 5, 20, 60, 200];
    for (var si = 0; si < speedOptions.length; si++) {
      var speedOption = doc.createElement('option');
      speedOption.value = String(speedOptions[si]);
      speedOption.textContent = speedOptions[si] + 'x';
      if (speedOptions[si] === 20) speedOption.selected = true;
      speedSelect.appendChild(speedOption);
    }
    speedSelect.value = '20';
    speedLabel.appendChild(speedSelect);
    panel.appendChild(speedLabel);

    var rapidsLabel = doc.createElement('label');
    var rapidsCheck = doc.createElement('input');
    rapidsCheck.type = 'checkbox';
    rapidsCheck.checked = true;
    rapidsLabel.appendChild(rapidsCheck);
    rapidsLabel.appendChild(doc.createTextNode(translate('playback.rapids')));
    panel.appendChild(rapidsLabel);

    var info = doc.createElement('div');
    info.className = 'kv playback-info';

    var timeSpan = doc.createElement('span');
    var positionSpan = doc.createElement('span');
    var toolSpan = doc.createElement('span');
    var lineSpan = doc.createElement('span');

    info.appendChild(timeSpan);
    info.appendChild(positionSpan);
    info.appendChild(toolSpan);
    info.appendChild(lineSpan);

    var stopNode = doc.createTextNode('');
    info.appendChild(stopNode);
    var errorNode = doc.createTextNode('');
    info.appendChild(errorNode);

    panel.appendChild(info);
    root.appendChild(panel);

    var state = {
      time: 0,
      total: 0,
      playing: false,
      file: null
    };

    var parsed = null;
    var tl = null;
    var scale = 1;
    var stopTimes = [];
    var toolInfos = [];

    var offset = opts.offset || [0, 0];
    var offX = Number(offset[0]) || 0;
    var offY = Number(offset[1]) || 0;

    var speed = 20;
    var lastTimestamp = null;
    var framePending = false;
    var frameId = null;
    var frameToken = 0;
    var loadSeq = 0;
    var disposed = false;
    var loading = false;

    function hasMoves() {
      return !!(parsed && parsed.kind && parsed.kind.length > 0);
    }

    function updatePlayButton() {
      setElementText(playButton, translate(state.playing ? 'playback.pause' : 'playback.play'));
    }

    function isAtStop(time) {
      for (var i = 0; i < stopTimes.length; i++) {
        if (Math.abs(time - stopTimes[i]) <= STOP_EPS) return true;
      }
      return false;
    }

    function updateViewAndDom() {
      var current = null;
      var n = parsed && parsed.kind ? parsed.kind.length : 0;

      if (parsed && tl && n > 0) {
        var rawTime = scale ? state.time / scale : 0;
        current = PB.at(parsed, tl, rawTime);
      }

      var px = 0;
      var py = 0;
      var pz = 0;
      var toolName = '';
      var lineNumber = 0;

      if (current) {
        px = current.x - offX;
        py = current.y - offY;
        pz = current.z;
        if (current.tool >= 0 && current.tool < toolInfos.length) {
          toolName = toolInfos[current.tool].name;
        }
        lineNumber = current.line + 1;

        var tool = null;
        if (current.tool >= 0 && current.tool < toolInfos.length) {
          tool = toolInfos[current.tool].view;
        }
        if (viewer.setPathProgress) {
          viewer.setPathProgress(current.move, current.frac, [px, py, pz], tool);
        }
      } else {
        if (viewer.setPathProgress) {
          viewer.setPathProgress(0, 0, null, null);
        }
      }

      setElementText(timeSpan, translate('playback.time', {
        now: formatTime(state.time),
        total: formatTime(state.total)
      }));
      setElementText(positionSpan, translate('playback.position', {
        x: current ? px : 0,
        y: current ? py : 0,
        z: current ? pz : 0
      }));
      setElementText(toolSpan, translate('playback.tool', {
        name: toolName
      }));
      setElementText(lineSpan, translate('playback.line', {
        n: lineNumber
      }));
      setNodeText(stopNode, isAtStop(state.time) ? translate('playback.stop') : '');

      var rangeValue = 0;
      if (state.total > 0) {
        rangeValue = Math.round(state.time / state.total * 1000);
        if (rangeValue < 0) rangeValue = 0;
        else if (rangeValue > 1000) rangeValue = 1000;
      }
      var rangeText = String(rangeValue);
      if (range.value !== rangeText) range.value = rangeText;

      updatePlayButton();
    }

    function scheduleFrame() {
      if (framePending) return;
      var g = getGlobalObject();
      var raf = g && g.requestAnimationFrame;
      if (typeof raf !== 'function') return;

      framePending = true;
      var token = ++frameToken;
      var id = raf(function (ts) {
        if (token !== frameToken) return;
        framePending = false;
        frameId = null;
        onFrame(ts);
      });
      if (token === frameToken && framePending) {
        frameId = (id === null || id === undefined) ? null : id;
      }
    }

    function cancelFrame() {
      frameToken++;
      if (framePending) {
        var g = getGlobalObject();
        var caf = g && g.cancelAnimationFrame;
        if (frameId !== null && typeof caf === 'function') caf(frameId);
      }
      framePending = false;
      frameId = null;
    }

    function advance(realSeconds) {
      if (!state.playing) return;
      var dt = realSeconds;
      if (!(dt > 0)) return;
      if (dt > 0.25) dt = 0.25;

      var target = state.time + dt * speed;
      var stopAt = null;

      for (var i = 0; i < stopTimes.length; i++) {
        var st = stopTimes[i];
        if (st > state.time + STOP_EPS && st <= target + STOP_EPS) {
          if (st <= state.total + STOP_EPS) stopAt = st;
          break;
        }
      }

      if (stopAt !== null && stopAt < state.total - STOP_EPS) {
        state.time = stopAt;
        state.playing = false;
        lastTimestamp = null;
        cancelFrame();
        updateViewAndDom();
        return;
      }

      if (target >= state.total) {
        state.time = state.total;
        state.playing = false;
        lastTimestamp = null;
        cancelFrame();
        updateViewAndDom();
        return;
      }

      state.time = target;
      updateViewAndDom();
    }

    function onFrame(ts) {
      if (!state.playing || disposed) return;
      if (typeof ts !== 'number' || isNaN(ts)) {
        ts = (typeof Date !== 'undefined' ? Date.now() : 0);
      }
      if (lastTimestamp === null) {
        lastTimestamp = ts;
        scheduleFrame();
        return;
      }

      var dt = (ts - lastTimestamp) / 1000;
      lastTimestamp = ts;
      if (!(dt > 0)) dt = 0;

      advance(dt);
      if (state.playing) scheduleFrame();
    }

    function play() {
      if (loading || !hasMoves() || state.playing) return;

      if (!(state.total > 0)) {
        state.time = 0;
        state.playing = false;
        lastTimestamp = null;
        cancelFrame();
        updateViewAndDom();
        return;
      }

      var restarted = false;
      if (state.time >= state.total - STOP_EPS) {
        state.time = 0;
        restarted = true;
      }

      state.playing = true;
      lastTimestamp = null;

      if (restarted) updateViewAndDom();
      else updatePlayButton();
      scheduleFrame();
    }

    function pause() {
      if (!state.playing) return;
      state.playing = false;
      lastTimestamp = null;
      cancelFrame();
      updatePlayButton();
    }

    function seekFromRange() {
      if (loading || !hasMoves()) return;

      var value = parseFloat(range.value);
      if (!(value >= 0)) value = 0;
      if (value > 1000) value = 1000;

      state.time = state.total > 0 ? state.total * value / 1000 : 0;
      lastTimestamp = null;

      if (state.playing && state.total > 0 && state.time >= state.total - STOP_EPS) {
        state.playing = false;
        cancelFrame();
      }

      updateViewAndDom();
    }

    function findFile(name) {
      for (var i = 0; i < files.length; i++) {
        if (files[i] && files[i].name === name) return files[i];
      }
      return { name: name };
    }

    function showError(err) {
      loading = false;
      state.playing = false;
      state.time = 0;
      state.total = 0;
      lastTimestamp = null;
      cancelFrame();

      parsed = null;
      tl = null;
      scale = 1;
      stopTimes = [];
      toolInfos = [];

      playButton.disabled = true;
      range.disabled = true;
      range.value = '0';

      setElementText(timeSpan, '');
      setElementText(positionSpan, '');
      setElementText(toolSpan, '');
      setElementText(lineSpan, '');
      setNodeText(stopNode, '');
      setNodeText(errorNode, messageOf(err));

      updatePlayButton();
      if (viewer.setPathProgress) {
        viewer.setPathProgress(0, 0, null, null);
      }
    }

    function applyProgram(text, name, file) {
      loading = false;
      state.file = name;
      state.playing = false;
      state.time = 0;
      lastTimestamp = null;
      cancelFrame();

      parsed = PB.parse(text);
      tl = PB.timeline(parsed, {});

      var rawTotal = tl.total || 0;
      if (file && file.minutes > 0 && rawTotal > 0) {
        scale = (file.minutes * 60) / rawTotal;
        state.total = file.minutes * 60;
      } else {
        scale = 1;
        state.total = rawTotal;
      }

      var n = parsed.kind.length;
      var toolsCfg = opts.tools || {};
      var parsedTools = parsed.tools || [];
      var toolColors = [];
      var fallbackComputed = false;
      var fallbackNum = null;

      toolInfos = [];

      for (var i = 0; i < parsedTools.length; i++) {
        var pt = parsedTools[i] || {};
        var num = pt.num;

        if (num === null || num === undefined) {
          if (!fallbackComputed) {
            fallbackComputed = true;
            if (typeof opts.toolOf === 'function') {
              try {
                fallbackNum = opts.toolOf(name);
              } catch (e) {
                fallbackNum = null;
              }
            }
          }
          num = fallbackNum;
        }

        var cfg = null;
        if (num !== null && num !== undefined) {
          cfg = toolsCfg[String(num)] || null;
        }

        var color = null;
        if (cfg && cfg.color) color = parseHexColor(cfg.color);
        if (!color) color = [0.85, 0.2, 0.1];
        toolColors.push(color);

        var toolName = '';
        if (cfg && cfg.name !== undefined && cfg.name !== null && String(cfg.name) !== '') {
          toolName = String(cfg.name);
        } else if (pt.name !== undefined && pt.name !== null) {
          toolName = String(pt.name);
        }

        var toolView = null;
        if (cfg) {
          toolView = {
            dia: cfg.dia,
            len: cfg.len,
            type: cfg.type,
            angle: cfg.angle
          };
        }

        toolInfos.push({
          name: toolName,
          view: toolView
        });
      }

      if (toolColors.length === 0 && n > 0) {
        toolColors.push([0.85, 0.2, 0.1]);
        toolInfos.push({
          name: '',
          view: null
        });
      }

      var layerData = PB.layers(parsed, {
        rapid: [0.6, 0.6, 0.6],
        tools: toolColors
      });

      var basePositions = layerData.positions;
      var positions = new Float32Array(basePositions.length);
      positions.set(basePositions);

      for (var j = 0; j < n; j++) {
        var o = j * 6;
        positions[o] -= offX;
        positions[o + 1] -= offY;
        positions[o + 3] -= offX;
        positions[o + 4] -= offY;
      }

      if (viewer.setPath) {
        viewer.setPath(positions, layerData.colors, parsed.kind);
      }

      stopTimes = [];
      var pauses = parsed.pauses || [];
      for (var pi = 0; pi < pauses.length; pi++) {
        var p = pauses[pi];
        if (!p || !p.stop) continue;

        var move = p.move;
        if (!(move >= 0)) move = 0;
        if (move > n) move = n;

        var rawStop = tl.t[move];
        if (!(rawStop >= 0)) rawStop = 0;
        stopTimes.push(rawStop * scale);
      }

      stopTimes.sort(function (a, b) { return a - b; });

      var uniqueStops = [];
      for (var k = 0; k < stopTimes.length; k++) {
        if (uniqueStops.length === 0 ||
            Math.abs(stopTimes[k] - uniqueStops[uniqueStops.length - 1]) > 1e-9) {
          uniqueStops.push(stopTimes[k]);
        }
      }
      stopTimes = uniqueStops;

      playButton.disabled = n === 0;
      range.disabled = n === 0;
      range.value = '0';
      setNodeText(errorNode, '');

      updateViewAndDom();
    }

    function loadProgram(name) {
      var seq = ++loadSeq;
      var file = findFile(name);

      loading = true;
      state.file = name;
      state.playing = false;
      state.time = 0;
      lastTimestamp = null;
      cancelFrame();
      updatePlayButton();

      range.value = '0';
      setNodeText(errorNode, '');

      if (viewer.setPathProgress) {
        viewer.setPathProgress(0, 0, null, null);
      }

      var result;
      try {
        result = typeof load === 'function' ? load(name) : '';
      } catch (err) {
        if (seq === loadSeq && !disposed) showError(err);
        return;
      }

      if (result && typeof result.then === 'function') {
        result.then(function (text) {
          if (seq !== loadSeq || disposed) return;
          applyProgram(text, name, file);
        }, function (err) {
          if (seq !== loadSeq || disposed) return;
          showError(err);
        });
      } else {
        if (seq !== loadSeq || disposed) return;
        applyProgram(result, name, file);
      }
    }

    function stop() {
      state.playing = false;
      lastTimestamp = null;
      cancelFrame();
      updatePlayButton();

      if (viewer.setPathProgress) {
        viewer.setPathProgress(0, 0, null, null);
      }
    }

    function dispose() {
      disposed = true;
      loadSeq++;
      loading = false;
      stop();

      while (root.firstChild) root.removeChild(root.firstChild);

      if (viewer.setPath) {
        viewer.setPath(new Float32Array(0), new Float32Array(0), new Uint8Array(0));
      }
    }

    function stepForTests(seconds) {
      if (!state.playing) return;
      advance(seconds);
    }

    playButton.addEventListener('click', function () {
      if (loading || !hasMoves()) return;
      if (state.playing) pause();
      else play();
    });

    range.addEventListener('input', seekFromRange);
    range.addEventListener('change', seekFromRange);

    programSelect.addEventListener('change', function () {
      loadProgram(programSelect.value);
    });

    speedSelect.addEventListener('change', function () {
      var value = parseFloat(speedSelect.value);
      speed = value > 0 ? value : 20;
    });

    rapidsCheck.addEventListener('change', function () {
      if (viewer.setRapidsVisible) {
        viewer.setRapidsVisible(!!rapidsCheck.checked);
      }
    });

    if (viewer.setRapidsVisible) {
      viewer.setRapidsVisible(rapidsCheck.checked);
    }

    if (files.length > 0) {
      programSelect.value = files[0].name;
      loadProgram(files[0].name);
    } else {
      playButton.disabled = true;
      range.disabled = true;
      loading = false;
      updatePlayButton();
      updateViewAndDom();
    }

    return {
      stop: stop,
      dispose: dispose,
      _state: function () {
        return {
          time: state.time,
          total: state.total,
          playing: state.playing,
          file: state.file
        };
      },
      _step: stepForTests
    };
  }

  if (typeof window !== 'undefined') {
    window.BoardcamPlaybackView = BoardcamPlaybackView;
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = BoardcamPlaybackView;
  }
}());
