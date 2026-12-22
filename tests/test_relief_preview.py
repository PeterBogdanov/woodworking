import os, sys; sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))); import numpy as np; from boardcam.relief import preview

import base64
import struct
import urllib.parse
import urllib.request

try:
    import pytest
except Exception:  # pragma: no cover
    pytest = None


def _is_gray(pixel):
    return pixel[0] == pixel[1] and pixel[1] == pixel[2]


def test_grid_size_blank_and_max_side():
    rows, cols, px = preview.grid_size(200, 100, 0.5)
    assert (rows, cols) == (200, 400)
    assert np.isclose(px, 0.5)

    rows, cols, px = preview.grid_size(2000, 1000, 0.1, max_side=1200)
    assert np.isclose(px, 2000.0 / 1200.0)
    assert cols == 1200


def test_blank_heights_stock_and_relief_pixels():
    machined = np.full((10, 20), 3.0, dtype=np.float32)
    canvas, px = preview.blank_heights(
        machined, 20, 10, 10, 5, 100, 50, 20
    )
    assert canvas.shape == (50, 100)
    assert np.isclose(px, 1.0)
    assert np.isclose(canvas[10, 50], 20.0)
    assert np.isclose(canvas[42, 15], 3.0)

    oriented = np.full((10, 20), 2.0, dtype=np.float32)
    oriented[0, :] = 1.0
    canvas2, _ = preview.blank_heights(
        oriented, 20, 10, 10, 5, 100, 50, 20
    )
    assert np.isclose(canvas2[35, 15], 1.0)
    assert np.isclose(canvas2[44, 15], 2.0)


def test_hillshade_constant_and_ramp():
    const = np.full((12, 8), 4.0, dtype=np.float32)
    out = preview.hillshade(const)
    assert out.dtype == np.uint8
    assert out.shape == const.shape
    assert np.all(out == 200)

    ramp = np.tile(np.arange(10.0), (10, 1))
    out2 = preview.hillshade(ramp)
    assert out2.dtype == np.uint8
    assert out2.shape == (10, 10)


def test_render_without_zones_is_gray_rgb():
    canvas = np.tile(np.arange(30.0), (25, 1)).astype(np.float32)
    img = preview.render(canvas, 1.0, 25.0, None)
    assert img.shape == (25, 30, 3)
    assert img.dtype == np.uint8
    assert np.array_equal(img[:, :, 0], img[:, :, 1])
    assert np.array_equal(img[:, :, 0], img[:, :, 2])


def test_render_rect_zone_is_orange_and_far_is_gray():
    canvas = np.full((50, 50), 10.0, dtype=np.float32)
    zones = [{"kind": "rect", "x0": 0, "y0": 0, "x1": 10, "y1": 10, "z": 5}]
    img = preview.render(canvas, 1.0, 50.0, zones)

    p = img[44, 5]
    assert int(p[0]) > int(p[1]) > int(p[2])
    assert int(p[0]) >= 200

    far = img[5, 45]
    assert _is_gray(far)


def test_render_clearance_band_yellow_tint():
    canvas = np.full((50, 50), 10.0, dtype=np.float32)
    zones = [{"kind": "rect", "x0": 0, "y0": 0, "x1": 10, "y1": 10, "z": 5}]
    img = preview.render(canvas, 1.0, 50.0, zones, clearance=4.0)

    band = img[44, 12]
    assert int(band[0]) > int(band[2])
    assert not _is_gray(band)

    far = img[44, 20]
    assert _is_gray(far)


def test_machined_preview_draws_zone_outside_relief():
    machined = np.full((10, 20), 3.0, dtype=np.float32)
    zones = [{"kind": "rect", "x0": 80, "y0": 30, "x1": 95, "y1": 45, "z": 5}]
    img = preview.machined_preview(
        machined, 20, 10, 10, 5, 100, 50, 20, zones
    )
    assert img.shape == (50, 100, 3)

    p = img[12, 87]
    assert not _is_gray(p)


def _find_machined_png(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and (
                key == "machined_png" or key.endswith("machined_png")
            ):
                return value
        for value in obj.values():
            found = _find_machined_png(value)
            if found is not None:
                return found
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            found = _find_machined_png(value)
            if found is not None:
                return found
    return None


def _value_to_png_bytes(value, api):
    if isinstance(value, dict):
        for key in ("data", "png", "base64", "url", "href", "path"):
            if key in value:
                try:
                    raw = _value_to_png_bytes(value[key], api)
                except Exception:
                    raw = None
                if raw:
                    return raw
        return None

    if not isinstance(value, str):
        return None

    text = value.strip()
    if text.startswith("data:") and ";base64," in text:
        return base64.b64decode(text.split(",", 1)[1])

    if text.startswith("http://") or text.startswith("https://"):
        with urllib.request.urlopen(text, timeout=120) as resp:
            return resp.read()

    if text.startswith("/") or (
        text.endswith(".png") and " " not in text and len(text) < 1000
    ):
        url = urllib.parse.urljoin(api.base_url + "/", text.lstrip("/"))
        with urllib.request.urlopen(url, timeout=120) as resp:
            return resp.read()

    try:
        raw = base64.b64decode(text, validate=False)
    except Exception:
        raw = b""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return raw
    return None


def _png_dimensions(data):
    if not data or len(data) < 24:
        return None
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    if data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def _get_api_harness():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)

    for module_name in ("test_relief_keepout", "tests.test_relief_keepout"):
        try:
            module = __import__(module_name, fromlist=["TestReliefKeepoutApi"])
            api_cls = getattr(module, "TestReliefKeepoutApi")
            return type("_ReliefApiHarness", (api_cls,), {})
        except Exception:
            continue
    return None


def test_relief_api_machined_png_covers_whole_blank():
    harness_cls = _get_api_harness()
    if harness_cls is None:
        if pytest is not None:
            pytest.skip("test_relief_keepout API helpers unavailable")
        return

    harness_cls.setUpClass()
    try:
        api = harness_cls()
        body = api._base_body(
            blank_width=120,
            blank_height=100,
            offset_x=30,
            offset_y=20,
        )
        res = api.post("/api/relief", body)
        assert res.get("ok")
        value = _find_machined_png(res)
        assert value is not None, "machined_png missing from /api/relief response"
        data = _value_to_png_bytes(value, api)
    finally:
        harness_cls.tearDownClass()

    assert data is not None
    dims = _png_dimensions(data)
    assert dims is not None
    width, height = dims
    assert width > height
    assert abs(width / float(height) - 120.0 / 100.0) < 0.03
