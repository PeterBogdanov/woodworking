# boardcam

CAM for wood CNC. Machine: Onefinity Elite 2 Woodworker, controller Redline RTS-2 + HMI-600, router Bauer 23121E-B (Makita RT0701C is also in the list). Stack: Python 3 + vanilla JS, geometry via OpenSCAD.

## Installing a release

Everything is included: Python, its libraries and OpenSCAD. The packages are tested on GitHub, not on a real computer yet.

- Linux x86_64: `curl -fsSL https://github.com/PeterBogdanov/woodworking/releases/latest/download/install.sh | sh`
- Windows 10 / 11: [boardcam-windows-x86_64-setup.exe](https://github.com/PeterBogdanov/woodworking/releases/latest/download/boardcam-windows-x86_64-setup.exe)

Updating, uninstalling, where the data is and how a release is made: [docs/release.md](docs/release.md).

## Running from the source

```bash
python3 -m boardcam serve
```

Open in your browser: http://127.0.0.1:8000

Run tests:

```bash
python3 -m pytest tests/
```

## Photo to Relief

New feature: photo upload → 16-bit heightmap (luminance fallback, later Depth Anything on GPU) → relief in mm + STL → rough/finish toolpaths → G-code in GRBL dialect (configurable postprocessor). The tab is independent of the sketch→OpenSCAD pipeline.

## Jobs and options

- Machine coordinates: **X0 Y0 — front-left corner of the blank**, **Z0 — top**; X along length, Y along width.
- Top edge rounding: `options.roundover` (`off` / `outer` / `pockets` / `holes` / `all`), bit — `tools.roundover`.
- Clamp keep-out zones: `options.keepouts` (machine coordinates, `rect` / `circle` / `polygon`, `z` — height).
- Text and SVG / DXF drawings with a V-bit: `options.engrave`.
- One file with tool changes: `options.programs` = `single` (needs a tool setter).
- More: [docs/jobs.md](docs/jobs.md). Hardware on hand: [docs/workshop.md](docs/workshop.md).

## First test cut

Mandatory safety procedure:

1. **Air cut** — WITHOUT material. Check motion, X/Y/Z limits, safe height and spindle stop.
2. **Cheap plywood** — verify dimensions and depth.
3. **Target material** — only after steps 1 and 2 pass.

> ⚠️ Important: generated G-code is considered **NOT verified on the machine** until an air cut has been done.
