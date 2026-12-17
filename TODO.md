# TODO

## Job storage
- [ ] Split jobs into examples in `jobs/` (kept in git) and user jobs in `out/jobs/` or a directory outside the repo set in config (e.g. `~/boardcam-data`)
- [ ] Server reads from both example and user job directories
- [ ] Server writes only to user job directory
- [ ] Add user job directory to `.gitignore`

## Photo To Relief
- [ ] Pick default finishing cutter by shape: ball first, then smallest diameter (today the first `finish` tool wins: bowl D19.05)
- [ ] Warn when finishing cutter is not a ball (flat leaves terraces, large cutters leave material in narrow detail)
- [ ] Add UI input for clamp keep-out zones
- [ ] Pass `keepouts` parameter to `POST /api/relief`
- [ ] Raster skips zones with retract to safe Z
- [ ] `relief/validate.py` reports moves inside keep-out zones
