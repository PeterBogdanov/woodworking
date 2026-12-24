# -*- coding: utf-8 -*-
"""A photo leaves the computer without the place where it was taken."""

import base64
import io
import json
from unittest import mock

import pytest
from PIL import Image

from boardcam import photo, sketch


def _phone_photo(fmt="JPEG"):
    """40 x 20, left half red, with GPS, camera model and 'rotate 90 clockwise'."""
    img = Image.new("RGB", (40, 20), "blue")
    img.paste("red", (0, 0, 20, 20))
    exif = Image.Exif()
    exif[0x0110] = "SECRETPHONE"
    exif[0x0112] = 6
    exif.get_ifd(0x8825).update({1: "N", 2: (43.0, 39.0, 12.0), 3: "W", 4: (79.0, 22.0, 48.0)})
    buf = io.BytesIO()
    extra = {"comment": b"SECRETPLACE"} if fmt == "JPEG" else {}
    img.save(buf, format=fmt, exif=exif, **extra)
    data = buf.getvalue()
    assert dict(Image.open(io.BytesIO(data)).getexif().get_ifd(0x8825))      # the sample does carry GPS
    return data


def _assert_clean(data):
    img = Image.open(io.BytesIO(data))
    assert not dict(img.getexif()) and not dict(img.getexif().get_ifd(0x8825))
    assert b"Exif" not in data and b"SECRET" not in data


@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
def test_metadata_is_gone_and_the_photo_is_upright(fmt):
    out = photo.strip_metadata(_phone_photo(fmt))
    _assert_clean(out)
    img = Image.open(io.BytesIO(out))
    assert img.size == (20, 40)
    r, _, b = img.getpixel((10, 5))
    assert r > 200 and b < 60                                                 # the left half is on top now


def test_sketch_is_sent_without_metadata():
    sent = []

    def fake(req, timeout=None):
        sent.append(json.loads(req.data))
        return io.BytesIO(b'{"choices": [{"message": {"content": "ok"}}]}')

    url = "data:image/jpeg;base64," + base64.b64encode(_phone_photo()).decode()
    with mock.patch("urllib.request.urlopen", fake):
        assert sketch.call_vision(url, "", None, {"deepseek": "sk-test"}) == "ok"
    out = sent[0]["messages"][0]["content"][0]["image_url"]["url"]
    _assert_clean(base64.b64decode(out.split(",", 1)[1]))


def test_unreadable_picture_is_not_sent():
    with mock.patch("urllib.request.urlopen", side_effect=AssertionError("sent")):
        with pytest.raises(RuntimeError):
            sketch.call_vision("aGVsbG8=", "", None, {"deepseek": "sk-test"})


def test_trace_reads_the_photo_without_metadata(tmp_path):
    pytest.importorskip("cv2")
    from boardcam import trace
    p = tmp_path / "phone.png"
    p.write_bytes(_phone_photo("PNG"))
    mime, b64 = trace._read_image_b64(str(p))
    assert mime == "image/jpeg"
    _assert_clean(base64.b64decode(b64))
