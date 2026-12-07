import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief.toolpath import generate, tool_params


def _gen(d, rough_allowance=0.5, ramp=False, max_depth=3.0, size=(16, 16)):
    stock = 20.0
    if ramp:
        heights = np.linspace(stock, stock - max_depth, size[1], dtype=np.float32)
        heights = np.tile(heights[None, :], (size[0], 1))
    else:
        heights = np.full(size, stock - d, dtype=np.float32)
    rough = {"dia": 3.0, "stepover": 2.0, "stepdown": 1.0, "allowance": rough_allowance,
             "feed": 1000, "plunge": 300, "rpm": 10000}
    finish = {"dia": 1.0, "stepover": 0.5, "feed": 1000, "plunge": 300, "rpm": 10000}
    machine = {"z_safe": 5.0}
    return generate(heights, 100.0, 100.0, stock, rough, finish, machine), max_depth


class TestReliefToolpath(unittest.TestCase):
    def test_moves_stay_in_workspace(self):
        g, md = _gen(3.0)
        for (x0, y0, z0, x1, y1, z1, cutting) in g.moves:
            self.assertTrue(0.0 <= x1 <= 100.0, (x1, y1, z1))
            self.assertTrue(0.0 <= y1 <= 100.0)
            self.assertTrue(-md - 1e-3 <= z1 <= 5.0 + 1e-3, (x1, y1, z1))  # конец хода в рабочей зоне
            if cutting:
                self.assertTrue(z1 <= 0.0)                    # рез не выше верха
                self.assertTrue(z1 >= -md - 1e-6)

    def test_finish_follows_flat_surface(self):
        g, _ = _gen(1.0, rough_allowance=1.0)   # allowance >= depth → черновая пропущена
        cuts = [m for m in g.moves if m[6]]
        self.assertGreater(len(cuts), 0)
        for m in cuts:
            self.assertAlmostEqual(m[5], -1.0, places=2)     # z1 ≈ -1.0

    def test_roughing_present(self):
        g, _ = _gen(3.0)
        self.assertGreater(len(g.segs), 0)

    def test_ramp_moves_in_bounds(self):
        g, md = _gen(3.0, ramp=True)
        for (x0, y0, z0, x1, y1, z1, cutting) in g.moves:
            if cutting:
                self.assertTrue(-md - 1e-6 <= z1 <= 0.0)
                self.assertTrue(0.0 <= x1 <= 100.0)
                self.assertTrue(0.0 <= y1 <= 100.0)


class TestToolParams(unittest.TestCase):
    def test_rough_from_library(self):
        rec = {"id": "m", "dia": 6.35, "doc": 3.8, "stepover": 3.2,
               "feed": 2300.0, "plunge": 300.0, "rpm": 16000}
        p = tool_params(rec, "rough", allowance=0.5)
        self.assertEqual(p["dia"], 6.35)
        self.assertEqual(p["stepdown"], 3.8)          # doc → stepdown
        self.assertEqual(p["stepover"], 3.2)
        self.assertEqual(p["allowance"], 0.5)
        self.assertEqual(p["feed"], 2300.0)

    def test_finish_stepover_fallback(self):
        rec = {"id": "f", "dia": 19.05, "stepover": 0.0, "feed": 2000.0,
               "plunge": 450.0, "rpm": 16000}
        p = tool_params(rec, "finish")
        self.assertEqual(p["dia"], 19.05)
        self.assertAlmostEqual(p["stepover"], 19.05 * 0.1)   # stepover=0 → dia*0.1
        self.assertNotIn("allowance", p)
        self.assertNotIn("stepdown", p)


if __name__ == "__main__":
    unittest.main()
