// G-code playback timeline for Boardcam
// Plain ES5, no DOM, no dependencies.

function makePauseBefore(parsed, n) {
  var pb = new Float64Array(n + 1);
  var pauses = parsed.pauses || [];
  for (var i = 0; i < pauses.length; i++) {
    var p = pauses[i];
    var m = p.move;
    if (!(m >= 0)) m = 0;
    if (m > n) m = n;
    var s = p.seconds || 0;
    if (s > 0) pb[m] += s;
  }
  return pb;
}

function startOfMove(parsed, idx) {
  var o = idx * 6;
  var m = parsed.moves;
  return {
    move: idx,
    frac: 0,
    x: m[o],
    y: m[o + 1],
    z: m[o + 2],
    kind: parsed.kind[idx],
    tool: parsed.tool[idx],
    line: parsed.line[idx]
  };
}

function parse(text) {
  var TOP_Z = 30;
  text = text || '';
  if (text.charCodeAt(0) === 0xFEFF) text = text.substring(1);
  var lines = text.split('\n');

  var cap = 1024;
  var moves = new Float32Array(cap * 6);
  var kinds = new Uint8Array(cap);
  var toolIdx = new Uint16Array(cap);
  var lineIdx = new Uint32Array(cap);
  var feeds = new Float32Array(cap);
  var count = 0;

  var pauses = [];
  var tools = [];

  var curX = 0;
  var curY = 0;
  var curZ = TOP_Z;
  var modalRapid = true;
  var curFeed = 0;
  var pendingTool = null;
  var currentTool = -1;
  var started = false;
  var changed = false;

  var re = /([A-Z])\s*(-?\d*\.?\d+)/g;

  for (var ln = 0; ln < lines.length; ln++) {
    var line = lines[ln];
    var ll = line.length;
    if (ll && line.charCodeAt(ll - 1) === 13) line = line.substring(0, ll - 1);

    var open = line.indexOf('(');
    var code = line;
    var comment = null;
    if (open >= 0) {
      code = line.substring(0, open);
      comment = line.substring(open + 1);
    }

    // Header comments: single tool or tool map
    if (comment !== null) {
      var blank = true;
      for (var bi = 0; bi < code.length; bi++) {
        var bc = code.charCodeAt(bi);
        if (bc !== 32 && bc !== 9) {
          blank = false;
          break;
        }
      }
      if (blank) {
        var ce = comment.length;
        while (ce > 0 && comment.charCodeAt(ce - 1) <= 32) ce--;
        if (ce > 0 && comment.charCodeAt(ce - 1) === 41) {
          ce--;
          while (ce > 0 && comment.charCodeAt(ce - 1) <= 32) ce--;
        }
        var cs = 0;
        while (cs < ce && comment.charCodeAt(cs) <= 32) cs++;
        var ct = comment.substring(cs, ce);
        if (ct.length) {
          var hm = /^TOOL\s*:\s*(.*)$/i.exec(ct);
          if (hm) {
            var hname = hm[1];
            if (tools.length === 0) {
              tools.push({ num: null, name: hname });
            } else if (tools[0].num === null) {
              tools[0].name = hname;
            } else {
              tools.unshift({ num: null, name: hname });
            }
          } else {
            var tm = /^T(\d+)(?:\s+(.*))?$/i.exec(ct);
            if (tm) {
              var tnum = parseInt(tm[1], 10);
              var tname = tm[2] ? tm[2] : '';
              var ti = -1;
              for (var tk = 0; tk < tools.length; tk++) {
                if (tools[tk].num === tnum) {
                  ti = tk;
                  break;
                }
              }
              if (ti >= 0) tools[ti].name = tname;
              else tools.push({ num: tnum, name: tname });
            }
          }
        }
      }
    }

    if (code.length === 0) continue;

    var hasX = false;
    var hasY = false;
    var hasZ = false;
    var nx = curX;
    var ny = curY;
    var nz = curZ;
    var hasG4 = false;
    var pVal = 0;
    var g53 = false;
    var hasM0 = false;
    var hasM6 = false;
    var hasM30 = false;

    re.lastIndex = 0;
    var m;
    while ((m = re.exec(code)) !== null) {
      var letter = m[1];
      var val = parseFloat(m[2]);
      if (letter === 'G') {
        var gn = Math.round(val);
        if (gn === 0) modalRapid = true;
        else if (gn === 1) modalRapid = false;
        else if (gn === 4) hasG4 = true;
        else if (gn === 53) g53 = true;
      } else if (letter === 'M') {
        var mn = Math.round(val);
        if (mn === 0) hasM0 = true;
        else if (mn === 3) started = true;
        else if (mn === 6) hasM6 = changed = true;
        else if (mn === 30) hasM30 = true;
      } else if (letter === 'X') {
        nx = val;
        hasX = true;
      } else if (letter === 'Y') {
        ny = val;
        hasY = true;
      } else if (letter === 'Z') {
        nz = val;
        hasZ = true;
      } else if (letter === 'F') {
        curFeed = val;
      } else if (letter === 'T') {
        pendingTool = Math.round(val);
      } else if (letter === 'P') {
        pVal = val;
      }
    }

    if (hasG4) {
      var secs = pVal > 0 ? pVal : 0;
      pauses.push({ move: count, seconds: secs, stop: false, line: ln });
    }
    // the check before the first start of the spindle is for the machine: there is nothing to look at yet
    if (hasM0 && (started || changed)) {
      pauses.push({ move: count, seconds: 0, stop: true, line: ln });
    }

    if (hasM6 && pendingTool !== null) {
      var found = -1;
      for (var tj = 0; tj < tools.length; tj++) {
        if (tools[tj].num === pendingTool) {
          found = tj;
          break;
        }
      }
      if (found < 0) {
        tools.push({ num: pendingTool, name: '' });
        found = tools.length - 1;
      }
      currentTool = found;
      pendingTool = null;
    }

    var forceRapid = false;
    if (g53 && hasZ) {
      nz = TOP_Z;
      forceRapid = true;
    }

    if ((hasX || hasY || hasZ) && (nx !== curX || ny !== curY || nz !== curZ)) {
      if (currentTool < 0) {
        if (tools.length === 0) tools.push({ num: null, name: '' });
        currentTool = 0;
      }
      if (count === cap) {
        cap = cap * 2;
        var nm = new Float32Array(cap * 6);
        nm.set(moves);
        moves = nm;
        var nk = new Uint8Array(cap);
        nk.set(kinds);
        kinds = nk;
        var nt = new Uint16Array(cap);
        nt.set(toolIdx);
        toolIdx = nt;
        var nl = new Uint32Array(cap);
        nl.set(lineIdx);
        lineIdx = nl;
        var nf = new Float32Array(cap);
        nf.set(feeds);
        feeds = nf;
      }
      var o = count * 6;
      moves[o] = curX;
      moves[o + 1] = curY;
      moves[o + 2] = curZ;
      moves[o + 3] = nx;
      moves[o + 4] = ny;
      moves[o + 5] = nz;

      var rapid = forceRapid || modalRapid;
      kinds[count] = rapid ? 0 : 1;
      toolIdx[count] = currentTool;
      lineIdx[count] = ln;
      feeds[count] = rapid ? 0 : curFeed;
      count++;

      curX = nx;
      curY = ny;
      curZ = nz;
    }

    if (hasM30) break;
  }

  return {
    moves: moves.subarray(0, count * 6),
    kind: kinds.subarray(0, count),
    tool: toolIdx.subarray(0, count),
    line: lineIdx.subarray(0, count),
    feed: feeds.subarray(0, count),
    pauses: pauses,
    tools: tools
  };
}

