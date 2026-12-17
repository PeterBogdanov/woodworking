# -*- coding: utf-8 -*-
"""Тесты симуляции обработанной поверхности (boardcam/relief/simulate.py)."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from boardcam.relief.simulate import machined_heights  # noqa: E402


def _groove(rows=16, cols=16, value=20.0, groove_cols=(8,), groove_val=0.0):
    """Плоская поверхность value со «щелью» (низкая зона) в столбцах groove_cols."""
    z = np.full((rows, cols), value, dtype=np.float32)
    for c in groove_cols:
        z[:, c] = groove_val
    return z


class MachinedHeightsTests(unittest.TestCase):
    def test_shape_and_dtype(self):
        z = np.full((8, 12), 20.0, dtype=np.float32)
        out = machined_heights(z, tool_dia_mm=4.0, width_mm=12, height_mm=8)
        self.assertEqual(out.shape, z.shape)
        self.assertEqual(out.dtype, np.float32)

    def test_no_tool_is_identity(self):
        z = _groove()
        for dia in (None, 0.0, -3.0):
            out = machined_heights(z, tool_dia_mm=dia, width_mm=16, height_mm=16)
            np.testing.assert_array_equal(out, z)

    def test_tool_thinner_than_pixel_is_identity(self):
        # px_per_mm = 1 → радиус фрезы 0.4 мм → r=0 → без изменений
        z = _groove()
        out = machined_heights(z, tool_dia_mm=0.5, width_mm=16, height_mm=16)
        np.testing.assert_array_equal(out, z)

    def test_flat_surface_unchanged(self):
        z = np.full((8, 8), 20.0, dtype=np.float32)
        out = machined_heights(z, tool_dia_mm=6.0, width_mm=8, height_mm=8)
        np.testing.assert_allclose(out, z)

    def test_narrow_valley_is_filled(self):
        # щель шириной 1 узел (шаг 16/15 мм) + R=1.25 мм → фреза не влезает, щель заполняется
        z = _groove(groove_cols=(8,))
        out = machined_heights(z, tool_dia_mm=2.5, width_mm=16, height_mm=16)
        self.assertGreater(float(out.min()), float(z.min()))

    def test_wide_valley_is_kept(self):
        # щель шириной 5 узлов + R=1.25 мм → центр щели остаётся нетронутым
        z = _groove(groove_cols=(6, 7, 8, 9, 10))
        out = machined_heights(z, tool_dia_mm=2.5, width_mm=16, height_mm=16)
        self.assertEqual(float(out.min()), float(z.min()))

    def test_result_within_range(self):
        z = np.array([[20, 20, 0, 20, 20],
                      [20, 0, 0, 0, 20],
                      [0, 0, 0, 0, 0]], dtype=np.float32)
        out = machined_heights(z, tool_dia_mm=4.0, width_mm=5, height_mm=3)
        self.assertGreaterEqual(float(out.min()), float(z.min()) - 1e-6)
        self.assertLessEqual(float(out.max()), float(z.max()) + 1e-6)


if __name__ == "__main__":
    unittest.main()
