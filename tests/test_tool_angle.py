# -*- coding: utf-8 -*-
"""Тесты угла V-фрезы и валидации инструментов (boardcam)."""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from boardcam.library.store import validate_tool  # noqa: E402
from boardcam.relief.cutter import envelope, kernel, sweep  # noqa: E402


def _vee_kernel_dict(angle=None, dia_mm=6.0, dx=1.0, dy=1.0):
    return {
        (di, dj): off
        for di, dj, off in kernel(
            "vee", dia_mm=dia_mm, dx=dx, dy=dy, angle=angle
        )
    }


class VeeKernelTests(unittest.TestCase):
    def test_vee_90_offsets(self):
        d = _vee_kernel_dict(angle=90)
        self.assertAlmostEqual(d[(0, 0)], 0.0, delta=1e-9)
        self.assertAlmostEqual(d[(0, 1)], 1.0, delta=1e-9)
        self.assertAlmostEqual(d[(0, 2)], 2.0, delta=1e-9)

    def test_vee_60_offsets(self):
        d = _vee_kernel_dict(angle=60)
        expected = 1.0 / math.tan(math.radians(30.0))
        self.assertAlmostEqual(d[(0, 1)], expected, delta=1e-6)
        self.assertAlmostEqual(d[(0, 1)], 1.7320508, delta=1e-6)

    def test_vee_without_angle_all_zero(self):
        kern = kernel("vee", dia_mm=6.0, dx=1.0, dy=1.0)
        self.assertTrue(all(off == 0.0 for _, _, off in kern))


class VeeEnvelopeSweepTests(unittest.TestCase):
    def test_vee_flat_plane_unchanged(self):
        z = np.full((20, 20), -2.0, dtype=np.float32)
        out = envelope(
            z,
            width_mm=19.0,
            height_mm=19.0,
            dia_mm=6.0,
            tool_type="vee",
            angle=60,
        )
        np.testing.assert_allclose(out, z, atol=1e-6)

    def test_vee_sweep_no_gouge(self):
        rng = np.random.default_rng(3)
        z = rng.uniform(-3.0, 0.0, size=(30, 30)).astype(np.float32)
        tip = envelope(
            z,
            width_mm=29.0,
            height_mm=29.0,
            dia_mm=6.0,
            tool_type="vee",
            angle=60,
        )
        out = sweep(
            tip,
            width_mm=29.0,
            height_mm=29.0,
            dia_mm=6.0,
            tool_type="vee",
            angle=60,
        )
        self.assertTrue(np.all(out >= z - 1e-5))

    def test_vee_narrow_pit_depth_limited_by_neighbours(self):
        z = np.zeros((21, 21), dtype=np.float32)
        z[10, 10] = -3.0

        vee_out = envelope(
            z,
            width_mm=20.0,
            height_mm=20.0,
            dia_mm=6.0,
            tool_type="vee",
            angle=90,
        )
        self.assertAlmostEqual(float(vee_out[10, 10]), -1.0, delta=1e-6)

        flat_out = envelope(
            z,
            width_mm=20.0,
            height_mm=20.0,
            dia_mm=6.0,
            tool_type="flat",
        )
        self.assertAlmostEqual(float(flat_out[10, 10]), 0.0, delta=1e-6)


class ValidateToolTests(unittest.TestCase):
    @staticmethod
    def _base_vee():
        return {
            "id": "v",
            "name": "v",
            "type": "vee",
            "dia": 9.525,
            "loc": 7.62,
            "rpm": 16000,
            "rpm_max": 24000,
            "feed": 1200,
            "plunge": 200,
            "ramp": 600,
            "stepover": 2.5,
            "doc": 1.5,
            "roles": ["groove"],
            "angle": 60,
            "flutes": 3,
            "oal": 50.8,
        }

    @staticmethod
    def _codes(rec):
        return {err["code"] for err in validate_tool(rec)}

    def test_valid_vee(self):
        self.assertEqual(validate_tool(self._base_vee()), [])

    def test_vee_missing_angle(self):
        rec = self._base_vee()
        rec.pop("angle")
        self.assertIn("errors.library.vee_angle", self._codes(rec))

    def test_vee_angle_range(self):
        rec = self._base_vee()
        rec["angle"] = 180
        self.assertIn("errors.library.angle_range", self._codes(rec))

    def test_flutes_must_be_integer(self):
        rec = self._base_vee()
        rec["flutes"] = 2.5
        self.assertIn("errors.library.flutes_int", self._codes(rec))

    def test_valid_flat_without_angle_flutes_oal(self):
        rec = self._base_vee()
        rec["type"] = "flat"
        rec.pop("angle")
        rec.pop("flutes")
        rec.pop("oal")
        self.assertEqual(validate_tool(rec), [])


if __name__ == "__main__":
    unittest.main()
