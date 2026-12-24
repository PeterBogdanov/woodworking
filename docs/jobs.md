# Jobs and options (jobs)

A job lives in `jobs/<name>.json`. Edit it in the "Jobs" tab of the UI or by hand.
The name may have letters of any language, digits, `_`, `.` and `-`, up to 64 characters; the page turns spaces into `_`.
Shapes keep Latin names.
After editing: **Plan** (check) -> **Generate** (G-code + report).

## Shape from a drawing (SVG, DXF)

"New shape" in the job list accepts a photo, an SVG or a DXF. A drawing is taken exactly as drawn, colours do not matter:

- the largest closed contour is the edge of the part, contours inside it are pockets, contours inside pockets are islands;
- lines are joined at their ends; open lines, text and images are skipped and reported, a white page background is ignored;
- two separate outer contours, crossing contours or a contour that crosses itself are refused;
- an empty size keeps the size of the drawing, otherwise the longer side is scaled to it; an empty pocket depth means 40 % of the thickness.

The result is `shapes/<name>.scad` with the parameters `size_x`, `size_y` (stretch the drawing), `thick`, `pocket_depth`,
`floor_r` (0 = flat floor, 6.35 = bowl bit) and the blank.

## Machine coordinates

- **X0 Y0 = front-left corner of the blank**, **Z0 = top**.
- **X** — along the length (left-to-right), **Y** — along the width (away from the operator), **Z** — down into the material (negative).
- The part is centered: center = `(blank_x/2, blank_y/2)`.
- In the UI dimensions are labeled `X × Y × Z`; in the shape parameters form — "along X / along Y / along Z".
- In `.nc` files coordinates are machine coordinates (from the blank corner).

## Job file

```json
{
  "schema": 1,
  "name": "spiral-3-maple",
  "shape": "pinwheel",
  "preset": "spiral-3",
  "overrides": { "blank_x": 290, "blank_y": 310, "board_dia": 260 },
  "material": "maple",
  "tools": { "rough": "jenny_spiral_14", "finish": "whiteside_1372",
             "profile": "jenny_spiral_14", "roundover": "roundover_18" },
  "options": { "flatten": "off", "profile_mode": "full", "count": 1,
               "roundover": "all", "keepouts": [] },
  "notes": ""
}
```

## Options (`options`)

| option | values | what it does |
|---|---|---|
| `flatten` | `auto` / `on` / `off` | top surfacing if the blank is thicker than the part |
| `profile_mode` | `auto` / `full` / `flip` | profile in one setup / with a flip |
| `count` | 1…99 | number of copies on the blank |
| `roundover` | `off` / `outer` / `pockets` / `holes` / `all` | top edge rounding |
| `inlay` | `glue`, `saw`, `thick` in mm (see below) | sizes for the plug of a V-carve inlay |
| `rest` | `off` / `on` | a small bit cuts the corners after a large one (see below) |
| `programs` | `separate` / `single` | a file per operation / one file with tool changes (see below) |
| `engrave` | list of texts and drawings (see below) | V-carved text, SVG and DXF drawings |
| `keepouts` | list of zones (see below) | excluded zones — clamps |

## Pocket roughing (`roughing`)

- `raster` (default): rows or arcs with the tool's `stepover`; the first pass and the wall pass cut at full width.
- `adaptive`: helical entry, then passes that move the front by a quarter of the tool diameter; the wall goes last.
  The usual width of cut is about 1.6 mm for a 1/4" bit; it grows for a moment where the front fans out of a narrow place.
  A pocket barely wider than the bit is still cut at full width by the wall pass.
- Feed and depth per level come from the tool library and are the same for both, so `adaptive` takes about twice as long.
  It pays off in hard wood, or after a cutting test with a larger `doc`.

## V-carve inlay (`inlay`)

An engraving with `"inlay": true` becomes a pocket for a plug of another wood, and the run gets extra programs for the plug.

```json
"engrave": [{"text": "K", "size": 60, "depth": 4, "inlay": true}],
"inlay": {"glue": 0.5, "saw": 2.0, "thick": 10}
```

