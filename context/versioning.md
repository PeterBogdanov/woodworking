# Version and build

VERSION = "4.3.0" is set in boardcam/__init__.py (line 13). This is the package root file:
it MUST NOT be ignored in git — `from . import VERSION` is imported in all modules.

Where VERSION is printed:
- post/redline.py — .nc header (`( boardcam v... )`)
- jobs/run.py — report (`PRODUCT PARAMETERS (boardcam v...)` in English, localized per language)
- jobs/jobsheet.py — job sheet
- server.py — banner on server start
- __main__.py — doctor / build / banner

Conventions: commit messages in English; one task = one commit; tests after an edit.
Repository: git, branch main. Token accounting and runtime artifacts — in out/ (.gitignore).

Shown version (`full_version()`): `4.3.0` on the release tag `v4.3.0`, `4.3.0+abc1234` for a commit after it,
`4.3.0+abc1234.dirty` with uncommitted changes.
