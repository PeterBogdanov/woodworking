import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from boardcam.jobs import dirs
from boardcam.library import store
from boardcam.server import make_handler


def write_job(directory, name, **extra):
    os.makedirs(directory, exist_ok=True)
    job = {
        "schema": 1,
        "name": name,
        "shape": "tray",
        "options": {},
    }
    job.update(extra)
    path = os.path.join(directory, name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(job, f)
    return path


def write_tool_ref_job(directory, name, tool_id="T1"):
    os.makedirs(directory, exist_ok=True)
    job = {
        "schema": 1,
        "name": name,
        "shape": "tray",
        "tools": {"rough": tool_id},
        "options": {},
    }
    path = os.path.join(directory, name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(job, f)
    return path


class TestJobDirs(unittest.TestCase):
    def test_01_user_jobs_dir(self):
        self.assertEqual(
            dirs.user_jobs_dir({"BOARDCAM_JOBS_DIR": "/x/y"}),
            "/x/y",
        )

        default_dir = dirs.user_jobs_dir({})
        self.assertTrue(os.path.isabs(default_dir))
        self.assertTrue(
            default_dir.endswith(os.path.join("boardcam-data", "jobs"))
        )

        expanded = dirs.user_jobs_dir({"BOARDCAM_JOBS_DIR": "~/some-jobs"})
        self.assertEqual(
            expanded,
            os.path.abspath(
                os.path.join(os.path.expanduser("~"), "some-jobs")
            ),
        )

    def test_02_list_merges_examples_and_user_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            examples = os.path.join(td, "examples")
            user = os.path.join(td, "user")

            write_job(examples, "a")
            write_job(examples, "b")
            write_job(user, "b", notes="mine")
            write_job(user, "c")

            jd = dirs.JobDirs(examples, user)
            jobs = jd.list()

            self.assertEqual([j["name"] for j in jobs], ["a", "b", "c"])
            self.assertEqual(
                [j["source"] for j in jobs],
                ["example", "user", "user"],
            )

            b = [j for j in jobs if j["name"] == "b"][0]
            self.assertEqual(b.get("notes"), "mine")

    def test_03_find_and_source_prefer_user(self):
        with tempfile.TemporaryDirectory() as td:
            examples = os.path.join(td, "examples")
            user = os.path.join(td, "user")

            user_path = write_job(user, "same")
            write_job(examples, "same")
            example_path = write_job(examples, "exonly")

            jd = dirs.JobDirs(examples, user)

            self.assertEqual(jd.find("same"), user_path)
            self.assertEqual(jd.source("same"), "user")

            self.assertEqual(jd.find("exonly"), example_path)
            self.assertEqual(jd.source("exonly"), "example")

            self.assertIsNone(jd.find("missing"))
            self.assertIsNone(jd.source("missing"))

            for bad in ("../etc", "a/b", "", "..", "x\\y"):
                self.assertIsNone(jd.find(bad))
                self.assertIsNone(jd.source(bad))

    def test_04_save_writes_only_to_user_dir(self):
        with tempfile.TemporaryDirectory() as td:
            examples = os.path.join(td, "examples")
            user = os.path.join(td, "missing", "user")

            write_job(examples, "ex1")
            before = sorted(os.listdir(examples))

            jd = dirs.JobDirs(examples, user)
            job = {
                "schema": 1,
                "name": "saved",
                "shape": "tray",
                "options": {},
            }
            jd.save(job)

            user_path = os.path.join(user, "saved.json")
            self.assertTrue(os.path.isfile(user_path))
            self.assertFalse(
                os.path.exists(os.path.join(examples, "saved.json"))
            )
            self.assertEqual(sorted(os.listdir(examples)), before)

            with open(user_path, encoding="utf-8") as f:
                loaded = json.load(f)
            self.assertEqual(loaded.get("name"), "saved")

    def test_05_delete_user_and_readonly_example(self):
        with tempfile.TemporaryDirectory() as td:
            examples = os.path.join(td, "examples")
            user = os.path.join(td, "user")

            write_job(user, "u")
            write_job(examples, "ex1")
            write_job(examples, "shared")
            write_job(user, "shared")

            jd = dirs.JobDirs(examples, user)

            self.assertTrue(jd.delete("u"))
            self.assertFalse(os.path.exists(os.path.join(user, "u.json")))

            with self.assertRaises(dirs.ExampleReadOnly) as cm:
                jd.delete("ex1")
            self.assertEqual(cm.exception.code, "errors.job.example_readonly")
            self.assertTrue(
                os.path.isfile(os.path.join(examples, "ex1.json"))
            )

            self.assertFalse(jd.delete("missing"))

            self.assertTrue(
                os.path.isfile(os.path.join(user, "shared.json"))
            )
            self.assertTrue(jd.delete("shared"))
            self.assertFalse(
                os.path.exists(os.path.join(user, "shared.json"))
            )
            self.assertTrue(
                os.path.isfile(os.path.join(examples, "shared.json"))
            )

    def test_06_references_in_jobs_list_and_single_dir(self):
        with tempfile.TemporaryDirectory() as td:
            d1 = os.path.join(td, "d1")
            d2 = os.path.join(td, "d2")

            write_tool_ref_job(d1, "ref1")
            write_tool_ref_job(d2, "ref2")

            names = store.references_in_jobs([d1, d2], "tools", "T1")
            normalized = sorted(os.path.splitext(n)[0] for n in names)
            self.assertEqual(normalized, ["ref1", "ref2"])

            single = store.references_in_jobs(d1, "tools", "T1")
            single_normalized = [os.path.splitext(n)[0] for n in single]
            self.assertEqual(single_normalized, ["ref1"])


class TestJobsApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_root = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..")
        )

        cls.root_tmp = tempfile.TemporaryDirectory()
        cls.root = cls.root_tmp.name
        os.symlink(
            os.path.join(cls.repo_root, "data"),
            os.path.join(cls.root, "data"),
        )
        os.symlink(
            os.path.join(cls.repo_root, "ui"),
            os.path.join(cls.root, "ui"),
        )

        cls.examples_dir = os.path.join(cls.root, "jobs")
        write_job(cls.examples_dir, "ex1")

        cls.user_tmp = tempfile.TemporaryDirectory()
        cls.user_dir = cls.user_tmp.name

        cls.server = urllib.request  # placeholder overwritten below
        import http.server

        cls.server = http.server.HTTPServer(
            ("127.0.0.1", 0),
            make_handler(cls.root, user_jobs_dir=cls.user_dir),
        )
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            daemon=True,
        )
        cls.thread.start()

        host, port = cls.server.server_address
        cls.base_url = "http://%s:%d" % (host, port)

    @classmethod
    def tearDownClass(cls):
        server = getattr(cls, "server", None)
        if server is not None and hasattr(server, "shutdown"):
            server.shutdown()
            server.server_close()
        thread = getattr(cls, "thread", None)
        if thread is not None:
            thread.join(timeout=5)
        root_tmp = getattr(cls, "root_tmp", None)
        if root_tmp is not None:
            root_tmp.cleanup()
        user_tmp = getattr(cls, "user_tmp", None)
        if user_tmp is not None:
            user_tmp.cleanup()

    def request(self, method, path, body=None):
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        url = urllib.parse.urljoin(self.base_url + "/", path)
        req = urllib.request.Request(
            url,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_07_api_list_contains_example(self):
        status, body = self.request("GET", "/api/jobs")
        self.assertEqual(status, 200)

        jobs = json.loads(body)
        by_name = {j["name"]: j for j in jobs}
        self.assertIn("ex1", by_name)
        self.assertEqual(by_name["ex1"]["source"], "example")

    def test_08_api_post_creates_user_job(self):
        job = {
            "schema": 1,
            "name": "u1",
            "shape": "tray",
            "options": {},
        }

        status, body = self.request("POST", "/api/jobs", job)
        self.assertEqual(status, 200)
        res = json.loads(body)
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("name"), "u1")

        self.assertTrue(
            os.path.isfile(os.path.join(self.user_dir, "u1.json"))
        )
        self.assertFalse(
            os.path.exists(os.path.join(self.examples_dir, "u1.json"))
        )

        status, body = self.request("GET", "/api/jobs")
        self.assertEqual(status, 200)
        jobs = json.loads(body)
        by_name = {j["name"]: j for j in jobs}
        self.assertIn("u1", by_name)
        self.assertEqual(by_name["u1"]["source"], "user")

        status, body = self.request("GET", "/api/jobs/u1")
        self.assertEqual(status, 200)
        fetched = json.loads(body)
        self.assertEqual(fetched.get("name"), "u1")

    def test_09_api_delete_example_user_and_missing(self):
        job = {
            "schema": 1,
            "name": "u1",
            "shape": "tray",
            "options": {},
        }
        status, _ = self.request("POST", "/api/jobs", job)
        self.assertEqual(status, 200)

        status, _ = self.request("DELETE", "/api/jobs/ex1")
        self.assertEqual(status, 403)
        self.assertTrue(
            os.path.isfile(os.path.join(self.examples_dir, "ex1.json"))
        )

        status, body = self.request("DELETE", "/api/jobs/u1")
        self.assertEqual(status, 200)
        res = json.loads(body)
        self.assertTrue(res.get("ok"))
        self.assertFalse(
            os.path.exists(os.path.join(self.user_dir, "u1.json"))
        )

        status, _ = self.request("DELETE", "/api/jobs/nope")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