function timeline(parsed, motion) {
  motion = motion || {};
  var rapidXY = motion.rapidXY != null ? motion.rapidXY : 10000;
  var rapidZ = motion.rapidZ != null ? motion.rapidZ : 3000;

  var n = parsed.kind.length;
  var t = new Float64Array(n + 1);
  var pauses = parsed.pauses || [];
  var stops = 0;
  for (var pi = 0; pi < pauses.length; pi++) {
    if (pauses[pi].stop) stops++;
  }

  var pb = makePauseBefore(parsed, n);
  var moves = parsed.moves;
  var kind = parsed.kind;
  var feed = parsed.feed;
  var secs = parsed.seconds;
  var useSecs = secs && secs.length >= n;

  var cur = 0;
  var cut = 0;

  for (var i = 0; i < n; i++) {
    cur += pb[i];
    t[i] = cur;

    var dur;
    if (useSecs) {
      dur = secs[i];
      if (!(dur >= 0)) dur = 0;
    } else {
      var o = i * 6;
      var dx = moves[o + 3] - moves[o];
      var dy = moves[o + 4] - moves[o + 1];
      var dz = moves[o + 5] - moves[o + 2];
      var len = Math.sqrt(dx * dx + dy * dy + dz * dz);
      var speed;
      if (kind[i] === 1) {
        var f = feed[i];
        speed = f > 0 ? f / 60 : 0;
      } else {
        var rate = (dx === 0 && dy === 0) ? rapidZ : rapidXY;
        speed = rate > 0 ? rate / 60 : 0;
      }
      dur = speed > 0 ? len / speed : 0;
    }

    if (kind[i] === 1) cut += dur;
    cur += dur;
  }

  cur += pb[n];
  t[n] = cur;

  var tl = { t: t, total: cur, cut: cut, stops: stops };
  try {
    Object.defineProperty(tl, '_pauseBefore', {
      value: pb,
      enumerable: false,
      configurable: true,
      writable: true
    });
  } catch (e) {
    tl._pauseBefore = pb;
  }
  return tl;
}

