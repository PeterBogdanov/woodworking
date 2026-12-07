import io
import os
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief.depth import compute_heightmap


def _png_bytes(array):
    img = Image.fromarray(np.asarray(array, dtype=np.uint8))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _jpg_bytes(array):
    img = Image.fromarray(np.asarray(array, dtype=np.uint8))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _solid(value, size=(100, 100)):
    return _png_bytes(np.full((size[0], size[1]), value, dtype=np.uint8))


def _vgradient(size=(100, 100)):
    # яркость растёт вдоль строк (сверху вниз)
    row = np.arange(size[0], dtype=np.float32) * (255.0 / (size[0] - 1))
    arr = np.tile(row[:, None], (1, size[1])).astype(np.uint8)
    return _png_bytes(arr)


class TestReliefDepth(unittest.TestCase):
    def test_output_type_and_range(self):
        result = compute_heightmap(_solid(255))
        self.assertIsInstance(result, np.ndarray)
        self.assertEqual(result.dtype, np.uint16)
        self.assertFalse(np.isnan(result).any())
        self.assertTrue((result >= 0).all() and (result <= 65535).all())

    def test_jpeg_and_png(self):
        arr = np.full((64, 64), 128, dtype=np.uint8)
        for data in (_png_bytes(arr), _jpg_bytes(arr)):
            result = compute_heightmap(data)
            self.assertEqual(result.shape, (64, 64))
            self.assertEqual(result.dtype, np.uint16)

    def test_shape_with_edge_crop(self):
        self.assertEqual(compute_heightmap(_solid(255)).shape, (100, 100))
        self.assertEqual(compute_heightmap(_solid(255), edge_crop=2).shape, (96, 96))

    def test_invert(self):
        bright = compute_heightmap(_solid(255), invert=True)
        self.assertTrue(np.all(bright <= 1))          # белое → почти 0
        dark = compute_heightmap(_solid(0), invert=True)
        self.assertTrue(np.all(dark >= 65534))        # чёрное → почти 65535

    def test_monotonic_gradient(self):
        result = compute_heightmap(_vgradient())
        diff = np.diff(result.astype(np.int32), axis=0)  # ярче ниже → значение не меньше
        self.assertTrue((diff >= 0).all())

    def test_contrast_increases_spread(self):
        arr = _vgradient()
        self.assertGreater(compute_heightmap(arr, contrast=2.0).std(),
                           compute_heightmap(arr, contrast=1.0).std())

    def test_no_edge_artifacts(self):
        result = compute_heightmap(_solid(128))
        self.assertEqual(result.max(), result.min())

    def test_auto_equals_luminance(self):
        arr = _vgradient()
        np.testing.assert_array_equal(compute_heightmap(arr, backend="auto"),
                                      compute_heightmap(arr, backend="luminance"))

    def test_backend_errors(self):
        with self.assertRaises(NotImplementedError):
            compute_heightmap(_solid(128), backend="depth_anything")
        with self.assertRaises(ValueError):
            compute_heightmap(_solid(128), backend="unknown_backend")


if __name__ == "__main__":
    unittest.main()
