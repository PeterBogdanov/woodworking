# Laser

boardcam writes separate programs for a diode laser on the CNC: cutting, lines, filling and a test grid.
A laser file never contains router operations.

**Nothing here has been tried on the machine yet.** The program follows the documents listed below; the first run is
a test of the documents too.

## Read this first

The controller has one spindle output setting for both tools, and the same `M3` means different things:

| HMI setting | file | what happens |
|---|---|---|
| PWM (Laser/Spindle) | router program, `S18000 M3` | **the laser fires at full power**: S above Max Value is full power |
| On/Off | laser program, `M3 S0` | **the router starts** |

So one of the two is always without power: unplug the laser when routing, unplug the router when using the laser.
boardcam cannot see the HMI setting, so every file, for the laser and for the router, stops at `M0` before the first `M3` for this check.
Router files made before 2026-12-24 have no such stop: generate them again.

Goggles for 445 nm, air assist, fume extraction and an extinguisher at hand. Do not leave a working laser unattended.

## Connecting

1. Mount the head, connect the laser cable to the laser / PWM port of the controller.
2. HMI: Configuration → Spindle Settings → spindle type **PWM (Laser/Spindle)** (Onefinity calls it "PWM Laser").
3. **Max Value = 1000**, the same as `s_max` in `data/laser.json`. With a smaller value in the HMI every power is higher than asked.
4. **Frequency**: the controller allows 1 Hz to 10 kHz, 1000 Hz by default. No text source names the value for this laser;
   it is in the Onefinity setup video. Take it from there or ask J Tech.
5. Put the switch on the head to the mode named in the file. The program cannot switch it.
6. Focus by hand with the 1/4 inch gauge. The file never moves Z.

## First light

1. Goggles on, scrap under the head, router unplugged.
2. MDI: `M3 S2`. Onefinity gives this command for a weak dot for positioning. `M5` switches it off.
   If there is no dot, raise S little by little: Onefinity writes that most lasers do not fire below about 10 % (`S100`).
3. Set X0 Y0 at the front-left corner of the blank **by the dot**: the beam is not where the bit is.
4. Run a small test grid.

## Test grid

Columns are power, rows are speed; the numbers are burnt beside them. The squares go from the weakest burn to the strongest,
so it can be stopped when the wood starts to flame. The labels take the middle power and speed of the grid if nothing else is set.

- `fill` squares show the tone of an engraving.
- `cut` squares have the nominal size with no compensation. A piece that falls out is smaller than nominal by the kerf:
  measure it, write `kerf` into the mode in `data/laser.json`.

Power and speed from the grid can be added to `presets` in `data/laser.json`. Every preset needs a `source`; set `verified` to
`true` only after a test on this machine.

## Operations

| operation | what it does |
|---|---|
| `cut` | closed contours, the line is moved to the waste side by half of the kerf; inner contours first; several passes; bridges |
| `line` | follows the contours as drawn |
| `fill` | rows at 0 or 90 degrees, there and back. The head reaches its speed outside the drawing with the beam off: v² / 2a, the acceleration is `motion.accel_xy` from `data/machine.json` |
| `grid` | the test grid |

Sources: text, SVG / DXF, outline of a shape. For `cut` and `line` colours of a drawing do not matter, for `fill` dark areas are filled.
A drawing without `size` keeps the size it was drawn with.

The power is constant: the controller does not lower it when the head slows down in corners, so corners burn darker.

## Holding the part

By double-sided tape, without clamps: the head hangs about 6 mm above the wood and does not lift. The program does not know about
clamps, so none may stand in the way of the head, including the way to the first point.

- A cut goes through into the tape and the table. Keep the tape away from the line of the cut, put a sheet to burn under it.
- Tape every piece that will come loose, or use bridges: a loose piece can tilt into the head.
- No PVC tape: it gives off chlorine compounds when it burns.

## Check before saving

Any of these blocks the file: rapid move with the beam on; beam on without a move; S above `s_max` or not a whole number; `M3` before the
`M0` stop; Z, T, M6 or any command that is not on the short list; no `S0`, `M5`, `M30` at the end; a move, run-up included, outside
the blank.

## API

`GET /api/laser`: the contents of `data/laser.json` and the limits of the fields.

`POST /api/laser`, lengths in mm, X0 Y0 is the front-left corner of the blank:

| field | |
|---|---|
| `op` | `cut`, `line`, `fill`, `grid` |
| `blank` | `[x, y, thickness]` |
| `source` | `{kind: "text", text, size, font}`, `{kind: "art", file, size}`, `{kind: "shape", shape, preset, params}`; for all of them `x`, `y` (centre, the middle of the blank by default) and `angle`. For `grid` only `x`, `y` |
| `preset` | id from `data/laser.json`; gives `mode`, `power`, `speed`, `passes`, each may be replaced |
| `mode`, `power`, `speed`, `passes` | mode of the head, %, mm/min, 1 by default |
| `kerf` | `cut`: mm; without it the measured one of the mode, else the mean of the spot |
| `bridges` | `cut`: `{count, length}` for every contour |
| `fill` | `{step, angle}`, angle 0 or 90 |
| `grid` | `{powers, speeds, cell, gap, squares: ["fill", "cut"], label}`; `label`: `{power, speed}` or `false` |
| `material` | text for the header |
| `preview` | `true`: only the picture and the checks, nothing is saved |

The run is saved to `out/laser/<stamp>/`. With errors `ok` is `false`, `errors` has the reasons and nothing is saved.

## Where the facts come from

Read on 2026-12-24.

- **Controller maker** ([laser](https://docs.realtimecnc.com/laser/), [G-code](https://docs.realtimecnc.com/gcodes/)):
  spindle type, frequency range, Max Value 1000 and full power above it, `M3` = `M4`, S on a move line works from the start of that move,
  motion does not wait for the laser, power does not follow speed, pause and stop switch the output off.
  The pages describe "RTS-X controllers"; the RTS-2 is not named.
- **Onefinity** ([setup](https://forum.onefinitycnc.com/t/onefinity-cnc-with-redline-cnc-control-system-j-tech-laser-setup-and-configuration/38634),
  [answer about power](https://forum.onefinitycnc.com/t/has-anyone-gotten-a-jtech-laser-to-work-with-the-redline-controller/37897)): menu path,
  `M3 S2`, S1000 = 100 %, about 10 % to fire, the 1/4 inch gauge.
- **J Tech** ([head](https://jtechphotonics.com/?product=34w-pro-2-in-1-laser-head)): 34 W / 17 W, 445 nm, spot sizes, size of the head,
  1/4 inch plywood in one pass at 20 inches per minute.
- **Contradiction**: in a J Tech e-mail quoted by a [forum user](https://forum.onefinitycnc.com/t/redline-j-tech-laser-issue-solved-post-processor-issue/39509)
  `M5` stops the motion and `S0` does not; the controller maker says that neither does. The programs use `S0` inside and `M5` only at the end, which fits both.
- **Not found anywhere**: the frequency for this laser, the kerf, power and speed for other materials, what the RTS-2 does with a
  separate `S0` line while the previous move is still running. For the last one every contour ends with 1 mm with `S0` on the move itself.
