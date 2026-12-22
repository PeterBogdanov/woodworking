# boardcam development plan

## Done
- [x] **Library restored**: tools (`data/tools.json`), hardwood materials (`data/materials.json`), machine config Onefinity Elite 2 with MASSO G3 Touch (`data/machine.json`), OpenSCAD shapes and test jobs wired in.
- [x] **Surfacing module**: CLI utility `boardcam.surface` for flattening a rectangular blank in a snake pattern with depth passes and overlap.
- [x] **Safe MASSO G3 + Makita RT0701C postprocessor**:
  - Pre-raise to safe height `z_safe` (from `machine.json`, default 9 mm).
  - Operator warning `( MSG: CHECK SPINDLE: Makita RT0701C DIAL ~X, S... )`.
  - `G4 P5.0` delay (5 seconds) after `M3` to guarantee the manual router reaches speed before plunging.
  - Re-check of `z_safe` height.

---

### Top edge rounding (roundover)
- [x] Option `options.roundover` (`off` / `outer` / `pockets` / `holes` / `all`), bit `tools.roundover`, type/role `roundover`.
- [x] `op_roundover` (axis along the edge, pointed tip, depth `doc`), file `04_roundover_<id>.nc`; UI select.

### Clamp keep-out zones — core
- [x] `options.keepouts` (machine coords, rect/circle/polygon, z) -> refusals `KEEPOUT_OVER_PART` / `KEEPOUT_OVER_PROFILE`,
  `z_safe` raise, `lint` check; description — `docs/jobs.md`.
- [x] Zone editing in the job editor (form fields), zones in plan, run preview and top view.
- [x] Zone drawing with the mouse and clamp presets (`data/clamps.json`) — see `TODO.md`.
- [x] Tab/detour over a zone on the profile line (`options.keepout_profile: "bridge"`) — see `TODO.md`.

---

## In progress
Tracked in `TODO.md`.

### Done since
- [x] **Surface integration into the web UI**:
  - Endpoint `/api/surface` on the `boardcam/server.py` server.
  - Modal or tab "Blank flattening" in `ui/index.html` and `ui/app.js`: choose blank dimensions (width, length, removal depth, step) and a library bit, with the ability to download the finished G-code right from the browser.

---

## Backlog (later)
- [ ] **Grain direction**:
  - Choose the blank's grain orientation (0° / 90° or any angle) for the Whiteside 1372 Bowl & Tray finish pass in `boardcam/cam/ops.py`.
  - Passes along the grain to avoid tear-out on the ends of maple and walnut.
- [x] **Adaptive/trochoidal roughing (Adaptive Clearing)**:
  - Maintain a constant tool engagement angle in `boardcam/cam/pocket.py` to reduce the load on the 1/4" Molly Mill bit in deep slots.
- [x] **Clamp keep-out UI**: zone drawing and clamp presets — moved to `TODO.md`.
