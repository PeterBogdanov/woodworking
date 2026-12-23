# Release packages

**Status:** first run on 2026-12-22 for v4.5.0. The Windows package was built, installed and tested. The Linux package
was built, but its test failed because of a harmless file of fontconfig, so nothing was published. A trial run the same
day on the branch `release-test` built, installed and tested both packages. Publishing itself has not run yet. Before a
release tag, push the commit to `release-test` and wait until the run succeeds.

## What is in a package

| part | source |
|---|---|
| Python 3.12 | [python-build-standalone](https://github.com/astral-sh/python-build-standalone), runs from any directory |
| Python libraries | wheels from PyPI, `packaging/requirements.lock` |
| OpenSCAD 2026.11-RC1 | official build; on Linux the AppImage is unpacked, so FUSE is not needed |
| application | files of the repository from `boardcam/`, `ui/`, `locales/`, `shapes/`, `data/`, `jobs/` |
| launcher | `packaging/launcher.py`: starts the server on port 8080 or the next free one, opens the browser |

Why this way: the package holds the same files as a git checkout and runs them with an ordinary Python, so there is
nothing to adapt in the application. PyInstaller would need its own list of files and hidden imports, a container needs
Docker, and deb / rpm would need a package per distribution and root rights.

OpenSCAD is a release candidate because the last stable version, 2021.01, has neither Manifold nor `fontmetrics()`,
which boardcam uses. Replace it when 2026.11 is released. The library versions are those the project is developed with;
NumPy 1.26 is the reason for Python 3.12.

## Installing

### Linux

x86_64 with glibc 2.35 or newer: Ubuntu 22.04, Debian 12, Fedora 36 and later.

```bash
curl -fsSL https://github.com/PeterBogdanov/woodworking/releases/latest/download/install.sh | sh
```

No root rights. The application goes to `~/.local/share/boardcam`, the command to `~/.local/bin/boardcam`, and an entry
appears in the application menu. The script checks the SHA-256 of the package. It also starts OpenSCAD once: graphics and
font libraries (libGL, X11, fontconfig) come from the system, and if one is missing the script names it.

- Update: run the same command again.
- Uninstall: `~/.local/share/boardcam/uninstall.sh`.
- From a downloaded file: `sh install.sh --archive boardcam-linux-x86_64.tar.gz`, both files from the same release.

### Windows

Windows 10 or 11, 64-bit. Download and run
[boardcam-windows-x86_64-setup.exe](https://github.com/PeterBogdanov/woodworking/releases/latest/download/boardcam-windows-x86_64-setup.exe).
It installs for the current user, no administrator rights. The installer is not signed, so SmartScreen shows a warning:
"More info", then "Run anyway". Update: run the new installer. Uninstall: Windows settings, Apps.

### Running

boardcam runs in a terminal window; closing the window stops it. In a terminal, `boardcam doctor` and the other commands
of `python3 -m boardcam` work too (on Windows `boardcam.cmd` in the installation directory).

**A private repository:** these addresses answer 404 without a login. Then download the files in a browser where you are
logged in to GitHub; on Linux install with `--archive`.

## User data

An installed copy writes only to `~/boardcam-data` (Windows: `%USERPROFILE%\boardcam-data`). Updating and uninstalling
do not touch it.

| directory | contents |
|---|---|
| `jobs/`, `artwork/` | jobs and imported drawings, as in a git checkout |
| `out/` | runs: G-code, reports, previews, cache |
| `shapes/` | new shapes, and shipped shapes once they are opened in OpenSCAD from the interface |
| `data/` | edited library files: tools, materials, machine, clamps |

A file here takes precedence over the shipped one with the same name. An edited `tools.json` therefore no longer gets
changes from updates; delete it to return to the shipped one.

`BOARDCAM_DATA_DIR` sets another directory. A git checkout without this variable works in place as before.

## Making a release

1. Set `VERSION` in `boardcam/__init__.py` and commit.
2. Push the tag `v<VERSION>`. A tag that differs from `VERSION` stops the workflow.
3. `.github/workflows/release.yml` builds both packages, installs each and tests it, then publishes the release with
   `install.sh`, both packages and `SHA256SUMS`. If any step fails, nothing is published.

Trial run: Actions, release, Run workflow, or a push to the branch `release-test`. It builds and tests the same way and
publishes nothing; the packages are in the artifacts of the run. If the Linux test fails, the end of its log is shown as
an annotation of the run, readable without a login.

The test (`packaging/smoke.py`) starts the installed launcher and checks the main page, the bundled OpenSCAD, a preview
with text, a complete job, and that nothing was written to the installation directory. On Linux it runs in a clean Ubuntu
22.04 container without Python, together with an update and an uninstall.

## Updating the dependencies

- Python and OpenSCAD: `packaging/sources.json`. Take the SHA-256 from the page in `checksum_from`. Without a valid
  checksum the build stops.
- Python libraries: `packaging/requirements.lock`, hashes from PyPI. `tests/test_packaging.py` checks that it covers
  `requirements.txt`.

## Licences

`licenses/` in the package holds the GPL text of OpenSCAD and the address of the source code of exactly this version.
boardcam starts OpenSCAD as a separate program and does not change it.
