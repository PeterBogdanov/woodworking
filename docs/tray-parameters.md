# `tray` shape parameters

Reference. Tray = a board with rounded corners, a rim and a `n_x × n_y` grid of pockets.

## Blank (raw board)

| Parameter | Meaning |
|---|---|
| `blank_x` | board width along X, mm |
| `blank_y` | board depth along Y, mm |
| `blank_thick` | board thickness, mm |

## Product (tray)

| Parameter | Meaning |
|---|---|
| `length` | tray length along X, mm |
| `width` | tray width along Y, mm |
| `thick` | **tray height along Z** (final product height) |
| `corner_r` | outer corner radius, mm |
| `rim_w` | rim (outer frame) width, mm |
| `pocket_depth` | pocket depth from the top, mm |

## Pockets

| Parameter | Meaning |
|---|---|
| `n_x` | pockets along X (total = `n_x × n_y`) |
| `n_y` | pockets along Y |
| `divider_w` | divider thickness, mm |
| `pocket_r` | pocket corner radius, mm |

## Formulas

- `cell_w = (length − 2·rim_w − (n_x−1)·divider_w) / n_x`
- `cell_h = (width − 2·rim_w − (n_y−1)·divider_w) / n_y`
- floor thickness = `thick − pocket_depth`

## Constraints

- `thick`: range [12…60] — below 12 is clamped.
- `pocket_depth`: range [4…15.5] and `≤ thick − 3` (min. floor 3 mm).
- wall (`rim_w` or `divider_w`) must be ≥ 4 mm (`min_wall`).
- blank must be larger than the tray: X/Y clearance for the profile bit, thickness ≥ `thick`.
