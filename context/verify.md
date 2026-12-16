# verify module (checks)

lint.py: check_nc(.nc) — rapid in material (G0 at depth), out-of-blank move, Z deeper than limit -(thick+profile_extra+0.5), G1 without feed.
heightmap.py: verify_run — heightmap STL vs toolpaths: gouges, gaps, unreachable (cannot).
analytic.py: clearances (clearance_rough/finish/profile), sharpest angle, coverage.
report.py: Report (section/line/fail/warn); verdict — stable key ok/bad, text report.verdict.*.

The report is generated in run.py (generate) and written to report.txt; metadata — design.json (verdict/ok/files/seconds).
