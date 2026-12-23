#!/usr/bin/env python3
"""Build a release package. Runs on the target system, normally in .github/workflows/release.yml.

  build.py linux --repository OWNER/NAME [--out dist]   boardcam-linux-x86_64.tar.gz and its install.sh
  build.py windows [--out dist]                         boardcam-windows-x86_64-setup.exe (needs Inno Setup)
  build.py check-tag v4.4.0                             fail unless the tag matches boardcam.VERSION

A package = CPython + Python libraries + OpenSCAD + the application files + a launcher. Everything downloaded is
pinned with its SHA-256 in sources.json and requirements.lock. See docs/release.md.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import boardcam                                                     # noqa: E402

APP_DIRS = ("boardcam", "ui", "locales", "shapes", "data", "jobs")
ARCHIVE = "boardcam-linux-x86_64.tar.gz"
SETUP = "boardcam-windows-x86_64-setup.exe"
IMPORTS = "import babel, cv2, numpy, PIL.Image, shapely.geometry"
ISCC = r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
SHA256 = re.compile(r"[0-9a-f]{64}")


class BuildError(Exception):
    pass


# ------------------------------------------------------------------ downloads ---

def load_sources(platform, path=os.path.join(HERE, "sources.json")):
    """-> {"python": {url, sha256}, "openscad": {...}}; an entry without a valid checksum is an error."""
    with open(path, encoding="utf-8") as f:
        sources = json.load(f)[platform]
    for name, src in sources.items():
        if not SHA256.fullmatch(src.get("sha256") or ""):
            raise BuildError("%s/%s: no SHA-256 in sources.json, take it from %s"
                             % (platform, name, src.get("checksum_from") or "the official download page"))
        if not src["url"].startswith("https://"):
            raise BuildError("%s/%s: not an https address: %s" % (platform, name, src["url"]))
    return sources


def openscad_version(url):
    return re.search(r"/openscad-([^/]+)/", url).group(1)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(src, directory):
    """Download src["url"] and check it; a file with a wrong checksum is deleted."""
    path = os.path.join(directory, src["url"].rsplit("/", 1)[1])
    print("download", src["url"], flush=True)
    with urllib.request.urlopen(src["url"], timeout=60) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)
    got = sha256_of(path)
    if got != src["sha256"]:
        os.remove(path)
        raise BuildError("%s: SHA-256 is %s, expected %s" % (src["url"], got, src["sha256"]))
    return path


# ------------------------------------------------------------------ package contents ---

def unpack_python(archive, stage):
    """The archive holds one directory, python/."""
    with tarfile.open(archive) as t:
        t.extractall(stage)
    return python_exe(stage)


def python_exe(stage):
    names = ("python", "python.exe") if os.name == "nt" else ("python", "bin", "python3")
    return os.path.join(stage, *names)


def unpack_appimage(appimage, target, work):
    """The contents of the AppImage run without FUSE, the AppImage itself does not."""
    os.chmod(appimage, os.stat(appimage).st_mode | stat.S_IXUSR)
    subprocess.run([appimage, "--appimage-extract"], cwd=work, check=True, stdout=subprocess.DEVNULL)
    shutil.move(os.path.join(work, "squashfs-root"), target)


def unpack_openscad_zip(archive, target, work):
    unpacked = os.path.join(work, "openscad-zip")
    with zipfile.ZipFile(archive) as z:
        z.extractall(unpacked)
    for d, _dirs, files in os.walk(unpacked):
        if "openscad.com" in files and "openscad.exe" in files:
            shutil.move(d, target)
            return
    raise BuildError("%s: no openscad.com and openscad.exe inside" % archive)


def install_libraries(python):
    subprocess.run([python, "-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-deps", "--no-compile",
                    "--only-binary=:all:", "--require-hashes", "-r", os.path.join(HERE, "requirements.lock")], check=True)
    subprocess.run([python, "-I", "-c", IMPORTS], check=True)


def app_files():
    """Files of the application known to git, relative to the project root."""
    out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--"] + list(APP_DIRS), check=True, stdout=subprocess.PIPE)
    return [p for p in out.stdout.decode("utf-8").split("\0") if p]


def copy_app(target):
    for rel in app_files():
        dst = os.path.join(target, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(ROOT, *rel.split("/")), dst)
    with open(os.path.join(target, "BUILD_ID"), "w", encoding="utf-8") as f:
        f.write(boardcam.build_id() + "\n")


def precompile(python, stage):
    """Bytecode makes the first start faster. It is optional: the standard library has test files that do not compile."""
    lib = os.path.dirname(os.path.dirname(subprocess.run(
        [python, "-I", "-c", "import json; print(json.__file__)"], check=True, stdout=subprocess.PIPE
    ).stdout.decode("utf-8").strip()))
    subprocess.run([python, "-I", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash",
                    "-x", r"[\\/](tests?|idlelib|lib2to3)[\\/]", os.path.join(stage, "app"), lib])


def render(template, values, newline="\n"):
    """Replace @NAME@ marks; a mark without a value is an error."""
    with open(os.path.join(HERE, template), encoding="utf-8") as f:
        text = f.read()

    def value(m):
        if m.group(1) not in values:
            raise BuildError("%s: no value for %s" % (template, m.group(0)))
        return values[m.group(1)]
    return re.sub(r"@([A-Z][A-Z0-9_]*)@", value, text).replace("\n", newline)


def write(path, text, executable=False):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.chmod(path, 0o755 if executable else 0o644)


def add_licenses(stage, url):
    version = openscad_version(url)
    target = os.path.join(stage, "licenses")
    os.makedirs(target)
    shutil.copyfile(os.path.join(HERE, "licenses", "OpenSCAD-COPYING.txt"), os.path.join(target, "OpenSCAD-COPYING.txt"))
    write(os.path.join(target, "README.txt"), render(os.path.join("licenses", "README.txt"), {
        "OPENSCAD_VERSION": version,
        "OPENSCAD_SOURCE": "%s/openscad-%s.src.tar.gz" % (url.rsplit("/", 1)[0], version)}))


def stage_package(platform, work):
    """-> directory with the complete application."""
    sources = load_sources(platform)
    stage = os.path.join(work, "boardcam")
    os.makedirs(stage)
    python = unpack_python(download(sources["python"], work), stage)
    install_libraries(python)
    openscad = download(sources["openscad"], work)
    unpack = unpack_openscad_zip if platform == "windows" else unpack_appimage
    unpack(openscad, os.path.join(stage, "openscad"), work)
    copy_app(os.path.join(stage, "app"))
    shutil.copyfile(os.path.join(HERE, "launcher.py"), os.path.join(stage, "launcher.py"))
    add_licenses(stage, sources["openscad"]["url"])
    precompile(python, stage)
    return stage


# ------------------------------------------------------------------ packages ---

def pack_tar(stage, path):
    def owner(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        return info
    with tarfile.open(path, "w:gz", compresslevel=6) as t:
        t.add(stage, arcname="boardcam", filter=owner)


def installer_script(archive, repository):
    """install.sh bound to this archive: its release, name and SHA-256."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise BuildError("not OWNER/NAME: %r" % repository)
    return render(os.path.join("linux", "install.sh"), {
        "VERSION": boardcam.full_version(), "TAG": "v" + boardcam.VERSION, "REPOSITORY": repository,
        "ARCHIVE": os.path.basename(archive), "SHA256": sha256_of(archive)})


