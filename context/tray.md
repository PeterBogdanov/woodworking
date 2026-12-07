# Фигура tray (лоток с отсеками)

Доска со скруглёнными углами, бортиком и сеткой отсеков n_x × n_y (всего карманов = n_x × n_y).

Параметры:
- Заготовка (сырая доска): blank_x (X), blank_y (Y), blank_thick (толщина).
- Изделие: length (X), width (Y), thick (высота Z), corner_r (внешние углы),
  rim_w (бортик), pocket_depth (глубина отсеков от верха).
- Отсеки: n_x, n_y (число по X/Y), divider_w (толщина перегородок), pocket_r (скругление углов отсека).

Формулы:
- cell_w = (length − 2·rim_w − (n_x−1)·divider_w) / n_x
- cell_h = (width − 2·rim_w − (n_y−1)·divider_w) / n_y
- толщина дна = thick − pocket_depth
- wall_min = min(rim_w, divider_w)

Ограничения:
- thick: [12…60] (меньше 12 обрезается до 12)
- pocket_depth: [4…15.5], ≤ thick − 3 (мин. дно 3 мм)
- wall_min ≥ 4 мм (иначе отказ WALL_MIN)
- заготовка ≥ лотка + запас под контурную фрезу (по X/Y)

Фрезы: чистовой Whiteside 1372 (D19.05, R6.35 bowl) → скругление дна bowl_r=6.35;
контур molly_mill_250_profile (D6.35, loc 40 мм).
