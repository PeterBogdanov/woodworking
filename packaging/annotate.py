#!/usr/bin/env python3
"""Print the end of a log as an error annotation of GitHub Actions.

  annotate.py TITLE LOG

The log of a run can be read only after a login, its annotations are public.
"""

import sys

LINES = 40
CHARS = 3500        # a longer message is cut by GitHub at its end, where the reason is


def annotation(title, log):
    text = "\n".join(line.rstrip() for line in log.splitlines() if line.strip()).split("\n")[-LINES:]
    text = "\n".join(text)[-CHARS:]
    for char, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
        text = text.replace(char, code)
    return "::error title=%s::%s" % (title, text)


if __name__ == "__main__":
    with open(sys.argv[2], encoding="utf-8", errors="replace") as f:
        print(annotation(sys.argv[1], f.read()))
