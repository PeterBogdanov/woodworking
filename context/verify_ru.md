# Модуль verify (проверки)

lint.py: check_nc(.nc) — рапид в материале (G0 внизу), выход за заготовку, Z глубже лимита -(thick+profile_extra+0.5), G1 без подачи.
heightmap.py: verify_run — карта высот STL vs траектории: зарезы (gouge), дыры (gap), фреза не входит (cannot).
analytic.py: зазоры (clearance_rough/finish/profile), острейший угол, покрытие (coverage).
report.py: Report (section/line/fail/warn); вердикт — стабильный ключ ok/bad, текст report.verdict.*.

Отчёт генерится в run.py (generate), пишется в report.txt; метаданные — design.json (verdict/ok/files/seconds).