- `depth` is required: the depth of the pocket. The plug sits `depth - glue` deep, `glue` is left for glue at the bottom.
- `saw` is the gap between the two boards after gluing, where the plug is sawn off. The V-bit has to cut `depth - glue + saw` deep.
- `thick` is the thickness of the plug stock, at least 3 mm more than that cut.
- The plug is cut mirrored from its own stock, `10_plug_clear_<tool>.nc` then `11_plug_vcarve_<tool>.nc` (the second plug `20_`, `21_`).
  The size of the stock is in the report and in the job sheet; zero is set as for the part. The stock is cleared to its edges, so hold it
  with double-sided tape, not with clamps.
- Speeds are those of the material of the job. If the plug is of a harder wood, choose the harder one as the material.
- With several copies on the blank, run the plug programs once per copy.
- An inlay must lie on the top of the part, not on a pocket floor.

The report compares the moves of both programs at four depths: overlap of plug and pocket (limit 0.05 mm), gap along the edge
(limit 0.15 mm) and wood left around the plug. Then: glue the plug in face down, press, let it dry, saw it off, plane flush.
Try it on scrap first: a bit angle that differs from the 60° in the library changes the fit.

## Corners after a large bit (`rest`)

`options.rest: "on"` adds the operation `02r_rest_<tool>.nc` after the finishing pass: a small end mill with the role `rest`
visits only the places the finishing bit could not enter, corner by corner, down to the floor.

- What is left is computed from the real moves of the finishing pass, not from the ideal shape.
- In flat pockets the finishing pass may then go to the large roughing bit, and the small one only cuts the corners: a 90 × 50 mm
  pocket takes about 3 minutes instead of 5.
- At a rounded floor (`floor_fillet_r`) the flat bit follows the radius in steps of 0.45 mm along the arc; sand them off.
- The largest `rest` bit that leaves about as little as the smallest one is picked; override with `tools.rest`.
- The report compares the uncut area before and after and checks that the bit stayed inside the wall (limit 0.05 mm).

## Stop before the start and loading the file

Every program stops at `M0` before the first `M3`. Check that the laser is unplugged and the spindle type in the HMI is not PWM
([laser.md](laser.md)), compare the bit and the dial, then press Start.

