# data (machine / bits / materials)

machine.json: Onefinity Elite 2, Redline RTS-2 + HMI-600, field 812×812, max_blank 800.
router = id of the active record in routers [{id, name, dial}]: makita_rt0701c, bauer_23121eb (active).
dial = {points: [[dial, rpm], ...]} (linear interpolation) or {k, b} (rpm = k*dial + b).
The dial in programs and tables is computed for the active router; `dial` in materials.json holds Makita values.
z_safe=9, z_link=3, ramp_len=25, profile_extra=1.2, wall_allow=0.6, floor_allow=0.6,
tabs {count 5, len 23, h 4, ramp 13}, min_wall=4, min_floor=3, sag_rough=0.06, sag_finish=0.01.

tools.json: bits (id, name, type flat|bowl|ball|vee|surfacing|roundover, dia, loc, corner_r, rpm/rpm_max,
feed/plunge/ramp, stepover, doc, roles, num, color). Known:
- Whiteside 1372 Bowl & Tray: D19.05, R6.35, bowl, role finish (floor fillet finish).
- Molly Mill 1/4" (8675309-M): D6.35, flat, roles rough/profile (profile variant loc 40 mm).
- roles: rough / finish / profile / groove / surface / roundover.
- roundover: type=roundover, corner_r = radius, dia = 2*corner_r, doc = rounding depth, roles=[roundover];
  IDC RO-SET-48: roundover_18 (R1/8", doc 3.048), roundover_14 (R1/4", doc 6.223), pointed tip, axis along the edge.

materials.json: species (id, title, janka, feed_scale, rpm, dial, reference). Maple, walnut, etc.
Optional title_en / notes_en / hint_en hold the English text; store.localized(rec, field, lang) falls back to the base field.

clamps.json (optional): clamp presets {id, title, title_en, kind rect|circle, size [x, y] or r, z, measured}.
Edited in the Library tab, offered by every keep-out editor (jobs, surfacing, relief). A placed zone is a copy of the preset.
