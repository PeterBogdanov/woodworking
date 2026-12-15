# Модуль jobs (задания и прогон)

jobfile.py: схема задания (schema=1): name, shape|mesh, preset, overrides, material, tools (роли→id),
options (flatten, profile_mode, roundover, keepouts, raster, mesh_pitch), notes. Валидация → JobError(code, params).

run.py: run_job → design_for_job (OpenSCAD или STL/mesh) → rules.plan → generate:
- траектории (ops) → .nc файлы: 00_flatten, 01_rough, 02_finish, 03_profile, 04_roundover, 05_groove;
- roundover: options.roundover (off/outer/pockets/holes/all), tools.roundover, op_roundover — ось по кромке, depth=doc;
- keepouts: options.keepouts (машинные коорд.) → отказы KEEPOUT_OVER_PART / KEEPOUT_OVER_PROFILE, подъём z_safe, lint;
- отчёт (Report) + job_sheet.md + preview.svg + model.stl + machined.bin + run.zip;
- design.json (метаданные прогона).

jobsheet.py: карта работы (markdown). package.py: zip.
