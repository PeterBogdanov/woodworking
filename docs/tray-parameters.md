# Параметры фигуры `tray` / `tray` shape parameters

Памятка (RU / EN). Лоток = доска со скруглёнными углами, бортиком и сеткой отсеков `n_x × n_y`.
Tray = a board with rounded corners, a rim and a `n_x × n_y` grid of pockets.

## Заготовка / Blank (raw board)

| Параметр | Пояснение (RU) | Meaning (EN) |
|---|---|---|
| `blank_x` | ширина доски по X, мм | board width along X, mm |
| `blank_y` | глубина доски по Y, мм | board depth along Y, mm |
| `blank_thick` | толщина доски, мм | board thickness, mm |

## Изделие / Product (tray)

| Параметр | Пояснение (RU) | Meaning (EN) |
|---|---|---|
| `length` | длина лотка по X, мм | tray length along X, mm |
| `width` | ширина лотка по Y, мм | tray width along Y, mm |
| `thick` | **высота лотка по Z** (итоговая высота изделия) | **tray height along Z** (final product height) |
| `corner_r` | радиус скругления внешних углов, мм | outer corner radius, mm |
| `rim_w` | ширина бортика (внешней рамки), мм | rim (outer frame) width, mm |
| `pocket_depth` | глубина отсеков от верха, мм | pocket depth from the top, mm |

## Отсеки / Pockets

| Параметр | Пояснение (RU) | Meaning (EN) |
|---|---|---|
| `n_x` | отсеков по X (всего = `n_x × n_y`) | pockets along X (total = `n_x × n_y`) |
| `n_y` | отсеков по Y | pockets along Y |
| `divider_w` | толщина перегородок, мм | divider thickness, mm |
| `pocket_r` | скругление углов отсека, мм | pocket corner radius, mm |

## Формулы / Formulas

- `cell_w = (length − 2·rim_w − (n_x−1)·divider_w) / n_x`
- `cell_h = (width − 2·rim_w − (n_y−1)·divider_w) / n_y`
- толщина днища / floor thickness = `thick − pocket_depth`

## Ограничения / Constraints

- `thick`: диапазон [12…60] — меньше 12 не выйдет. / range [12…60] — below 12 is clamped.
- `pocket_depth`: диапазон [4…15.5] и `≤ thick − 3` (мин. дно 3 мм). / range [4…15.5] and `≤ thick − 3` (min. floor 3 mm).
- стенка (`rim_w` или `divider_w`) должна быть ≥ 4 мм (`min_wall`). / wall (`rim_w` or `divider_w`) must be ≥ 4 mm (`min_wall`).
- заготовка должна быть больше лотка: по X/Y — запас под контурную фрезу, по толщине — ≥ `thick`. / blank must be larger than the tray: X/Y clearance for the profile bit, thickness ≥ `thick`.
