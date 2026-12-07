import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.cam.gcode import GCode
from boardcam.post.grbl import render, default_config, has_arcs


def _body():
    g = GCode()
    g.c("( relief test )")
    g.go(z=9.0, move="G0")
    g.go(x=0.0, y=0.0, move="G0")
    g.go(z=-1.0, f=500.0)
    g.go(x=100.0, y=0.0, z=-1.0, f=2000.0)
    g.go(z=9.0, move="G0")
    return g


class TestGrbl(unittest.TestCase):
    def test_default_grbl(self):
        t = render(_body(), z_safe=9.0, rpm=12000)
        lines = t.splitlines()
        for token in ("G21", "G90", "G17", "G94", "M3 S12000", "M5"):
            self.assertIn(token, lines)
        self.assertEqual(lines[-1], "M2")
        self.assertIn("UNVERIFIED", t)
        i_m5 = lines.index("M5")
        self.assertTrue(any(l == "G0 Z9" for l in lines[:i_m5]))  # отвод перед стопом
        self.assertFalse(has_arcs(t))                              # только линейные ходы

    def test_line_numbers(self):
        cfg = default_config()
        cfg["line_numbers"] = True
        lines = render(_body(), cfg=cfg).splitlines()
        self.assertTrue(any(l.startswith("N10 ") for l in lines))
        self.assertTrue(all(not l.startswith("N") or " " in l for l in lines))

    def test_custom_dialect(self):
        cfg = {"spindle_off": "M05", "program_end": "M30"}
        lines = render(_body(), cfg=cfg).splitlines()
        self.assertIn("M05", lines)
        self.assertEqual(lines[-1], "M30")

    def test_mm_absolute_retract_spindle_stop(self):
        lines = render(_body(), z_safe=9.0, rpm=12000).splitlines()
        self.assertIn("G21", lines)          # миллиметры
        self.assertIn("G90", lines)          # абсолютные координаты
        self.assertEqual(lines[-1], "M2")    # конец программы
        self.assertEqual(lines[-2], "G0 X0 Y0")  # парковка


if __name__ == "__main__":
    unittest.main()
