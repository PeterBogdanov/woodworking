# -*- coding: utf-8 -*-
"""Тесты морфологии с учётом формы фрезы (boardcam/relief/cutter.py)."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from boardcam.relief.cutter import downsample_max, envelope, kernel, sweep  # noqa: E402


def _flat(rows=8, cols=8, value=10.0):
    return np.full((rows, cols), value, dtype=np.float32)


class DownsampleMaxTests(unittest.TestCase):
    def test_shape_and_max(self):
        rng = np.random.default_rng(42)
        z = rng.normal(size=(100, 200)).astype(np.float32)
        out = downsample_max(z, max_side=50)
        k = int(np.ceil(max(z.shape) / 50))
        self.assertEqual(out.shape, (int(np.ceil(100 / k)), int(np.ceil(200 / k))))
        self.assertEqual(out.dtype, np.float32)
        self.assertAlmostEqual(float(out.max()), float(z.max()), places=5)

    def test_every_block_value_not_below_sources(self):
        rng = np.random.default_rng(43)
        z = rng.normal(size=(25, 33)).astype(np.float32)
        max_side = 10
        out = downsample_max(z, max_side=max_side)
        H, W = z.shape
        k = int(np.ceil(max(H, W) / max_side))
        H_pad = ((H + k - 1) // k) * k
        W_pad = ((W + k - 1) // k) * k
        z_pad = np.pad(z, ((0, H_pad - H), (0, W_pad - W)), mode="edge")
        for bi in range(out.shape[0]):
            for bj in range(out.shape[1]):
                block = z_pad[bi*k:(bi+1)*k, bj*k:(bj+1)*k]
                self.assertGreaterEqual(float(out[bi, bj]), float(block.max()) - 1e-6)


class KernelTests(unittest.TestCase):
    def test_ball_includes_origin_and_off_increases_with_distance(self):
        kern = kernel("ball", dia_mm=4.0, dx=1.0, dy=1.0)
        d = { (di, dj): off for di, dj, off in kern }
        self.assertIn((0, 0), d)
        self.assertAlmostEqual(d[(0, 0)], 0.0)
        self.assertLess(d[(0, 0)], d[(1, 0)])
        self.assertLess(d[(1, 0)], d[(0, 2)])  # R=2, dist=2 => включено
        dists = {}
        for di, dj, off in kern:
            dist = np.hypot(dj * 1.0, di * 1.0)
            if dist not in dists:
                dists[dist] = off
            else:
                self.assertAlmostEqual(off, dists[dist])
        sorted_d = sorted(dists.keys())
        last_off = -1.0
        for dist in sorted_d:
            self.assertGreaterEqual(float(dists[dist]), last_off - 1e-6)
            last_off = float(dists[dist])

    def test_flat_all_offsets_zero(self):
        kern = kernel("flat", dia_mm=2.0, dx=0.5, dy=0.5)
        self.assertTrue(all(off == 0.0 for _, _, off in kern))


class EnvelopeTests(unittest.TestCase):
    def test_flat_plane_unchanged(self):
        z = _flat(8, 8, 10.0)
        out = envelope(z, width_mm=8.0, height_mm=8.0, dia_mm=3.0, tool_type="ball")
        np.testing.assert_allclose(out, z, atol=1e-6)

    def test_flat_plane_unchanged_flat_tool(self):
        z = _flat(8, 8, 10.0)
        out = envelope(z, width_mm=8.0, height_mm=8.0, dia_mm=3.0, tool_type="flat")
        np.testing.assert_allclose(out, z, atol=1e-6)

    def test_narrow_pit_is_filled_flat(self):
        z = _flat(10, 10, 10.0)
        z[5, 5] = -5.0
        out = envelope(z, width_mm=10.0, height_mm=10.0, dia_mm=3.0, tool_type="flat")
        self.assertGreater(float(out[5, 5]), float(z[5, 5]))
        self.assertAlmostEqual(float(out[5, 5]), 10.0, places=3)

    def test_narrow_pit_is_filled_ball(self):
        z = _flat(10, 10, 10.0)
        z[5, 5] = -5.0
        out = envelope(z, width_mm=10.0, height_mm=10.0, dia_mm=3.0, tool_type="ball")
        self.assertGreater(float(out[5, 5]), float(z[5, 5]))

    def test_envelope_never_below_z(self):
        rng = np.random.default_rng(44)
        for tool in ("flat", "ball"):
            with self.subTest(tool=tool):
                z = rng.normal(size=(12, 15)).astype(np.float32)
                out = envelope(z, width_mm=15.0, height_mm=12.0, dia_mm=3.0, tool_type=tool)
                self.assertTrue(np.all(out >= z - 1e-5))


class SweepTests(unittest.TestCase):
    def test_sweep_envelope_no_gouge(self):
        rng = np.random.default_rng(45)
        for tool in ("flat", "ball"):
            with self.subTest(tool=tool):
                z = rng.normal(size=(12, 15)).astype(np.float32)
                tip = envelope(z, width_mm=15.0, height_mm=12.0, dia_mm=3.0, tool_type=tool)
                out = sweep(tip, width_mm=15.0, height_mm=12.0, dia_mm=3.0, tool_type=tool)
                self.assertTrue(np.all(out >= z - 1e-5))


if __name__ == "__main__":
    unittest.main()
