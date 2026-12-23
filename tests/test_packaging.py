# -*- coding: utf-8 -*-
"""Release packages: the parts of packaging/ that work without downloads."""

import http.server
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import threading
import zipfile

import pytest

from boardcam.server import make_handler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGING = os.path.join(ROOT, "packaging")


def load(name):
    spec = importlib.util.spec_from_file_location("release_" + name, os.path.join(PACKAGING, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load("build")
launcher = load("launcher")
smoke = load("smoke")


# ------------------------------------------------------------------ downloads ---

@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_sources_are_pinned(platform):
    sources = build.load_sources(platform)
    assert set(sources) == {"python", "openscad"}
    assert re.fullmatch(r"20\d\d\.\d\d(-RC\d+)?", build.openscad_version(sources["openscad"]["url"]))
    assert "latest" not in json.dumps(sources)


@pytest.mark.parametrize("sha256", ["", None, "abc", "A" * 64])
def test_source_without_a_checksum_is_refused(tmp_path, sha256):
    p = tmp_path / "sources.json"
    entry = {"url": "https://example.org/x.zip", "sha256": sha256, "checksum_from": "https://example.org/sums"}
    p.write_text(json.dumps({"linux": {"python": entry}}), encoding="utf-8")
    with pytest.raises(build.BuildError, match="https://example.org/sums"):
        build.load_sources("linux", str(p))


def test_download_checks_the_checksum(tmp_path):
    origin, target = tmp_path / "file.bin", tmp_path / "target"
    origin.write_bytes(b"data")
    target.mkdir()
    src = {"url": origin.as_uri(), "sha256": build.sha256_of(str(origin))}
    assert open(build.download(src, str(target)), "rb").read() == b"data"
    with pytest.raises(build.BuildError, match="expected " + "0" * 64):
        build.download(dict(src, sha256="0" * 64), str(target))
    assert list(target.iterdir()) == []


def test_lock_covers_the_requirements():
    requirements = pytest.importorskip("packaging.requirements")
    with open(os.path.join(PACKAGING, "requirements.lock"), encoding="utf-8") as f:
        text = f.read()
    locked = dict(re.findall(r"^([a-z0-9-]+)==([^ ]+)", text, re.M))
    with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
        wanted = [requirements.Requirement(x) for x in f.read().splitlines() if x.strip() and not x.startswith("#")]
    for r in wanted:
        assert r.specifier.contains(locked[r.name]), r
    assert len(re.findall(r"--hash=sha256:[0-9a-f]{64}\b", text)) == text.count("--hash") >= 2 * len(wanted) - 1


# ------------------------------------------------------------------ package contents ---

def test_application_files():
    files = build.app_files()
    assert {f.split("/")[0] for f in files} == set(build.APP_DIRS)
    assert {"boardcam/server.py", "ui/index.html", "data/tools.json", "shapes/tray.scad"} <= set(files)


def test_openscad_is_found_anywhere_in_the_zip(tmp_path):
    p = tmp_path / "openscad.zip"
    with zipfile.ZipFile(str(p), "w") as z:
        for name in ("openscad.com", "openscad.exe", "share/fonts/a.ttf"):
            z.writestr("OpenSCAD-1/" + name, name)
    build.unpack_openscad_zip(str(p), str(tmp_path / "openscad"), str(tmp_path))
    assert (tmp_path / "openscad" / "openscad.com").is_file()
    assert (tmp_path / "openscad" / "share" / "fonts" / "a.ttf").is_file()


def test_render_refuses_an_unknown_mark(tmp_path):
    p = tmp_path / "template"
    p.write_text("a @ONE@ user@example.org\n", encoding="utf-8")
    assert build.render(str(p), {"ONE": "1"}, newline="\r\n") == "a 1 user@example.org\r\n"
    with pytest.raises(build.BuildError, match="@ONE@"):
        build.render(str(p), {})


def test_licenses_name_the_source_of_the_same_version(tmp_path):
    url = build.load_sources("linux")["openscad"]["url"]
    build.add_licenses(str(tmp_path), url)
    text = (tmp_path / "licenses" / "README.txt").read_text(encoding="utf-8")
    version = build.openscad_version(url)
    assert "OpenSCAD %s " % version in text and "openscad-%s.src.tar.gz" % version in text
    assert "GNU GENERAL PUBLIC LICENSE" in (tmp_path / "licenses" / "OpenSCAD-COPYING.txt").read_text(encoding="utf-8")


def test_tag_must_match_the_version(monkeypatch):
    monkeypatch.setattr(build.boardcam, "VERSION", "9.8.7")
    monkeypatch.setattr(build.boardcam, "_describe", lambda: "v9.8.7-0-gabc1234")
    assert build.main(["check-tag", "v9.8.7"]) == 0
    assert build.main(["check-tag", "v9.8.6"]) == 1
    monkeypatch.setattr(build.boardcam, "_describe", lambda: "v9.8.7-1-gabc1234")
    assert build.main(["check-tag", "v9.8.7"]) == 1


# ------------------------------------------------------------------ launcher ---

def test_launcher_keeps_the_settings_of_the_user():
    env = {}
    launcher.set_defaults(env)
    assert env["BOARDCAM_DATA_DIR"] == os.path.join("~", "boardcam-data")
    assert env["BOARDCAM_OPENSCAD"].startswith(PACKAGING)
    own = {"BOARDCAM_DATA_DIR": "/d", "BOARDCAM_OPENSCAD": "/o"}
    launcher.set_defaults(own)
    assert own == {"BOARDCAM_DATA_DIR": "/d", "BOARDCAM_OPENSCAD": "/o"}


def test_launcher_skips_ports_of_other_programs():
    state = {8080: "other", 8081: "boardcam"}
    assert launcher.choose_port(8080, state.get) == (8081, True)
    assert launcher.choose_port(8082, state.get) == (8082, False)
    with pytest.raises(SystemExit):
        launcher.choose_port(8080, lambda port: "other")


@pytest.mark.parametrize("handler, who", [(make_handler(ROOT), "boardcam"),
                                          (http.server.BaseHTTPRequestHandler, "other")])
def test_launcher_recognizes_a_running_server(handler, who):
    httpd = http.server.HTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_port
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert launcher.who_listens(port) == who
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert launcher.who_listens(port) is None


# ------------------------------------------------------------------ install.sh ---

@pytest.fixture
def linux(tmp_path):
    """A home directory, a small package and a command that runs install.sh as on Linux x86_64."""
    stage = tmp_path / "stage"
    (stage / "openscad").mkdir(parents=True)
    (stage / "launcher.py").write_text("one\n", encoding="utf-8")
    build.write(str(stage / "boardcam"), "#!/bin/sh\necho started\n", executable=True)
    build.write(str(stage / "openscad" / "AppRun"), "#!/bin/sh\necho OpenSCAD version 1\n", executable=True)
    build.write(str(stage / "uninstall.sh"), build.render(os.path.join("linux", "uninstall.sh"), {}), executable=True)
    archive, script = tmp_path / build.ARCHIVE, tmp_path / "install.sh"
    home, tools = tmp_path / "home dir", tmp_path / "tools"
    home.mkdir()
    tools.mkdir()
    build.write(str(tools / "uname"), '#!/bin/sh\n[ "$1" = -s ] && echo Linux || echo x86_64\n', executable=True)
    env = {"HOME": str(home), "PATH": "%s:%s" % (tools, os.environ["PATH"])}

    class Linux:
        installed = home / ".local" / "share" / "boardcam"
        link = home / ".local" / "bin" / "boardcam"
        desktop = home / ".local" / "share" / "applications" / "boardcam.desktop"

        def pack(self, text="one\n"):
            (stage / "launcher.py").write_text(text, encoding="utf-8")
            build.pack_tar(str(stage), str(archive))
            build.write(str(script), build.installer_script(str(archive), "owner/name"))

        def run(self, *args):
            return subprocess.run(["sh", str(script)] + list(args), env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True)

        def install(self):
            return self.run("--archive", str(archive))
    linux = Linux()
    linux.archive, linux.home = archive, home
    linux.pack()
    return linux


def test_install_update_uninstall(linux):
    r = linux.install()
    assert r.returncode == 0, r.stdout
    assert subprocess.check_output([str(linux.link)]) == b"started\n"
    assert 'Exec="%s/boardcam"' % linux.installed in linux.desktop.read_text(encoding="utf-8")
    assert str(linux.link) in r.stdout          # ~/.local/bin is not in PATH, so the full path is shown

    (linux.installed / "left-from-old-version").write_text("", encoding="utf-8")
    (linux.home / "boardcam-data").mkdir()
    linux.pack("two\n")
    assert linux.install().returncode == 0
    assert (linux.installed / "launcher.py").read_text(encoding="utf-8") == "two\n"
    assert not (linux.installed / "left-from-old-version").exists()
    share = linux.installed.parent
    assert sorted(p.name for p in share.iterdir()) == ["applications", "boardcam"]

    r = linux.run("--uninstall")
    assert r.returncode == 0, r.stdout
    assert [p.name for p in share.iterdir()] == ["applications"]
    assert not linux.desktop.exists() and not os.path.lexists(str(linux.link))
    assert (linux.home / "boardcam-data").is_dir()


def test_install_refuses_a_damaged_archive(linux):
    assert linux.install().returncode == 0
    linux.archive.write_bytes(b"damaged")
    r = linux.install()
    assert r.returncode == 1 and "wrong SHA-256" in r.stdout
    assert (linux.installed / "launcher.py").is_file()


def test_install_does_not_replace_a_foreign_directory(linux):
    linux.installed.mkdir(parents=True)
    (linux.installed / "notes.txt").write_text("mine", encoding="utf-8")
    assert linux.install().returncode == 1
    assert (linux.installed / "notes.txt").is_file()


def test_package_files_belong_to_root(linux):
    with tarfile.open(str(linux.archive)) as t:
        assert {(m.uid, m.gid, m.uname, m.gname) for m in t.getmembers()} == {(0, 0, "", "")}
        assert t.getmember("boardcam/uninstall.sh").mode & 0o111


@pytest.mark.parametrize("name", ["boardcam", "install.sh", "uninstall.sh", "test_install.sh"])
def test_shell_syntax(name):
    subprocess.run(["sh", "-n", os.path.join(PACKAGING, "linux", name)], check=True)


# ------------------------------------------------------------------ workflow ---

def test_workflow():
    yaml = pytest.importorskip("yaml")
    with open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    jobs = doc["jobs"]
    assert doc["permissions"] == {"contents": "read"}
    assert [n for n, j in jobs.items() if "permissions" in j] == ["publish"]
    assert jobs["publish"]["needs"] == ["linux", "windows"]
    for step in (s for j in jobs.values() for s in j["steps"]):
        assert re.fullmatch(r"actions/[a-z-]+@v\d+", step["uses"]) if "uses" in step else step["run"]
    # a trial run comes from a branch, only a pushed tag publishes
    assert doc[True]["push"] == {"tags": ["v*"], "branches": ["release-test"]}       # YAML reads the key "on" as True
    assert jobs["publish"]["if"] == "github.ref_type == 'tag' && github.event_name == 'push'"
    # behind a pipe the failure of the test must still stop the job
    test = [s for s in jobs["linux"]["steps"] if "test_install.sh" in s.get("run", "")]
    assert [s["shell"] for s in test] == ["bash"]
    for script in re.findall(r"packaging/[\w/]+\.\w+", json.dumps(jobs)):
        assert os.path.isfile(os.path.join(ROOT, script)), script


def test_annotation_shows_the_end_of_the_log(tmp_path):
    log = tmp_path / "test.log"
    log.write_text("".join("line %d\n" % i for i in range(100)) + "\n100% wrong\r\nlast\n", encoding="utf-8")
    out = subprocess.check_output([sys.executable, os.path.join(PACKAGING, "annotate.py"), "Linux package", str(log)]).decode()
    assert out.startswith("::error title=Linux package::line 62%0A") and out.endswith("%0Aline 99%0A100%25 wrong%0Alast\n")
    assert out.count("\n") == 1                              # the command must stay on one line
    log.write_text("x" * 9000 + "\nreason", encoding="utf-8")
    out = subprocess.check_output([sys.executable, os.path.join(PACKAGING, "annotate.py"), "t", str(log)]).decode()
    assert len(out) < 3600 and out.endswith("reason\n")


def test_smoke_allows_only_font_marks():
    fonts = os.path.join("openscad", "usr", "share", "openscad", "fonts", ".uuid")
    other = [os.path.join("app", ".uuid"), os.path.join("app", "x.pyc"), os.path.join("openscad", "cache")]
    assert smoke.unexpected({fonts}) == []
    assert smoke.unexpected({fonts, *other}) == sorted(other)
