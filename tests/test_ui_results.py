# -*- coding: utf-8 -*-
"""The page must not show a plan or programs made for other parameters, and must know every kind of bit."""

import json
import os
import re
import shutil
import subprocess

import pytest

from boardcam.library import store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")

with open(os.path.join(ROOT, "ui", "app.js"), encoding="utf-8") as f:
    APP = f.read()


def _names(var):
    return re.findall(r"'(\w+)'", re.search(r"var %s = \[(.*?)\];" % var, APP).group(1))


def test_library_form_knows_every_type_and_role():
    """A role missing here has no check box, so saving the bit would erase it."""
    assert set(_names("TOOL_TYPES")) == set(store.TOOL_TYPES)
    assert set(_names("ROLES")) == set(store.ROLES)


HARNESS = r"""
const src = require('fs').readFileSync(process.argv[1] + '/ui/app.js', 'utf8');
const take = n => { const m = new RegExp('^function ' + n + '\\([^)]*\\) \\{[\\s\\S]*?^\\}', 'm').exec(src); if (!m) throw new Error(n); return m[0]; };
const nodes = {}, state = { job: null }, emit = () => {};
const $ = id => nodes[id] = nodes[id] || { hidden: true };
eval(['jobPayload', 'hideResults', 'resultsFor', 'startResults', 'checkResults', 'dropResults', 'dropSheet', 'libraryChanged'].map(take).join('\n'));
const job = () => ({ name: 'a', shape: 'tray', preset: '', material: 'maple', overrides: {}, tools: {}, notes: '', options: { count: 1 } });
const edits = {
  nothing: j => {}, name: j => { j.name = 'b'; }, notes: j => { j.notes = 'x'; },
  size: j => { j.overrides.size_x = 200; }, material: j => { j.material = 'walnut'; }, tool: j => { j.tools.rough = 't1'; },
  clamp: j => { j.options.keepouts = [{ id: 'c' }]; }, text: j => { j.options.engrave = [{ text: 'T' }]; }, shape: j => { j.shape = 'leaf'; }
};
const seen = () => ({ plan: !$('#plan-panel').hidden, programs: !$('#gen-panel').hidden, stale: !$('#job-stale').hidden });
const out = {};
for (const k of Object.keys(edits)) {
  state.job = job(); startResults(); $('#plan-panel').hidden = $('#gen-panel').hidden = false;
  edits[k](state.job); checkResults(); out[k] = seen();
}
startResults(); $('#gen-panel').hidden = false; $('#sheet-gen-panel').hidden = false; $('#sheet-stale').hidden = true;
libraryChanged();
out.library = Object.assign(seen(), { sheet: !$('#sheet-gen-panel').hidden, sheetStale: !$('#sheet-stale').hidden });
hideResults(); checkResults(); out.closed = seen();
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_edits_hide_the_old_result():
    p = subprocess.run([NODE, "-e", HARNESS, ROOT], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    for edit in ("nothing", "name", "notes"):
        assert out[edit] == {"plan": True, "programs": True, "stale": False}, edit
    for edit in ("size", "material", "tool", "clamp", "text", "shape"):
        assert out[edit] == {"plan": False, "programs": False, "stale": True}, edit
    assert out["library"] == {"plan": False, "programs": False, "stale": True, "sheet": False, "sheetStale": True}
    assert out["closed"] == {"plan": False, "programs": False, "stale": False}
