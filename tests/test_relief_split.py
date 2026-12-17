import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief.toolpath import generate, generate_rough, generate_finish
from boardcam.post.grbl import render


STOCK = 20.0
MAX_DEPTH = 3.0
WIDTH = 100.0
HEIGHT = 100.0
ROUGH = {"dia": 3.0, "stepover": 2.0, "stepdown": 1.0, "allowance": 0.5,
         "feed": 1500.0, "plunge": 400.0}
FINISH = {"dia": 1.5, "stepover": 1.0, "feed": 1200.0, "plunge": 300.0}
MACHINE = {"z_safe": 5.0}


def _ramp_heights(size=(16, 16)):
    heights = np.linspace(STOCK, STOCK - MAX_DEPTH, size[1], dtype=np.float32)
    return np.tile(heights[None, :], (size[0], 1))


class TestReliefSplit(unittest.TestCase):
    def _programs(self):
        heights = _ramp_heights()
        rough = generate_rough(heights, WIDTH, HEIGHT, STOCK, ROUGH, MACHINE)
        finish = generate_finish(heights, WIDTH, HEIGHT, STOCK, FINISH, MACHINE)
        full = generate(heights, WIDTH, HEIGHT, STOCK, ROUGH, FINISH, MACHINE)
        return rough, finish, full

    def test_split_lines_equal_full_program(self):
        rough, finish, full = self._programs()
        self.assertEqual(rough.L + finish.L, full.L)

    def test_split_comments(self):
        rough, finish, _ = self._programs()
        rough_lines = [line for line in rough.L]
        finish_lines = [line for line in finish.L]

        self.assertTrue(any("relief roughing" in line for line in rough_lines))
        self.assertFalse(any("relief finishing" in line for line in rough_lines))

        self.assertTrue(any("relief finishing" in line for line in finish_lines))
        self.assertFalse(any("relief roughing" in line for line in finish_lines))
        self.assertIn("relief done", finish_lines[-1])

    def test_split_moves_equal_full_program(self):
        rough, finish, full = self._programs()
        # Each program starts from its own origin, so only cutting moves must match.
        def cuts(moves):
            return [m for m in moves if m[6]]
        self.assertEqual(cuts(rough.moves) + cuts(finish.moves), cuts(full.moves))

    def test_render_rpm_in_each_program(self):
        rough, finish, _ = self._programs()
        for prog in (rough, finish):
            out_18000 = render(prog, rpm=18000)
            out_12000 = render(prog, rpm=12000)

            self.assertEqual(out_18000.count("M3 S18000"), 1)
            self.assertEqual(out_12000.count("M3 S12000"), 1)
            self.assertNotIn("M3 S12000", out_18000)
            self.assertNotIn("M3 S18000", out_12000)


if __name__ == "__main__":
    unittest.main()
