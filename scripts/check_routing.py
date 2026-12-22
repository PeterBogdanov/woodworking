#!/usr/bin/env python3
"""Routing gate — commit-msg hook and standalone check (see AGENT.md).

Blocks:
  * a commit message without the `Model:` trailer;
  * a documentation-only commit not signed by lead alone, unless
    out/usage.jsonl holds a dispatcher.py record made after the previous commit.

Usage:
    python3 scripts/check_routing.py [--msg COMMIT_MSG_FILE] [--files a b ...]
    git config core.hooksPath .githooks

Bypass: `git commit --no-verify` or SKIP_ROUTING_CHECK=1.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
USAGE_LOG = os.path.join(ROOT, "out", "usage.jsonl")
MODEL_RE = re.compile(r"^\s*Model:[ \t]*(\S.*)$", re.MULTILINE)
LEAD_RE = re.compile(r"\b(lead|claude)\b", re.IGNORECASE)
DELEGATED_RE = re.compile(r"qwen|ollama|deepseek", re.IGNORECASE)
BYPASS_ENV = "SKIP_ROUTING_CHECK"


def _git(*args):
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, text=True)


def staged_files():
    r = _git("diff", "--cached", "--name-only")
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]


def is_docs(path):
    return path.endswith(".md") or path.startswith("docs/") or path.startswith("context/")


def last_commit_time():
    r = _git("log", "-1", "--format=%cI")
    s = r.stdout.strip()
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s)
    except ValueError:
        return None


def usage_has_record(path, since):
    """True if out/usage.jsonl has a dispatcher record after `since`."""
    if not os.path.exists(path):
        return False
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                ts = datetime.datetime.fromisoformat(rec["ts"])
            except (ValueError, KeyError, TypeError):
                continue
            if since is None or ts > since:
                return True
    return False


def signed_by_lead(message):
    """True if the `Model:` trailers name lead (or a Claude model) and no delegated model."""
    models = " ".join(MODEL_RE.findall(message or ""))
    return bool(LEAD_RE.search(models)) and not DELEGATED_RE.search(models)


def check(message, files, since=None, usage_log=USAGE_LOG):
    """Return a list of problems; an empty list means the commit is allowed."""
    problems = []
    if not MODEL_RE.search(message or ""):
        problems.append("commit message has no `Model:` trailer — add `Model: <model>` naming the model that did the work")
    if (files and all(is_docs(p) for p in files) and not signed_by_lead(message)
            and not usage_has_record(usage_log, since)):
        problems.append("docs-only commit and no dispatcher.py record in out/usage.jsonl since the previous commit — "
                        "route the task through dispatcher.py, or sign it `Model: lead` if lead wrote it")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Routing gate (commit-msg hook)")
    parser.add_argument("--msg", default=None, help="commit message file (default: .git/COMMIT_EDITMSG)")
    parser.add_argument("--files", nargs="*", default=None, help="override the staged file list (manual checks/tests)")
    args = parser.parse_args(argv)

    if os.environ.get(BYPASS_ENV):
        return 0

    if args.msg:
        msg_path = args.msg
    else:
        r = _git("rev-parse", "--absolute-git-dir")
        msg_path = os.path.join(r.stdout.strip() or os.path.join(ROOT, ".git"), "COMMIT_EDITMSG")
    try:
        with open(msg_path, encoding="utf-8") as f:
            message = f.read()
    except OSError:
        message = ""

    files = args.files if args.files is not None else staged_files()
    problems = check(message, files, since=last_commit_time())
    if problems:
        print("ROUTING GATE: commit blocked", file=sys.stderr)
        for p in problems:
            print(" - " + p, file=sys.stderr)
        print(" (bypass deliberately: git commit --no-verify, or SKIP_ROUTING_CHECK=1)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
