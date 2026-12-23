# TODO

## Job storage
- [x] Split jobs into examples in `jobs/` (kept in git) and user jobs in `out/jobs/` or a directory outside the repo set in config (e.g. `~/boardcam-data`)
- [x] Server reads from both example and user job directories
- [x] Server writes only to user job directory
- [x] Add user job directory to `.gitignore` — not needed: user dir defaults to ~/boardcam-data/jobs outside the repo (override: BOARDCAM_JOBS_DIR)

## Photo To Relief
- [x] Render relief programs with the MASSO postprocessor (`post/masso.py`) instead of `post/grbl.py`: Makita dial message per program, `z_safe` lift, spin-up dwell
- [x] Pick default finishing cutter by shape: ball first, then smallest diameter (today the first `finish` tool wins: bowl D19.05)
- [x] Warn when finishing cutter is not a ball (flat leaves terraces, large cutters leave material in narrow detail)
- [x] Add UI input for clamp keep-out zones
- [x] Pass `keepouts` parameter to `POST /api/relief`
- [x] Raster skips zones with retract to safe Z
- [x] `relief/validate.py` reports moves inside keep-out zones
- [x] Raster angle option (0° / 90°) to finish along the wood grain and avoid tear-out

## Clamps
- [x] Clamp presets in `data/clamps.json`, shared by job keep-outs and relief keep-outs
- [x] Draw keep-out zones with the mouse in the job editor (today: form fields only)
- [x] Tab or detour where a keep-out crosses the profile line (today: refusal)

## Features
Popular CNC features, in the order of the 2026-12-22 review.
- [x] One program with tool changes (`T` + `M6`) for the RTS-2 with a tool setter
- [ ] Air cut of a program with tool changes on the machine
- [x] V-carve text on the top or on a pocket floor (V60 bit)
- [ ] Test cut of V-carve text on scrap
- [x] V-carve of logos from SVG / DXF
- [x] Flat bottom for wide letters and solid logo areas
- [x] Rest machining: a large bit clears the bulk, a small one cuts only the corners
- [x] V-carve inlay: pocket and plug with a glue gap
- [ ] Test inlay on scrap: fit and glue gap
- [x] SVG / DXF import for engraving
- [x] SVG / DXF contours as part outline and pockets
- [ ] Two-sided machining: pockets and handles on both sides, dowel registration
- [x] 3D toolpath playback before the run
- [x] Nesting of different parts on one blank
- [ ] Test cut of a sheet with different parts on scrap
- [x] Time estimate with machine acceleration, rapid descent through levels that are already cut

## Release
- [ ] Release pipeline on GitHub: a version tag builds the application packages and publishes them as a release. Written (docs/release.md), not run on GitHub yet
- [ ] Linux package: download and install everything with one URL, all dependencies included (Python and its libraries, OpenSCAD). Written, first build and installation pending
- [ ] The same package for Windows, all dependencies included. Written, first build and installation pending

## New interface
- [x] Design a new look for the UI: beautiful and clear without a manual. Chosen on 2026-12-22: "Stanina" (tried after "Sinka", see 1e0a79e), dark by default, light on a button
- [ ] New look, second part: dimension lines and a section on the drawing, a list of free and occupied places for clamps
- [ ] Thumbnails, step 1: a small top view in every row of the Runs tab. Every run already keeps its own `preview.svg` (18-150 KB), so only the page changes
- [ ] Thumbnails, step 2: the same in the list of jobs, in the choice of a shape and of a job for the sheet. The server draws the top view in about 0.35 s, so it needs a cache by job and shape file, and loading only for the visible rows. A job that does not build shows an icon instead
- [ ] Thumbnails, step 3: a profile of the bit and an outline of the clamp in the Library, drawn by the page from their sizes; the picture itself next to an uploaded SVG / DXF
- [ ] Relief and surfacing are not listed in Runs: their programs lie directly in `out/`, relief keeps no picture, surfacing overwrites one `surface.preview.svg`. Save them as runs with a picture of their own, then they get thumbnails too
- [x] Two modes with a switch, the current interface and the new one; the current one stays until the new one replaces it fully
- [x] Own icon set drawn for this project, nothing taken from the internet
- [x] Color scheme: choose the base color and its half-tones after a look at research on color perception and psychology (legibility, fatigue, warning colors, color blindness), with sources

## Bugs
- [x] The profile left a wedge at its start: the ramp section of the last level was never cut to depth (about 5 % of the outline)
- [x] Tabs on straight edges were cut thin or through, because the depth was set only at the corners of the outline
- [x] On outlines shorter than about 250 mm the slopes of neighbouring tabs overlapped and a skin stayed all the way round: such parts now get fewer tabs
- [x] Local models are not good enough. Of the sketches made on 2026-12-22 one came out as rotated squares calling an undefined module, another as a self-crossing polygon instead of a star; about half of 75 locale strings translated by `qwen3-coder:30b` had to be rewritten. Taken out of the sketch tab, the dispatcher and the routing table; sketches are read by DeepSeek Flash
- [x] A shape made from a sketch shows no parameters in the job editor: it needs the part size and the blank size X × Y × Z by default
- [x] After an edit of the job, the library or the shape file the page kept showing the old plan and the old OK verdict
- [x] Saving the roundover bit in the Library tab erased its role, because the form did not know it
- [x] The message about a successful import is shown in the error style
- [x] The example job `clamp-test` (shape `board_v3`) does not build: pocket 1 has no area left after filleting

## Backlog
- [x] Adaptive (trochoidal) roughing in `boardcam/cam/pocket.py` for constant tool engagement
- [ ] Laser support (engraving and cutting), after a laser module is bought: no hardware yet
