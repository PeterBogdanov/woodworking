# Workshop: what is on hand

The hardware boardcam programs are written for. Update this file when something is bought, sold or measured.
Values used in calculations live in `data/machine.json`, `data/tools.json` and `data/clamps.json`.

## Machine

| item | model | notes |
|---|---|---|
| CNC | Onefinity Elite 2 Woodworker | field 812 × 812 mm |
| Controller | Redline RTS-2 + HMI-600 | G-code: [supported codes](https://docs.realtimecnc.com/gcodes/) |
| I/O box | Redline Mini I/O (DB25), 12 V 500 mA power supply | ATC port, outputs 1 and 2 (5 V DC, 100 mA). Checked on the machine 2026-12-22: outputs switch with the power supply plugged in, without it there is no voltage on output 1. `M64 P0` switches the output labelled 1 (controller Output 0), so the labels of this box are correct; on the first batch they were swapped |
| Router | Bauer 23121E-B | switched by its own toggle until the relay is connected; dial table from the manual, not checked with a tachometer |

The Makita RT0701C is dead; it stays in `data/machine.json` as a second router profile.

## Probing

| item | what it finds | where it sits |
|---|---|---|
| [Onefinity 3-Axis XYZ Touch Probe](https://www.onefinitycnc.com/product-page/onefinity-3-axis-xyz-touch-probe) | the workpiece zero: X, Y and Z, front-left corner | placed on the workpiece |
| [Onefinity Eazy-Z Tool Setter](https://www.onefinitycnc.com/product-page/eazy-z-tool-setter-elite-series-only) | the length of the bit after a tool change | fixed on the table |

Order: Home All → measure the bit on the tool setter → probe X Y Z → start
([Onefinity guide](https://forum.onefinitycnc.com/t/using-the-toolsetter-with-redline-controller-quickstart-guide/37933)).

## Ordered, not here yet

- IoT Power Relay (Amazon B00WV7GMA2): lets the controller switch the router with `M3` / `M5`.
  Wired straight to an output of the Mini I/O, + to + and - to -, no extra power supply ([wiring guide](https://forum.onefinitycnc.com/t/redline-cnc-mini-i-o-wiring-guide-iot-relay-faq/38000), loads up to 10 A at 120 V).
  The router relay goes to output 1 of the box (controller Output 0): `M3` / `M5` switch it when the spindle is set to On/Off.

## Bits

`data/tools.json` lists 11 bits, T1–T11. Which of them are really in the drawer is not confirmed yet.

## Clamps

Two presets in `data/clamps.json`. Pad sizes and the 25 mm height are not measured.

## Planned

- Laser module: [Onefinity J Tech 34W 2-in-1](https://www.onefinitycnc.com/product-page/onefinity-j-tech-34w-laser-2-in-1-laser), chosen on 2026-12-24, not bought yet ([laser.md](laser.md)).
