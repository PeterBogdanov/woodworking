# TODO

## Job storage
- [ ] Split jobs into examples in `jobs/` (kept in git) and user jobs in `out/jobs/` or a directory outside the repo set in config (e.g. `~/boardcam-data`)
- [ ] Server reads from both example and user job directories
- [ ] Server writes only to user job directory
- [ ] Add user job directory to `.gitignore`

## Photo To Relief
- [ ] Render relief programs with the MASSO postprocessor (`post/masso.py`) instead of `post/grbl.py`: Makita dial message per program, `z_safe` lift, spin-up dwell
- [ ] Pick default finishing cutter by shape: ball first, then smallest diameter (today the first `finish` tool wins: bowl D19.05)
- [ ] Warn when finishing cutter is not a ball (flat leaves terraces, large cutters leave material in narrow detail)
- [x] Add UI input for clamp keep-out zones
- [x] Pass `keepouts` parameter to `POST /api/relief`
- [x] Raster skips zones with retract to safe Z
- [x] `relief/validate.py` reports moves inside keep-out zones
- [ ] Raster angle option (0° / 90°) to finish along the wood grain and avoid tear-out

## Clamps
- [ ] Clamp presets in `data/clamps.json`, shared by job keep-outs and relief keep-outs
- [ ] Draw keep-out zones with the mouse in the job editor (today: form fields only)
- [ ] Tab or detour where a keep-out crosses the profile line (today: refusal)

## Backlog
- [ ] Adaptive (trochoidal) roughing in `boardcam/cam/pocket.py` for constant tool engagement