def build_linux(out, repository):
    with tempfile.TemporaryDirectory(prefix="boardcam-build-") as work:
        stage = stage_package("linux", work)
        for name in ("boardcam", "uninstall.sh"):
            write(os.path.join(stage, name), render(os.path.join("linux", name), {}), executable=True)
        archive = os.path.join(out, ARCHIVE)
        pack_tar(stage, archive)
    write(os.path.join(out, "install.sh"), installer_script(archive, repository), executable=True)


def build_windows(out):
    iscc = shutil.which("iscc") or ISCC
    if not os.path.isfile(iscc):
        raise BuildError("Inno Setup 6 is not installed: %s" % iscc)
    with tempfile.TemporaryDirectory(prefix="boardcam-build-") as work:
        stage = stage_package("windows", work)
        write(os.path.join(stage, "boardcam.cmd"), render(os.path.join("windows", "boardcam.cmd"), {}, newline="\r\n"))
        subprocess.run([iscc, "/Q", "/DAppVersion=" + boardcam.full_version(), "/DStage=" + stage, "/O" + out,
                        os.path.join(HERE, "windows", "boardcam.iss")], check=True)
    if not os.path.isfile(os.path.join(out, SETUP)):
        raise BuildError("Inno Setup did not write %s" % SETUP)


def check_tag(tag):
    if tag != "v" + boardcam.VERSION:
        raise BuildError("tag %s does not match boardcam.VERSION %s" % (tag, boardcam.VERSION))
    if boardcam.build_id():
        raise BuildError("the checkout is not tag %s: %s" % (tag, boardcam.full_version()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    linux = sub.add_parser("linux")
    linux.add_argument("--repository", required=True, help="OWNER/NAME on GitHub, for the download address in install.sh")
    windows = sub.add_parser("windows")
    for p in (linux, windows):
        p.add_argument("--out", default="dist")
    sub.add_parser("check-tag").add_argument("tag")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "check-tag":
            check_tag(args.tag)
            return 0
        wanted = "win32" if args.cmd == "windows" else "linux"
        if sys.platform != wanted:
            raise BuildError("the %s package is built on %s only" % (args.cmd, args.cmd))
        out = os.path.abspath(args.out)
        os.makedirs(out, exist_ok=True)
        if args.cmd == "linux":
            build_linux(out, args.repository)
        else:
            build_windows(out)
        for name in sorted(os.listdir(out)):
            print("%10.1f MB  %s" % (os.path.getsize(os.path.join(out, name)) / 1e6, name))
    except (BuildError, OSError, subprocess.CalledProcessError) as e:
        print("build.py: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