A file gets to the controller from a USB stick (Files → IMPORT) or over the network: press WEB on the HMI and open `http://<address>:8000`
on the computer ([Remote Access](https://docs.realtimecnc.com/software_remote/)). That page has no password, so only on the home network.
The documentation describes no remote start: press Start at the machine. Not tried on the RTS-2 yet, the pages describe RTS-X.

## One file with tool changes (`programs`)

- `separate` (default): a file per operation, no tool change commands. Change the bit by hand and probe Z before each file.
- `single`: all operations of the top side go into `01_all_tools.nc`; the controller asks for each bit and measures it.
  Surfacing (Z is zeroed again after it) and the side cut after a flip stay in their own files.
- Needs a tool setter and, on the RTS-2, Tool Change Mode = Manual. If the mode is Disabled, the controller skips `M6` silently;
  the `M0` pause after every change shows the expected bit, so compare it before pressing Start.
- Before the relay is connected set the spindle to Manual: the controller asks to switch the router on and off.
  With the relay set it to On/Off. The program is the same.
- Order: Home All → tool number on the screen matches the bit → measure the bit → probe X Y Z → start.
- Every bit needs its own number (`num`, T) in the library: a repeated number would skip the change, so such a job is refused.
- Not checked on the machine yet: run the first program in the air.

## Text with a V-bit (`engrave`)

```json
"engrave": [{ "text": "Kitchen", "size": 20, "x": 0, "y": -30, "angle": 0, "font": "Liberation Serif:style=Bold" }]
```

- `size` is the letter height in mm (from 3), `x` / `y` the position of the text centre counted from the centre of the part,
  `angle` in degrees, `font` an OpenSCAD font name (default `Liberation Sans:style=Bold`). `\n` in the text starts a new line.
- A font that is not installed is replaced by OpenSCAD; the plan names the one actually used.
- The bit follows the centre line of every stroke, the depth comes from the stroke width: a 60° bit goes 0.87 mm deep per 1 mm of width.
  Strokes that need more than the bit or the part allow (7.6 mm for `groovee_v60`, about 8.8 mm of width) are refused unless `depth` is set.
- `depth` (0.5-20 mm) limits the depth and gives wide letters and solid areas a flat bottom. An end mill with the role `clear` takes the
  middle first (`02u_clear_*.nc`), then the V-bit cuts the slopes and the corners of the floor, where it leaves ridges up to about 0.2 mm.
  The largest `clear` bit that reaches at least 90 % of what the smallest one reaches is picked; override with `tools.clear`.
- The text must lie whole on the top or whole on one pocket floor, at least 5.8 mm (bit radius + 1) from the pocket wall,
  and away from edges, holes, grooves, clamps and other texts.
- The operation runs after the pockets and before the profile; the bit is `tools.engrave` (a `vee` tool with the role `engrave`).
- The report checks the finished moves: outside the letters no more than 0.05 mm, not cut no more than 1 % of the area.
- The width of the letters depends on Z: an error of 0.1 mm in the zero or in the flatness makes a stroke 0.12 mm wider or narrower.

### Drawings (SVG, DXF)

```json
"engrave": [{ "file": "logo.svg", "size": 40, "x": 0, "y": 0, "angle": 0 }]
```

- "Add drawing" in the job editor uploads the file to `artwork` next to the user jobs folder (`~/boardcam-data/artwork`).
  A new file with a taken name gets a number (`logo-2.svg`), so older jobs keep their drawing. A job copied to another computer needs the file too.
- `size` is the height of the whole drawing in mm; the width follows. The editor starts with the size stored in the file (kept within 3-500 mm).
- SVG: filled shapes and strokes are cut in any colour except near-white, which is treated as background and erases what lies under it.
  A drawing that is white only is cut whole. Text and embedded images are skipped, masks and clipping are ignored: the plan warns about each.
  Convert text to curves in the editor first.
- DXF (ASCII): closed contours are filled by the even-odd rule, so a contour inside another one is a hole. LINE, ARC, CIRCLE, ELLIPSE,
  LWPOLYLINE, POLYLINE, SPLINE and blocks are read, pieces are joined by their ends. Open lines and other objects are skipped with a warning.
- Placement and depth rules are the same as for text: solid areas wider than the bit can cut need `depth`.

## Top edge rounding (`roundover`)

- Bit — `tools.roundover`: `roundover_18` (R1/8″, 3.175 mm) or `roundover_14` (R1/4″, 6.35 mm).
  If not set — the roundover bit with the smallest radius is picked (noted in the report).
- Pointed-tip bit (IDC RO-SET-48): the axis runs **right along the edge**, no XY offset needed;
  the tip is at depth `doc`: 0.12″ = 3.048 mm (1/8″), 0.245″ = 6.223 mm (1/4″).
- `roundover`:
  - `off` — disabled;
  - `outer` — outer contour only;
  - `pockets` — pocket rims (and islands inside them);
  - `holes` — separate holes;
  - `all` — everything together.
- File `04_roundover_<id>.nc`, runs last (after the profile). Not included in the heightmap check —
  it is a decorative edge, not part geometry.

## Keep-out zones (`keepouts`) — clamps

Set **in machine coordinates** (from the blank corner):

```json
"keepouts": [
  {"id": "clamp-fl", "kind": "rect",    "x0": 0,  "y0": 0,  "x1": 35, "y1": 30, "z": 10},
  {"id": "clamp-c",  "kind": "circle",  "cx": 145, "cy": 8, "r": 12, "z": 8},
  {"id": "clamp-p",  "kind": "polygon", "points": [[250,280],[290,280],[290,310],[250,310]], "z": 10}
]
```

- `kind`: `rect` (`x0,y0,x1,y1`) / `circle` (`cx,cy,r`) / `polygon` (`points`).
- `z` — clamp height from the top of the blank.
- What the plan does:
  - a zone overlaps the part -> refusal `KEEPOUT_OVER_PART`;
  - a zone on the profile line (within `profile radius + 1 mm`) -> refusal `KEEPOUT_OVER_PROFILE`;
  - `z_safe` is raised to `max(z) + 2 mm` — rapids go above the clamps;
  - the linter checks every `.nc` move against the zones (taking the bit radius into account) -> `report.txt`.
- `options.keepout_profile`: `stop` (default) refuses a clamp on the profile line; `bridge` lifts the bit over it and
  leaves the material under the clamp uncut at full thickness, to be finished by hand.
  Bridges need a full-depth profile (no flip), no outer roundover, and a clamp clear of pockets, holes and grooves.
  The bit must stick out of the collet by more than the clamp height plus the cut depth: the plan prints the number.
- The Blank step of the page lists the clamps with the result of this check: free, bridge, on the part, too close, at the engraving.
  After any edit the state is "not checked" until the server has answered for the new parameters.

## Different parts on one blank (Sheet tab)

Pick saved jobs and the number of pieces, give the blank and press **Lay out**; **Generate G-code** makes one set of programs for all parts.

- Every part keeps the bits, engravings, corner cleanup, roughing and rounding of its job. The job's own `count`, `gap`, `keepouts`,
  `keepout_profile`, `programs` and blank are not used: the sheet has its own clamps and its own choice of separate files or one file with tool changes.
- All parts must have the same thickness and material, and the blank must be as thick as the parts. Jobs that need a flip and
  jobs with an inlay are refused: cut them on their own.
- The gap is at least the diameter of the largest profile bit plus 1 mm, 7.35 mm for the 6.35 mm bit; a smaller number is raised to it.
  Parts stay one bit diameter away from the edge of the blank. A bit that reaches further over the edge, such as a large roundover bit, widens both.
- Parts are placed as given or turned by 90°. With one species of wood remember the grain: switch turning off if it matters.
  The layout is quick, not optimal. If a part does not fit, try a different blank or fewer pieces.
- Clamps are drawn on the picture or typed in. Parts are placed beside them, a bridge under a clamp is not available on a sheet.

Files are numbered in the order of work: `01_rough_`, `02_finish_`, `03_rest_`, `04_clear_`, `05_engrave_`, `06_groove_`, `07_roundover_`,
`08_profile_<tool>.nc`. Each holds all parts that need this operation with this bit, and all outlines are cut last. Inside a file the
bit rises to the safe height between parts, and `( #3 tray, turned 90 deg)` marks where a part begins.

The report lists the place of every part. Each part passes the checks of a normal job in its turned position. Then the finished `.nc` files
are read back and every cut is measured against the other parts: less than 0.9 mm of wood in between, or an outline that is not
around its own part, makes the run not OK. The run is in the Runs tab with the 3D view and playback, under the name of the sheet.
Not checked on the machine yet.

## Relief and surfacing runs

The Photo to Relief and Surfacing tabs save every result as a run, `out/relief/<stamp>/` and `out/surface/<stamp>/`, listed in the Runs tab next to the jobs:
numbered programs in `nc/` (`01_rough_<bit>.nc`, `02_finish_<bit>.nc`; `01_surface_<bit>.nc`), `report.txt` with the errors and warnings, a picture,
`design.json`, `run.zip`, for a relief also `model.stl`. There is no job sheet. When there are errors, the programs cannot be downloaded.

- The model lies where the relief is cut: X0 Y0 is the centre of the blank, Z0 its top, as in the runs of jobs.
- A job may be called `relief` or `surface` too. Its runs lie in the same folder, each in a directory of its own.
- Files made by older versions directly in `out/` (`relief.*`, `surface.*`) stay where they are and are not listed.

## Time estimate

The time of every program is computed move by move: acceleration, slowing down at corners, rapids, spindle spin-up. The numbers of
the machine are in the `motion` block of `data/machine.json`: `accel_xy`, `accel_z` in mm/s², `rapid_xy`, `rapid_z` in mm/min,
`corner` in mm (how far the controller may round a corner). They only affect the estimate, never the program. The defaults are typical
for the Elite series and have not been compared with the machine: time a program once and correct `accel_xy` if the estimate is off.

When roughing comes back into a pocket, it goes down through the levels that are already cut as a rapid, stops 1 mm above the last
floor and continues at the plunge feed. The height map check reports every rapid that would enter wood.

## Small pictures

The lists show what they are about: jobs, shapes, engraving drawings and runs - the part from above, bits - their profile, clamps - their
outline. All bits have one scale; a bit larger than the box is cut off and says so in its tooltip. A warning sign instead of the
picture means the job does not build, the reason is in the tooltip. The picture of a job follows its file and the shape file; edits
that are not saved are only in the large top view.

## Playback

An open run in the Runs tab plays its programs in the 3D view: choose the program, press play or drag the slider, pick a speed of 1x to 200x.
The tool, its position, the time and the line of the `.nc` file are shown; playback halts at every `M0` after the first start of the spindle, as the machine does.
The program text itself is parsed, so the view shows what the controller will get. The total equals the time estimate of the run.

## Example

`jobs/spiral-3-maple.json` — `roundover: "all"`, `tools.roundover: "roundover_18"`.
