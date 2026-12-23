# selection module (bit selection and feasibility)

rules.py: plan(design, lib, material, overrides, options, lang) -> Plan.
Roles: surface / rough / finish / profile / groove. For each — pick a bit from the library by type and role,
with a "reason" (reasons) or a "refusal" (refusals).

messages.py: stable refusal codes -> i18n keys selection.* (FINISH_FILLET, ROUGH_NONE, WALL_MIN, BLANK_FIT, PROFILE_NONE, GROOVE_TOOL, ...).

Overrides: job.tools = {role: id} — force a specific bit; if it's missing / lacks the role -> refusal.

Surfacing: if the blank is thicker than the part — flatten on/auto (needs a bit with the surface role) or off (plane by hand; the profile cuts the full thickness).

Profile: profile_mode auto -> full if the cutting length is enough, otherwise flip (two setups). need = max(thick, blank.thick) + profile_extra.

Checks: WALL_MIN (walls), FLOOR_MIN (floor), BLANK_FIT/FIELD (fits the blank/machine field),
FINISH/ROUGH_FITS (the bit fits), PROFILE_LOC (profile bit length).

clamps.py: check(design, lib, material, overrides, options, lang) -> {clamps: [{id, z, state}], refusals, notes} for the clamp list of the page.
It has no geometry of its own: it reads plan(..., pocket_bits=False), the same clamp check without choosing bits for pockets.
state: free, bridge, part, edge, engrave or unknown. "free" only when the whole check took place: any refusal not about clamps,
or engravings not yet placed, gives unknown. A clamp beside the blank has no state of its own: the plan does not tell it apart.
