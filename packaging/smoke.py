#!/usr/bin/env python3
"""Smoke test of an installed package.

  smoke.py DIRECTORY         test the installation in DIRECTORY
  smoke.py --setup SETUP     Windows: install SETUP silently into a temporary directory, then test it

Starts the installed launcher on a free port with an empty data directory and checks the main page, the bundled
OpenSCAD, a preview with text and a complete job. The installation directory must not change.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

START_TIMEOUT = 60      # s, the first start on a cold disk
REQUEST_TIMEOUT = 300   # s, a complete job
JOB = {"schema": 1, "name": "smoke", "shape": "tray"}
TEXT = [{"text": "boardcam", "size": 12, "depth": 1}]


class SmokeError(Exception):
    pass


def launcher(directory):
    """The command behind the menu entry: the script on Linux, python.exe with launcher.py on Windows."""
    if os.name == "nt":
        return [os.path.join(directory, "python", "python.exe"), "-I", "-X", "utf8", os.path.join(directory, "launcher.py")]
    return [os.path.join(directory, "boardcam")]


def listing(directory):
    return {os.path.relpath(os.path.join(d, f), directory) for d, _dirs, files in os.walk(directory) for f in files}


def unexpected(new):
    """New files without the .uuid marks: fontconfig before 2.14 puts one into every font directory it may write to.
    They are harmless and go away with the installation."""
    return sorted(p for p in new if not (p.startswith("openscad" + os.sep) and os.path.basename(p) == ".uuid"))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(base, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    try:
        with urllib.request.urlopen(base + path, data, timeout=REQUEST_TIMEOUT) as r:
            return r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise SmokeError("%s: HTTP %d: %s" % (path, e.code, e.read().decode("utf-8", "replace")[:2000]))


def wait_for_page(base, process):
    deadline = time.time() + START_TIMEOUT
    while time.time() < deadline:
        if process.poll() is not None:
            raise SmokeError("the launcher stopped with code %s" % process.returncode)
        try:
            return request(base, "/")
        except urllib.error.URLError:
            time.sleep(0.5)
    raise SmokeError("no answer in %d s" % START_TIMEOUT)


def expect(condition, message):
    if not condition:
        raise SmokeError(message)


def check_server(base, process, directory):
    page = wait_for_page(base, process)
    expect("<html" in page and "{{VERSION}}" not in page, "the main page is wrong: " + page[:200])
    print("main page: ok")

    doctor = json.loads(request(base, "/api/doctor"))
    scad = doctor["openscad"] or {}
    print("doctor: boardcam %s, OpenSCAD %s" % (doctor["version"], scad))
    expect(os.path.realpath(scad.get("path") or "").startswith(os.path.realpath(directory) + os.sep),
           "not the bundled OpenSCAD: %s" % scad)
    expect(scad.get("version") not in (None, "?") and scad.get("manifold"), "OpenSCAD does not start: %s" % scad)
    expect(not doctor["library_error"], "library: %s" % doctor["library_error"])

    query = urllib.parse.urlencode({"shape": "tray", "engrave": json.dumps(TEXT)})
    expect("<svg" in request(base, "/api/preview.svg?" + query), "the preview is not an SVG")
    print("preview with text: ok")

    result = json.loads(request(base, "/api/generate", JOB))
    expect(result.get("ok") and result.get("files"), "the job failed: %s" % json.dumps(result)[:4000])
    print("job: %s, %d files" % (result["verdict"], len(result["files"])))


def stop(process):
    process.terminate()
    process.wait(timeout=30)


def smoke(directory):
    before = listing(directory)
    with tempfile.TemporaryDirectory(prefix="boardcam smoke ") as data:
        env = dict(os.environ, BOARDCAM_DATA_DIR=data)
        for name in ("BOARDCAM_OPENSCAD", "BOARDCAM_JOBS_DIR"):
            env.pop(name, None)
        port = free_port()
        process = subprocess.Popen(launcher(directory) + ["--port", str(port), "--no-browser"], env=env)
        try:
            check_server("http://127.0.0.1:%d" % port, process, directory)
        finally:
            stop(process)
        expect(os.path.isdir(os.path.join(data, "out", JOB["name"])), "the run is not in the data directory")
    new = unexpected(listing(directory) - before)
    expect(not new, "files written to the installation directory: %s" % new[:20])
    print("smoke test passed")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("directory", nargs="?")
    ap.add_argument("--setup")
    args = ap.parse_args(argv)
    if bool(args.directory) == bool(args.setup):
        ap.error("either DIRECTORY or --setup")
    try:
        if args.setup:
            directory = os.path.join(tempfile.mkdtemp(prefix="boardcam-setup-"), "boardcam test")
            subprocess.run([os.path.abspath(args.setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                            "/TASKS=", "/DIR=" + directory], check=True)
            subprocess.run(["cmd", "/c", os.path.join(directory, "boardcam.cmd"), "doctor"], check=True)
        else:
            directory = os.path.abspath(args.directory)
        smoke(directory)
    except (SmokeError, OSError, subprocess.SubprocessError) as e:
        print("smoke.py: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
