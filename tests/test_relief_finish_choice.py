import base64
import http.server
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.relief.toolpath import (
    generate_finish,
    normalize_raster_angle,
    rank_finish_tools,
)
from boardcam.server import make_handler


class TestReliefFinishChoiceUnit(unittest.TestCase):
    def test_rank_finish_tools(self):
        tools = [
            {"name": "flat6", "type": "flat", "dia": 6.0},
            {"name": "ball3", "type": "ball", "dia": 3.0},
            {"name": "ball1a", "type": "ball", "dia": 1.0},
            {"name": "ball_none", "type": "ball", "dia": None},
            {"name": "ball2_upper", "type": "BALL", "dia": 2.0},
            {"name": "flat_bad", "type": "flat", "dia": "x"},
            {"name": "ball1b", "type": "ball", "dia": 1.0},
            {"name": "flat2", "type": "flat", "dia": 2.0},
            {"name": "ball_bad", "type": "ball", "dia": "oops"},
            {"name": "ball_missing", "type": "ball"},
        ]
        before = list(tools)

        result = rank_finish_tools(tools)

        expected = [
            "ball1a",
            "ball1b",
            "ball2_upper",
            "ball3",
            "ball_none",
            "ball_bad",
            "ball_missing",
            "flat2",
            "flat6",
            "flat_bad",
        ]
        self.assertIsNot(result, tools)
        self.assertEqual([t["name"] for t in result], expected)
        self.assertEqual(tools, before)

    def test_normalize_raster_angle(self):
        self.assertEqual(normalize_raster_angle(0), 0)
        self.assertEqual(normalize_raster_angle(90), 90)
        self.assertEqual(normalize_raster_angle("90"), 90)
        self.assertEqual(normalize_raster_angle(90.0), 90)

        with self.assertRaises(ValueError):
            normalize_raster_angle(45)
        with self.assertRaises(ValueError):
            normalize_raster_angle("x")

    def _cut_xy_points(self, gcode):
        points = []
        for line in gcode.L:
            s = line.strip()
            if not re.match(r"^G0?1(?![0-9.])", s):
                continue
            xm = re.search(r"X([-+]?(?:\d+(?:\.\d*)?|\.\d+))", s)
            ym = re.search(r"Y([-+]?(?:\d+(?:\.\d*)?|\.\d+))", s)
            if xm and ym:
                points.append((float(xm.group(1)), float(ym.group(1))))
        return points

    def _row_groups(self, points, key_index):
        groups = []
        for point in points:
            key = point[key_index]
            if not groups or abs(groups[-1][0] - key) > 1e-6:
                groups.append([key, []])
            groups[-1][1].append(point[1 - key_index])
        return groups

    def test_generate_finish_raster_directions(self):
        heights = np.full((20, 30), 20.0, dtype=np.float32)
        finish = {
            "dia": 2,
            "type": "ball",
            "stepover": 5,
            "feed": 1000,
            "plunge": 300,
        }
        machine = {"z_safe": 5}

        g0 = generate_finish(heights, 30, 20, 20, finish, machine, raster_angle=0)
        g90 = generate_finish(heights, 30, 20, 20, finish, machine, raster_angle=90)

        points0 = self._cut_xy_points(g0)
        self.assertTrue(points0)
        groups0 = self._row_groups(points0, 1)
        self.assertGreaterEqual(len(groups0), 2)
        for _, xs in groups0:
            self.assertGreater(len(set(round(x, 6) for x in xs)), 1)

        points90 = self._cut_xy_points(g90)
        self.assertTrue(points90)
        groups90 = self._row_groups(points90, 0)
        self.assertGreaterEqual(len(groups90), 2)
        for _, ys in groups90:
            self.assertGreater(len(set(round(y, 6) for y in ys)), 1)

        xs90 = sorted(set(round(x, 6) for x, _ in points90))
        self.assertEqual(xs90, [0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0])
        self.assertTrue(any("raster angle 90 deg" in line for line in g90.L))


class TestReliefFinishChoiceApi(unittest.TestCase):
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

    def get(self, path):
        url = urllib.parse.urljoin(self.base_url + "/", path)
        with urllib.request.urlopen(url, timeout=120) as resp:
            return resp.read().decode("utf-8")

    def _relief_body(self):
        fixture = os.path.join(os.path.dirname(__file__), "fixtures", "sketch.jpg")
        with open(fixture, "rb") as f:
            image_b64 = base64.b64encode(f.read()).decode("ascii")

        return {
            "image": "data:image/jpeg;base64," + image_b64,
            "width": 60,
            "height": 60,
            "max_depth": 2,
            "stock_thickness": 20,
            "rough": {"tool": "jenny_spiral_14"},
        }

    def test_finish_omitted_defaults_to_ball(self):
        res = self.post("/api/relief", self._relief_body())
        self.assertTrue(res.get("ok"))
        self.assertEqual(res["summary"]["finish_dia"], 1.59)

        codes = [w.get("code") for w in res.get("warnings", [])]
        self.assertNotIn("relief.finish_not_ball", codes)

    def test_flat_finish_warns_not_ball(self):
        body = self._relief_body()
        body["finish"] = {"tool": "jenny_125dj"}

        res = self.post("/api/relief", body)
        self.assertTrue(res.get("ok"))

        codes = [w.get("code") for w in res.get("warnings", [])]
        self.assertIn("relief.finish_not_ball", codes)

    def test_raster_angle_summary(self):
        body = self._relief_body()
        body["raster_angle"] = 90
        res90 = self.post("/api/relief", body)
        self.assertTrue(res90.get("ok"))
        self.assertEqual(res90["summary"]["raster_angle"], 90)

        res_default = self.post("/api/relief", self._relief_body())
        self.assertTrue(res_default.get("ok"))
        self.assertEqual(res_default["summary"]["raster_angle"], 0)

    def test_raster_angle_invalid_gives_400(self):
        body = self._relief_body()
        body["raster_angle"] = 45

        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.post("/api/relief", body)
        self.assertEqual(cm.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
