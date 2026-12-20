import base64
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief import keepout, toolpath
from boardcam.server import make_handler


def _heights():
    rng = np.random.default_rng(1)
    return (rng.random((40, 50)) * 8 + 12).astype(np.float32)


WIDTH = 100
HEIGHT = 80
STOCK = 20
ROUGH = {
    "dia": 6.0,
    "stepdown": 1.0,
    "allowance": 0.5,
    "stepover": 3,
    "feed": 1000,
    "plunge": 300,
}
FINISH = {
    "dia": 3.0,
    "type": "ball",
    "stepover": 1,
    "feed": 1000,
    "plunge": 300,
}


def test_distance_rect_inside_and_outside():
    zone = {"kind": "rect", "x0": 0, "y0": 0, "x1": 10, "y1": 10}
    assert float(keepout.distance(zone, 5, 5)) == 0.0
    assert abs(float(keepout.distance(zone, 13, 14)) - 5.0) < 1e-9


def test_distance_circle():
    zone = {"kind": "circle", "cx": 50, "cy": 50, "r": 5}
    assert abs(float(keepout.distance(zone, 50, 60)) - 5.0) < 1e-9


def test_distance_polygon():
    zone = {"kind": "polygon", "points": [[100, 0], [120, 0], [110, 20]]}
    assert float(keepout.distance(zone, 110, 5)) == 0.0
    assert abs(float(keepout.distance(zone, 110, -3)) - 3.0) < 1e-9


def test_blocked():
    zones = [{"kind": "rect", "x0": 0, "y0": 0, "x1": 10, "y1": 10}]
    res = keepout.blocked(
        zones,
        np.array([12.0, 14.0]),
        np.array([5.0, 5.0]),
        3.0,
    )
    np.testing.assert_array_equal(res, [True, False])

    empty = keepout.blocked(
        [],
        np.array([1.0, 2.0]),
        np.array([3.0, 4.0]),
        3.0,
    )
    np.testing.assert_array_equal(empty, [False, False])


def test_normalize_defaults():
    zones = keepout.normalize([{"x0": 0, "y0": 0, "x1": 10, "y1": 10}])
    assert len(zones) == 1
    zone = zones[0]
    assert zone["kind"] == "rect"
    assert zone["z"] == 0.0
    assert zone["id"] == "zone1"


def test_max_height():
    assert keepout.max_height([]) == 0.0
    assert keepout.max_height([{"z": 5}, {"z": 12}]) == 12.0


def test_check_violations():
    zone = {
        "id": "zone1",
        "kind": "rect",
        "x0": 0,
        "y0": 0,
        "x1": 10,
        "y1": 10,
        "z": 15,
    }
    move = (20, 5, -1, -5, 5, -1)

    errors = keepout.check([move], [zone], 3.0)
    assert len(errors) == 1
    assert errors[0]["code"] == "relief.keepout"
    assert errors[0]["params"]["id"] == "zone1"

    safe_move = (20, 5, 20, -5, 5, 20)
    assert keepout.check([safe_move], [zone], 3.0) == []

    errors = keepout.check([move, move], [zone], 3.0)
    assert len(errors) == 1


def test_toolpath_keepouts_none_equals_empty():
    heights = _heights()
    machine = {"z_safe": 9.0}

    g_none = toolpath.generate_rough(
        heights, WIDTH, HEIGHT, STOCK, ROUGH, machine,
        ox=0.0, oy=0.0, keepouts=None,
    )
    g_empty = toolpath.generate_rough(
        heights, WIDTH, HEIGHT, STOCK, ROUGH, machine,
        ox=0.0, oy=0.0, keepouts=[],
    )
    assert g_none.L == g_empty.L

    g_none = toolpath.generate_finish(
        heights, WIDTH, HEIGHT, STOCK, FINISH, machine,
        ox=0.0, oy=0.0, keepouts=None,
    )
    g_empty = toolpath.generate_finish(
        heights, WIDTH, HEIGHT, STOCK, FINISH, machine,
        ox=0.0, oy=0.0, keepouts=[],
    )
    assert g_none.L == g_empty.L


def test_toolpath_offset_shifts_moves():
    heights = _heights()
    machine = {"z_safe": 9.0}

    g_off = toolpath.generate(
        heights, WIDTH, HEIGHT, STOCK, ROUGH, FINISH, machine,
        ox=10.0, oy=5.0,
    )
    g_base = toolpath.generate(
        heights, WIDTH, HEIGHT, STOCK, ROUGH, FINISH, machine,
        ox=0.0, oy=0.0,
    )

    for mv in g_off.moves[2:]:
        x, y = mv[3], mv[4]
        if abs(x) < 1e-12 and abs(y) < 1e-12:
            continue
        assert 10.0 - 1e-6 <= x <= 110.0 + 1e-6, (mv, x, y)
        assert 5.0 - 1e-6 <= y <= 85.0 + 1e-6, (mv, x, y)

    max_off = max(mv[3] for mv in g_off.moves if mv[6])
    max_base = max(mv[3] for mv in g_base.moves if mv[6])
    assert abs(max_off - (max_base + 10.0)) < 1e-6


