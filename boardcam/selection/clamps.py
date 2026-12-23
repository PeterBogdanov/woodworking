# -*- coding: utf-8 -*-
"""State of every clamp for the clamp list of the page (POST /api/clamps).

There is no geometry here: the clamps are checked by rules.plan(), the same code that refuses a job. This module
only reads its result and decides what may be called free."""

from .messages import key
from . import rules

STATES = {"ok": "free", "bridge": "bridge", "over_part": "part", "over_profile": "edge"}
CLAMP_REFUSALS = {key(c) for c in ("KEEPOUT_OVER_PART", "KEEPOUT_OVER_PROFILE", "ENGRAVE_KEEPOUT")}


def check(design, lib, material=None, overrides=None, options=None, lang=None):
    """-> {"clamps": [{"id", "z", "state"}], "refusals": [...], "notes": [...]}.

    state: free | bridge (the profile leaves a bridge under it) | part (on the part) | edge (too close to the
    profile) | engrave (too close to an engraving) | unknown. Clamps keep the order of options.keepouts."""
    pl = rules.plan(design, lib, material, overrides, options, lang=lang, pocket_bits=False)
    return states(pl, (options or {}).get("keepouts") or [])


def states(pl, zones):
    """States of the clamps `zones` in the plan pl.

    Unknown is the answer whenever some check did not take place: the plan stopped before the clamps, the job is
    refused for another reason, or engravings were not placed because of another clamp. The reason is among the
    refusals."""
    others = [m for m in pl.refusals if m.code not in CLAMP_REFUSALS]
    complete = not others and len(pl.engravings) == len(pl.design.engravings)
    engraved = {m.params["id"] for m in pl.refusals if m.code == key("ENGRAVE_KEEPOUT")}
    found = {ko["id"]: ko for ko in pl.keepouts}
    out = []
    for i, zone in enumerate(zones):
        zid = zone.get("id") or "zone%d" % (i + 1)
        ko = found.get(zid)
        state = STATES.get(ko["status"], "unknown") if ko else "unknown"
        if zid in engraved and state in ("free", "bridge"):
            state = "engrave"
        elif state in ("free", "bridge") and not complete:
            state = "unknown"
        out.append({"id": zid, "z": float(zone.get("z") or 0.0), "state": state})
    unknown = any(c["state"] == "unknown" for c in out)
    refusals = (others[:1] if unknown else []) + [m for m in pl.refusals if m.code in CLAMP_REFUSALS]
    return {"clamps": out, "refusals": [m.to_dict() for m in refusals],
            "notes": [m.to_dict() for m in pl.notes if str(m.code).startswith("selection.note.keepout")]}
