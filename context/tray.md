# tray shape (tray with compartments)

A board with rounded corners, a rim and a grid of pockets n_x × n_y (total pockets = n_x × n_y).

Parameters:
- Blank (raw board): blank_x (X), blank_y (Y), blank_thick (thickness).
- Product: length (X), width (Y), thick (Z height), corner_r (outer corners),
  rim_w (rim), pocket_depth (pocket depth from the top).
- Pockets: n_x, n_y (count along X/Y), divider_w (divider thickness), pocket_r (pocket corner radius).

Formulas:
- cell_w = (length − 2·rim_w − (n_x−1)·divider_w) / n_x
- cell_h = (width − 2·rim_w − (n_y−1)·divider_w) / n_y
- floor thickness = thick − pocket_depth
- wall_min = min(rim_w, divider_w)

Constraints:
- thick: [12…60] (below 12 is clamped to 12)
- pocket_depth: [4…15.5], ≤ thick − 3 (min. floor 3 mm)
- wall_min ≥ 4 mm (otherwise refusal WALL_MIN)
- blank ≥ tray + allowance for the profile bit (X/Y)

Bits: finish Whiteside 1372 (D19.05, R6.35 bowl) -> floor fillet bowl_r=6.35;
profile molly_mill_250_profile (D6.35, loc 40 mm).