def test_toolpath_keepouts_are_respected():
    heights = _heights()
    machine = {"z_safe": 17.0}
    zones = [{
        "id": "z1",
        "kind": "rect",
        "x0": 40.0,
        "y0": 20.0,
        "x1": 60.0,
        "y1": 40.0,
        "z": 15.0,
    }]

    g_rough = toolpath.generate_rough(
        heights, WIDTH, HEIGHT, STOCK, ROUGH, machine,
        ox=10.0, oy=5.0, keepouts=zones,
    )
    g_finish = toolpath.generate_finish(
        heights, WIDTH, HEIGHT, STOCK, FINISH, machine,
        ox=10.0, oy=5.0, keepouts=zones,
    )

    assert keepout.check(g_rough.moves, zones, ROUGH["dia"] / 2.0) == []
    assert keepout.check(g_finish.moves, zones, FINISH["dia"] / 2.0) == []

    finish_cutting = [mv for mv in g_finish.moves if mv[6]]
    assert finish_cutting

    for g, dia in ((g_rough, ROUGH["dia"]), (g_finish, FINISH["dia"])):
        radius = dia / 2.0
        for mv in g.moves:
            if not mv[6]:
                continue
            d = float(keepout.distance(zones[0], mv[3], mv[4]))
            assert d >= radius - 1e-6, (mv, d, radius)


def test_finish_with_keepouts_has_more_retracts():
    heights = _heights()
    machine = {"z_safe": 17.0}
    zones = [{
        "id": "z1",
        "kind": "rect",
        "x0": 40.0,
        "y0": 20.0,
        "x1": 60.0,
        "y1": 40.0,
        "z": 15.0,
    }]

    g_with = toolpath.generate_finish(
        heights, WIDTH, HEIGHT, STOCK, FINISH, machine,
        ox=10.0, oy=5.0, keepouts=zones,
    )
    g_without = toolpath.generate_finish(
        heights, WIDTH, HEIGHT, STOCK, FINISH, machine,
        ox=10.0, oy=5.0, keepouts=None,
    )

    def count_retracts(g):
        return sum(
            1 for mv in g.moves
            if abs(mv[5] - 17.0) < 1e-9 and not mv[6]
        )

    assert count_retracts(g_with) > count_retracts(g_without)


class TestReliefKeepoutApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.root = cls.tmpdir.name

        os.symlink(os.path.join(cls.repo_root, "data"), os.path.join(cls.root, "data"))
        os.symlink(os.path.join(cls.repo_root, "ui"), os.path.join(cls.root, "ui"))

        cls.server = http.server.HTTPServer(("127.0.0.1", 0), make_handler(cls.root))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        host, port = cls.server.server_address
        cls.base_url = "http://%s:%d" % (host, port)

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "server", None) is not None:
            cls.server.shutdown()
            cls.server.server_close()
        if getattr(cls, "thread", None) is not None:
            cls.thread.join(timeout=5)
        if getattr(cls, "tmpdir", None) is not None:
            cls.tmpdir.cleanup()

    def post(self, path, body):
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            urllib.parse.urljoin(self.base_url + "/", path),
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def post_error(self, path, body):
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            urllib.parse.urljoin(self.base_url + "/", path),
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=120)
        exc = cm.exception
        raw = exc.read()
        exc.close()
        payload = json.loads(raw.decode("utf-8"))
        return exc.code, payload

    def get(self, path):
        url = urllib.parse.urljoin(self.base_url + "/", path)
        with urllib.request.urlopen(url, timeout=120) as resp:
            return resp.read().decode("utf-8")

    def _base_body(self, **overrides):
        fixture = os.path.join(os.path.dirname(__file__), "fixtures", "sketch.jpg")
        with open(fixture, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("ascii")

        body = {
            "image": "data:image/jpeg;base64," + image_b64,
            "width": 60,
            "height": 60,
            "max_depth": 2,
            "stock_thickness": 20,
            "rough": {"tool": "jenny_spiral_14"},
            "finish": {"tool": "skinny_jenny_116"},
        }
        body.update(overrides)
        return body

    def test_relief_keepout_raises_z_safe_and_warns(self):
        body = self._base_body(
            blank_width=120,
            blank_height=100,
            offset_x=30,
            offset_y=20,
            keepouts=[{
                "id": "c1",
                "kind": "rect",
                "x0": 0,
                "y0": 0,
                "x1": 25,
                "y1": 100,
                "z": 30,
            }],
        )

        res = self.post("/api/relief", body)
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("errors", []), [])

        summary = res["summary"]
        self.assertEqual(summary["blank_width"], 120)
        self.assertEqual(summary["offset_x"], 30)
        self.assertEqual(summary["keepouts"], 1)

        warnings = []
        for source in (res.get("warnings"), summary.get("warnings")):
            if isinstance(source, list):
                warnings.extend(source)
        codes = [w.get("code") for w in warnings if isinstance(w, dict)]
        self.assertIn("relief.keepout_z", codes)

        rough_nc = self.get(res["download"]["rough_nc"])
        self.assertIn("Z32", rough_nc)

    def test_relief_outside_blank_is_rejected(self):
        body = self._base_body(
            blank_width=120,
            blank_height=100,
            offset_x=70,
            offset_y=20,
        )

        code, payload = self.post_error("/api/relief", body)
        self.assertEqual(code, 400)
        if "code" in payload:
            self.assertEqual(payload["code"], "errors.relief.outside_blank")

    def test_invalid_keepout_is_rejected(self):
        body = self._base_body(
            blank_width=120,
            blank_height=100,
            offset_x=0,
            offset_y=0,
            keepouts=[{
                "id": "bad",
                "kind": "rect",
                "x0": 10,
                "y0": 0,
                "x1": 10,
                "y1": 20,
                "z": 5,
            }],
        )

        code, _ = self.post_error("/api/relief", body)
        self.assertEqual(code, 400)

    def test_relief_without_blank_settings_uses_width_as_blank(self):
        body = self._base_body(width=60, height=60)
        res = self.post("/api/relief", body)
        self.assertTrue(res.get("ok"))
        self.assertEqual(res["summary"]["blank_width"], 60)


if __name__ == "__main__":
    unittest.main()
