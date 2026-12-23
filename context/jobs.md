# jobs module (jobs and run)

jobfile.py: job schema (schema=1): name, shape|mesh, preset, overrides, material, tools (roles->id),
options (flatten, profile_mode, roundover, keepouts, raster, mesh_pitch), notes. Validation -> JobError(code, params).

run.py: run_job -> design_for_job (OpenSCAD or STL/mesh) -> rules.plan -> generate:
- toolpaths (ops) -> .nc files: 00_flatten, 01_rough, 02_finish, 03_profile, 04_roundover, 05_groove;
- roundover: options.roundover (off/outer/pockets/holes/all), tools.roundover, op_roundover — axis along the edge, depth=doc;
- keepouts: options.keepouts (machine coords) -> refusals KEEPOUT_OVER_PART / KEEPOUT_OVER_PROFILE, z_safe raise, lint;
- report (Report) + job_sheet.md + preview.svg + model.stl + machined.bin + run.zip;
- design.json (run metadata).

sheet.py: different saved jobs on one blank. validate -> prepare (loads the jobs, refuses) -> lay_out (cam/sheet_nest.py) -> generate:
every (job, turn) is planned and checked by the code of run.py with the geometry already turned (design/transform.py), then operations
are merged by kind and bit; verify/sheet.py reads the written .nc back and measures every cut against the other parts.

direct.py: runs without a job, relief from a photo and surfacing. The server makes and checks the programs, save() writes nc/, report.txt,
preview.png (relief) or preview.svg (surfacing), model.stl (relief), design.json and run.zip with open_run / close_run of run.py. No job_sheet.md.
design.json has `kind`: a job may be called relief or surface too, then its runs lie in the same folder and have no `kind`.

free_stamp (run.py) names every new run: the second one in the same second gets `<stamp>-2`, a run never replaces another one.

jobsheet.py: job sheet (markdown). package.py: zip.
