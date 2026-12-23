# Модуль jobs (задания и прогон)

jobfile.py: схема задания (schema=1): name, shape|mesh, preset, overrides, material, tools (роли→id),
options (flatten, profile_mode, roundover, keepouts, raster, mesh_pitch), notes. Валидация → JobError(code, params).

run.py: run_job → design_for_job (OpenSCAD или STL/mesh) → rules.plan → generate:
- траектории (ops) → .nc файлы: 00_flatten, 01_rough, 02_finish, 03_profile, 04_roundover, 05_groove;
- roundover: options.roundover (off/outer/pockets/holes/all), tools.roundover, op_roundover — ось по кромке, depth=doc;
- keepouts: options.keepouts (машинные коорд.) → отказы KEEPOUT_OVER_PART / KEEPOUT_OVER_PROFILE, подъём z_safe, lint;
- отчёт (Report) + job_sheet.md + preview.svg + model.stl + machined.bin + run.zip;
- design.json (метаданные прогона).

sheet.py: разные сохранённые задания на одной заготовке. validate → prepare (загрузка заданий, отказы) → lay_out (cam/sheet_nest.py) → generate:
каждая пара (задание, поворот) планируется и проверяется кодом run.py с уже повёрнутой геометрией (design/transform.py), затем операции
сливаются по виду и фрезе; verify/sheet.py читает готовые .nc и измеряет каждый рез относительно остальных деталей.

direct.py: прогоны без задания, рельеф из фото и торцовка. Программы считает и проверяет сервер, save() пишет nc/, report.txt,
preview.png (рельеф) или preview.svg (торцовка), model.stl (рельеф), design.json и run.zip через open_run / close_run из run.py. Карты работы нет.
В design.json есть `kind`: задание тоже может называться relief или surface, тогда его прогоны лежат в той же папке, но без `kind`.

free_stamp (run.py) даёт имя каждому новому прогону: второй за ту же секунду получает `<stamp>-2`, прогон никогда не заменяет другой.

jobsheet.py: карта работы (markdown). package.py: zip.
