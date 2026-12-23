# -*- coding: utf-8 -*-
"""Jobs may be named in any language: files, addresses, runs. Shapes keep Latin names, they are OpenSCAD files."""

import json
import os
import shutil
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from http.server import HTTPServer

import pytest

from boardcam import paths
from boardcam.jobs import jobfile, sheet
from boardcam.server import make_handler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "Ёлочная_звезда-й"
JOB = {"schema": 1, "name": NAME, "shape": "tray", "material": "walnut", "options": {}}


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_VAR, str(tmp_path / "data"))
    return tmp_path


@pytest.fixture
def call(data):
    httpd = HTTPServer(("127.0.0.1", 0), make_handler(ROOT, str(data / "jobs")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def request(method, path, body=None):
        """-> (status, bytes)."""
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (httpd.server_port, path), method=method,
                                     data=None if body is None else json.dumps(body).encode("utf-8"))
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    yield request
    httpd.shutdown()
    httpd.server_close()


def test_save_open_and_delete(call, data):
    assert call("POST", "/api/jobs", JOB)[0] == 200
    assert (data / "jobs" / (NAME + ".json")).is_file()
    assert NAME in [j["name"] for j in json.loads(call("GET", "/api/jobs")[1])]
    status, body = call("GET", "/api/jobs/" + urllib.parse.quote(NAME))
    assert status == 200 and json.loads(body)["name"] == NAME
    assert call("GET", "/api/thumb.svg?job=" + urllib.parse.quote(NAME))[0] == 200
    # the same letters written with separate accents are the same name
    apart = unicodedata.normalize("NFD", NAME)
    assert apart != NAME and call("DELETE", "/api/jobs/" + urllib.parse.quote(apart))[0] == 200
    assert call("GET", "/api/jobs/" + urllib.parse.quote(NAME))[0] == 404


def test_run_is_listed_opened_and_deleted(call):
    run = os.path.join(paths.out_dir(ROOT), NAME, "20260102-030405")
    os.makedirs(os.path.join(run, "nc"))
    with open(os.path.join(run, "design.json"), "w", encoding="utf-8") as f:
        json.dump({"verdict": "ok", "ok": True, "files": []}, f)
    with open(os.path.join(run, "nc", "01.nc"), "w", encoding="utf-8") as f:
        f.write("G0 Z9\n")
    listed = json.loads(call("GET", "/api/runs")[1])
    assert [r["job"] for r in listed] == [NAME]
    assert call("GET", "/api/runs/%s/20260102-030405" % urllib.parse.quote(NAME))[0] == 200
    assert call("GET", urllib.parse.quote(listed[0]["url"]) + "nc/01.nc") == (200, b"G0 Z9\n")
    done = json.loads(call("POST", "/api/runs/delete", {"runs": [{"job": NAME, "stamp": "20260102-030405"}]})[1])
    assert done["failed"] == [] and not os.path.exists(os.path.dirname(run))


@pytest.mark.parametrize("part", ["..", "%2e%2e", "%2E%2E%2Fjobs", "..%2F..%2Fdata%2Fmachine", "a%5Cb", "a%0A", "a%00", "%0A", "a%20b"])
def test_address_does_not_leave_its_directory(call, data, part):
    (data / "secret.json").write_text(json.dumps(JOB), encoding="utf-8")
    assert call("GET", "/api/jobs/" + part)[0] == 404
    assert call("GET", "/runs/%s/x/design.json" % part)[0] == 404
    assert call("DELETE", "/api/jobs/" + part)[0] == 404


@pytest.mark.parametrize("name", ["", "a b", "a/b", "../a", "a\\b", "a\n", "a:b", "a?", "a" * 65])
def test_bad_names(name):
    assert jobfile.job_name(name) is None


def test_shape_keeps_a_latin_name():
    with pytest.raises(jobfile.JobError):
        jobfile.validate_job(dict(JOB, shape="поднос"))


def test_sheet_name():
    body = {"name": unicodedata.normalize("NFD", NAME), "parts": []}
    with pytest.raises(sheet.SheetError) as e:         # the name is good, there are no parts
        sheet.validate(body)
    assert e.value.code == "errors.sheet.empty"
