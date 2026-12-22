# -*- coding: utf-8 -*-
"""Material texts follow the language and fall back to the base field."""

import json
import os

from boardcam.library.store import localized, validate_material

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_localized_picks_language_and_falls_back():
    rec = {"title": "клён", "title_en": "maple", "notes": "заметка", "notes_en": ""}
    assert localized(rec, "title", "en") == "maple"
    assert localized(rec, "title") == "maple"
    assert localized(rec, "title", "ru") == "клён"
    assert localized(rec, "notes", "en") == "заметка"
    assert localized(rec, "hint", "en") is None


def test_shipped_materials_have_english_texts():
    with open(os.path.join(ROOT, "data", "materials.json"), encoding="utf-8") as f:
        materials = json.load(f)
    assert materials
    for rec in materials:
        assert validate_material(rec) == []
        for field in ("title", "notes", "hint"):
            text = rec.get(field + "_en")
            assert text and text.isascii(), "%s: %s_en" % (rec["id"], field)
