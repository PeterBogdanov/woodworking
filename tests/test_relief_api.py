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

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.server import make_handler


class TestReliefApi(unittest.TestCase):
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

    def test_relief_programs_use_masso_post(self):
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

        res = self.post("/api/relief", body)
        self.assertTrue(res.get("ok"))

        rough_nc = self.get(res["download"]["rough_nc"])
        finish_nc = self.get(res["download"]["finish_nc"])

        for program in (rough_nc, finish_nc):
            self.assertEqual(program.count("( MSG: "), 1)
            self.assertIn("G4 P3.0", program)
            lines = [line.strip() for line in program.splitlines() if line.strip()]
            self.assertGreaterEqual(len(lines), 2)
            self.assertEqual(lines[-2:], ["M05", "M30"])
            self.assertNotIn("UNVERIFIED", program)
            self.assertIn("whole blank", program)
            self.assertNotIn("part centered", program)

        rough_rpm = res["summary"]["rough_rpm"]
        finish_rpm = res["summary"]["finish_rpm"]

        self.assertIn("S%d M03" % rough_rpm, rough_nc)
        self.assertIn("S%d M03" % finish_rpm, finish_nc)
        self.assertNotEqual(rough_rpm, finish_rpm)

        self.assertGreater(
            res["summary"]["finish_dial"],
            res["summary"]["rough_dial"],
        )


if __name__ == "__main__":
    unittest.main()
