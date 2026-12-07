# data (станок / фрезы / материалы)

machine.json: Onefinity Elite 2, MASSO G3 Touch, Makita RT0701C, поле 812×812, max_blank 800.
z_safe=9, z_link=3, ramp_len=25, profile_extra=1.2, wall_allow=0.6, floor_allow=0.6,
tabs {count 5, len 23, h 4, ramp 13}, min_wall=4, min_floor=3, sag_rough=0.06, sag_finish=0.01.

tools.json: фрезы (id, name, type flat|bowl|ball|vee|surfacing, dia, loc, corner_r, rpm/rpm_max,
feed/plunge/ramp, stepover, doc, roles, num, color). Известные:
- Whiteside 1372 Bowl & Tray: D19.05, R6.35, bowl, роль finish (чистовое скругление дна).
- Molly Mill 1/4" (8675309-M): D6.35, flat, роли rough/profile (у контурной loc 40 мм).
- роли: rough / finish / profile / groove / surface.

materials.json: породы (id, title, janka, feed_scale, rpm, dial, reference). Клён (maple), орех (walnut), и др.
