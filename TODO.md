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
- [x] Sketch tab on the tracer: it takes the outline from the photo, DeepSeek reads only the sizes. Before the shape is made, show the outline over the photo and let the sizes be corrected. Drawing by the model stays as a fallback

## Release
- [x] Release pipeline on GitHub: a version tag builds the application packages and publishes them as a release. First release: v4.6.0 (docs/release.md)
- [x] Linux package: download and install everything with one URL, all dependencies included (Python and its libraries, OpenSCAD). Published with v4.6.0, tested in a clean Ubuntu 22.04 on GitHub
- [x] The same package for Windows, all dependencies included. Published with v4.6.0, tested on GitHub
- [ ] Install a package on a real computer, Linux and Windows, and make a job there

## New interface
- [x] Design a new look for the UI: beautiful and clear without a manual. Chosen on 2026-12-22: "Stanina" (tried after "Sinka", see 1e0a79e), dark by default, light on a button
- [x] New look, second part: dimension lines and a movable section on the drawing, a list of clamps where the check of the plan says which of them are free and which are in the way
- [x] Thumbnails, step 1: a small top view in every row of the Runs tab, from the picture the run keeps
- [x] Thumbnails, step 2: the same in the list of jobs, in the choice of a shape and of a job for the sheet. Drawn by the server, kept in a cache, asked for only when visible. A job that does not build shows an icon with the reason
- [x] Thumbnails, step 3: a profile of the bit and an outline of the clamp in the Library, the picture itself next to an uploaded SVG / DXF
- [x] Relief and surfacing are saved as runs with a picture, a report and a 3D view, and are listed in Runs
- [x] Walk through the new look as a user, 2026-12-22: silent failures, results out of sight, names, outdated results
- [x] Usability, larger changes: the sketch became a way to begin a job, one settings menu, surfacing and relief laid out like a job
- [x] Usability, the rest: fold the coordinates of clamps, allow job names in Russian, ask for the material before the check
- [x] Two modes with a switch, the current interface and the new one; the current one stays until the new one replaces it fully
- [x] Own icon set drawn for this project, nothing taken from the internet
- [x] Color scheme: choose the base color and its half-tones after a look at research on color perception and psychology (legibility, fatigue, warning colors, color blindness), with sources

## Bugs
- [ ] Go through the program with Pyotr after v4.6.0: some places are still rough and do not always work. Write each one down here
- [x] The profile left a wedge at its start: the ramp section of the last level was never cut to depth (about 5 % of the outline)
- [x] Tabs on straight edges were cut thin or through, because the depth was set only at the corners of the outline
- [x] On outlines shorter than about 250 mm the slopes of neighbouring tabs overlapped and a skin stayed all the way round: such parts now get fewer tabs
- [x] Local models are not good enough. Of the sketches made on 2026-12-22 one came out as rotated squares calling an undefined module, another as a self-crossing polygon instead of a star; about half of 75 locale strings translated by `qwen3-coder:30b` had to be rewritten. Taken out of the sketch tab, the dispatcher and the routing table; sketches are read by DeepSeek Flash
- [x] A shape made from a sketch shows no parameters in the job editor: it needs the part size and the blank size X × Y × Z by default
- [x] After an edit of the job, the library or the shape file the page kept showing the old plan and the old OK verdict
- [x] Saving the roundover bit in the Library tab erased its role, because the form did not know it
- [x] The message about a successful import is shown in the error style
- [x] The example job `clamp-test` (shape `board_v3`) does not build: pocket 1 has no area left after filleting
- [x] Tracing of hand-drawn sketches: the dark table was taken for the board, a thick line for a pocket, ruled paper broke the outline, a narrow pocket vanished without a word, a long board did not fit its own blank, inches were converted twice
- [x] Tracing did not take a rectangular board at all: every rectangle was a frame of the blank

## Backlog
- [x] Adaptive (trochoidal) roughing in `boardcam/cam/pocket.py` for constant tool engagement
- [x] Laser support: cut, lines, fill and a test grid, a tab, a linter (docs/laser.md). Written from documents, no hardware yet
- [ ] Before the laser is bought: ask Onefinity or J Tech whether the 34W kit works with the RTS-2 and the Elite 2, which cable it needs and which PWM frequency to set
- [ ] After it is bought: measure the head (`head_clearance`) and the width of the cut (`kerf`), burn the test grid, add tried settings to data/laser.json