function at(parsed, tl, time) {
  var n = parsed.kind.length;
  if (n === 0) return null;

  var total = tl.total;
  if (!(time >= 0)) time = 0;
  if (time > total) time = total;

  var t = tl.t;
  var pb = tl._pauseBefore;
  if (!pb || pb.length < n + 1) pb = makePauseBefore(parsed, n);

  var lo = 0;
  var hi = n - 1;
  var idx = -1;
  while (lo <= hi) {
    var mid = (lo + hi) >> 1;
    if (t[mid] <= time) {
      idx = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }

  if (idx < 0) return startOfMove(parsed, 0);

  var dur = t[idx + 1] - t[idx] - pb[idx + 1];
  if (!(dur >= 0)) dur = 0;

  // During a pause before the next move, show its start
  if (idx + 1 < n && time >= t[idx] + dur && time < t[idx + 1]) {
    return startOfMove(parsed, idx + 1);
  }

  var frac = dur > 0 ? (time - t[idx]) / dur : 0;
  if (frac < 0) frac = 0;
  else if (frac > 1) frac = 1;

  var moves = parsed.moves;
  var o = idx * 6;
  var x0 = moves[o];
  var y0 = moves[o + 1];
  var z0 = moves[o + 2];
  var x1 = moves[o + 3];
  var y1 = moves[o + 4];
  var z1 = moves[o + 5];

  return {
    move: idx,
    frac: frac,
    x: x0 + (x1 - x0) * frac,
    y: y0 + (y1 - y0) * frac,
    z: z0 + (z1 - z0) * frac,
    kind: parsed.kind[idx],
    tool: parsed.tool[idx],
    line: parsed.line[idx]
  };
}

function layers(parsed, colors) {
  var n = parsed.kind.length;
  var cols = new Float32Array(n * 6);
  var rapid = (colors && colors.rapid) || [1, 1, 1];
  var toolCols = (colors && colors.tools) || [];
  var nt = toolCols.length;
  var kind = parsed.kind;
  var tool = parsed.tool;

  for (var i = 0; i < n; i++) {
    var c;
    if (kind[i] === 0) {
      c = rapid;
    } else {
      if (nt > 0) c = toolCols[tool[i] % nt];
      else c = rapid;
    }
    var o = i * 6;
    cols[o] = c[0];
    cols[o + 1] = c[1];
    cols[o + 2] = c[2];
    cols[o + 3] = c[0];
    cols[o + 4] = c[1];
    cols[o + 5] = c[2];
  }

  return { positions: parsed.moves, colors: cols };
}

var api = {
  parse: parse,
  timeline: timeline,
  at: at,
  layers: layers
};

if (typeof window !== 'undefined') window.BoardcamPlayback = api;
if (typeof module !== 'undefined') module.exports = api;
