import base64
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.server import make_handler


class TestRunSafetyGate(unittest.TestCase):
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

    def relief_body(self):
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
            "finish": {"tool": "skinny_jenny_116"},
        }

    def surface_body(self):
        return {
            "width": 100,
            "height": 80,
            "depth": 1,
            "step": 0.5,
            "overlap": 0.4,
        }

    def test_relief_normal_request_is_safe(self):
        res = self.post("/api/relief", self.relief_body())

        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("safe"))
        self.assertEqual(res.get("verdict"), "ok")

    def test_relief_forced_keepout_violation_is_unsafe(self):
        violation = [
            {
                "code": "relief.keepout",
                "params": {"id": "z1", "x": 1.0, "y": 1.0, "z": -1.0},
            }
        ]
        with patch("boardcam.relief.keepout.check", return_value=violation):
            res = self.post("/api/relief", self.relief_body())

        self.assertTrue(res.get("ok"))
        self.assertFalse(res.get("safe"))
        self.assertEqual(res.get("verdict"), "bad")
        self.assertTrue(res.get("errors"))

    def test_surface_normal_request_is_safe(self):
        res = self.post("/api/surface", self.surface_body())

        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("safe"))
        self.assertEqual(res.get("verdict"), "ok")

    def test_surface_forced_keepout_violation_is_unsafe(self):
        violation = [
            {
                "code": "relief.keepout",
                "params": {"id": "z1", "x": 1.0, "y": 1.0, "z": -1.0},
            }
        ]
        with patch("boardcam.relief.keepout.check", return_value=violation):
            res = self.post("/api/surface", self.surface_body())

        self.assertFalse(res.get("safe"))
        self.assertEqual(res.get("verdict"), "bad")


if __name__ == "__main__":
    unittest.main()
