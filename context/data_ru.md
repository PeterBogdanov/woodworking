# data (станок / фрезы / материалы)

machine.json: Onefinity Elite 2, Redline RTS-2 + HMI-600, поле 812×812, max_blank 800.
router = id активной записи в routers [{id, name, dial}]: makita_rt0701c, bauer_23121eb (активен).
dial = {points: [[диск, об/мин], ...]} (линейная интерполяция) или {k, b} (об/мин = k*диск + b).
Диск в программах и таблицах считается для активного роутера; `dial` в materials.json хранит значения для Makita.
z_safe=9, z_link=3, ramp_len=25, profile_extra=1.2, wall_allow=0.6, floor_allow=0.6,
tabs {count 5, len 23, h 4, ramp 13}, min_wall=4, min_floor=3, sag_rough=0.06, sag_finish=0.01.

tools.json: фрезы (id, name, type flat|bowl|ball|vee|surfacing|roundover, dia, loc, corner_r, rpm/rpm_max,
feed/plunge/ramp, stepover, doc, roles, num, color). Известные:
- Whiteside 1372 Bowl & Tray: D19.05, R6.35, bowl, роль finish (чистовое скругление дна).
- Molly Mill 1/4" (8675309-M): D6.35, flat, роли rough/profile (у контурной loc 40 мм).
- роли: rough / finish / profile / groove / surface / roundover.
- roundover: type=roundover, corner_r = радиус, dia = 2*corner_r, doc = глубина скругления, roles=[roundover];
  IDC RO-SET-48: roundover_18 (R1/8", doc 3.048), roundover_14 (R1/4", doc 6.223), pointed tip, ось по кромке.

materials.json: породы (id, title, janka, feed_scale, rpm, dial, reference). Клён (maple), орех (walnut), и др.
Необязательные title_en / notes_en / hint_en хранят английский текст; store.localized(rec, field, lang) при их отсутствии берёт основное поле.

clamps.json (необязателен): заготовки прижимов {id, title, title_en, kind rect|circle, size [x, y] или r, z, measured}.
Правятся на вкладке «Библиотека», доступны во всех редакторах зон (задания, торцовка, рельеф). Поставленная зона - копия заготовки.
