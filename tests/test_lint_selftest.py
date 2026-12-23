# -*- coding: utf-8 -*-
"""The linter self-test runs before every generation; two generations may run at the same time."""

from concurrent.futures import ThreadPoolExecutor

from boardcam.design.model import Blank
from boardcam.verify import lint


def test_self_tests_do_not_disturb_each_other():
    blank = Blank(200.0, 150.0, 20.0)
    with ThreadPoolExecutor(8) as pool:
        for f in [pool.submit(lint.selftest, blank, 20.0, 1.2, 9.0) for _ in range(400)]:
            f.result()
