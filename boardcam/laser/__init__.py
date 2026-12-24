# -*- coding: utf-8 -*-
"""Diode laser: cutting, lines, filling and a test grid. A laser file never contains router operations.

library.py   data/laser.json: the module, its modes, presets with a source
toolpath.py  geometry -> beam moves
program.py   beam moves -> text for the RTS-2 in PWM mode
lint.py      check of the finished text; any error blocks the file
preview.py   picture
plan.py      request of the API -> program, picture, report, run
"""
