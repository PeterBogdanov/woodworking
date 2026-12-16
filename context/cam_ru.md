# Модуль cam (траектории)

ops.py:
- op_rough(pockets, tool) — черновая по уровням (doc), припуск wall_allow/floor_allow.
- op_finish(pockets, tool) — чистовая: сначала растр дна, затем обход стенки (финальный проход вдоль борта).
- op_profile(path, depth, tab_z, tool) — контур по замкнутому пути, по уровням, табы.
- op_groove(path, depth, tool) — жёлоб шаровой фрезой, 3 витка вниз.
- op_flatten(blank, total, tool) — торцовка змейкой.
- cut_contour — обход стенки на расстоянии R (рампа + «хвост» добирает зону врезания).
- cut_raster / cut_raster_linear — растр дна: полярный (дуги) или линейный (строки вдоль X); связки между проходами (link_move), иначе подъём + врезание.

pocket.py: Pocket (region, rings, holes). raster()/raster_linear() — разбиение дна; contour_runs(R) — эквидистанта стенки кусками, где фреза влезает.
tabs.py: расстановка табов по длине пути. gcode.py: GCode (G0/G1, координаты, подачи).

Стратегия растра: polar (дуги вокруг центра — для круглых досок) / linear (строки вдоль X — для прямых стенок).
Выбор: auto → polar для circle, иначе linear; можно задать options.raster.

Ключевые числа (machine.json): z_safe=9, z_link=3, ramp_len=25, wall_allow=0.6, floor_allow=0.6, profile_extra=1.2, sag_rough=0.06, sag_finish=0.01.
