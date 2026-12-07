import os
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief.relief import heights_mm, relief_stl


class TestRelief(unittest.TestCase):
    def test_heights_mm_uint16(self):
        heightmap = np.random.randint(0, 65536, (8, 8), dtype=np.uint16)
        result = heights_mm(heightmap, max_depth=5.0, stock_thickness=20.0)
        self.assertEqual(result.dtype, np.float32)
        self.assertEqual(result.shape, (8, 8))
        self.assertTrue(np.all(result >= 15.0))
        self.assertTrue(np.all(result <= 20.0))
        imax = np.unravel_index(heightmap.argmax(), heightmap.shape)
        imin = np.unravel_index(heightmap.argmin(), heightmap.shape)
        self.assertGreater(result[imax], result[imin])

    def test_heights_mm_float(self):
        heightmap = np.array([[0.0, 0.25, 0.5, 1.0],
                              [1.0, 0.5, 0.25, 0.0]], dtype=np.float32)
        result = heights_mm(heightmap, max_depth=5.0, stock_thickness=20.0)
        self.assertAlmostEqual(float(result.max()), 20.0, places=5)
        self.assertAlmostEqual(float(result.min()), 15.0, places=5)
        self.assertAlmostEqual(float(result[0, 2]), 17.5, places=5)  # v=0.5

    def test_relief_stl(self):
        heightmap = np.random.rand(8, 8).astype(np.float32)
        data = relief_stl(heightmap, width_mm=100.0, height_mm=100.0,
                          max_depth=5.0, stock_thickness=20.0)
        self.assertEqual(data[:80], b"\x00" * 80)
        count = struct.unpack("<I", data[80:84])[0]
        self.assertEqual(len(data), 84 + count * 50)

        expected = 4 * 7 * 7 + 4 * 7 + 4 * 7   # верх+дно+борта для 8x8
        self.assertEqual(count, expected)

        off = 84
        for _ in range(count):
            struct.unpack("<3f", data[off:off + 12])        # нормаль
            v1 = struct.unpack("<3f", data[off + 12:off + 24])
            v2 = struct.unpack("<3f", data[off + 24:off + 36])
            v3 = struct.unpack("<3f", data[off + 36:off + 48])
            off += 50
            for x, y, z in (v1, v2, v3):
                self.assertGreaterEqual(x, 0.0)
                self.assertLessEqual(x, 100.0)
                self.assertGreaterEqual(y, 0.0)
                self.assertLessEqual(y, 100.0)
                self.assertGreaterEqual(z, 0.0)
                self.assertLessEqual(z, 20.0)


if __name__ == "__main__":
    unittest.main()
