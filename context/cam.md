# cam module (toolpaths)

ops.py:
- op_rough(pockets, tool) — roughing in levels (doc), allowance wall_allow/floor_allow.
- op_finish(pockets, tool) — finish: floor raster first, then wall trace (final pass along the wall).
- op_profile(path, depth, tab_z, tool) — profile along a closed path, by levels, tabs.
- op_groove(path, depth, tool) — groove with a ball bit, 3 turns down.
- op_flatten(blank, total, tool) — surfacing in a snake pattern.
- cut_contour — wall trace at distance R (ramp + "tail" recuts the entry zone).
- cut_raster / cut_raster_linear — floor raster: polar (arcs) or linear (rows along X); links between passes (link_move), otherwise lift + plunge.

pocket.py: Pocket (region, rings, holes). raster()/raster_linear() — floor partitioning; contour_runs(R) — wall offset in chunks where the bit fits.
tabs.py: tab placement along path length. gcode.py: GCode (G0/G1, coordinates, feeds).

Raster strategy: polar (arcs around the center — for round boards) / linear (rows along X — for straight walls).
Selection: auto -> polar for circle, otherwise linear; can be set via options.raster.

Key numbers (machine.json): z_safe=9, z_link=3, ramp_len=25, wall_allow=0.6, floor_allow=0.6, profile_extra=1.2, sag_rough=0.06, sag_finish=0.01.
