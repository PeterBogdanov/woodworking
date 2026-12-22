// =============================================================================
//  Flat Christmas-tree figurine cut from a board
// =============================================================================
//  Profile only, no pockets. The tree is symmetric about X = 0, built with Y
//  from 0 at the trunk bottom and translated by [0,-height/2] so the bounding
//  box is centered on the origin. Convex tips are rounded with tip_r, concave
//  corners with notch_r (larger than the profile tool radius 3.175).
//  Boardcam contract follows leaf.scad.
// =============================================================================

/* [Blank] */
// Заготовка по X, мм
blank_x = 170;         // [100:5:600]
// Заготовка по Y, мм
blank_y = 230;         // [100:5:800]
// Толщина заготовки, мм
blank_thick = 18;      // [6:1:40]

/* [Tree] */
// Total height including star and trunk, mm
height = 200;          // [80:2:700]
// Width of the bottom tier, mm
width = 140;           // [50:2:500]
// Thickness of the figurine, mm
thick = 18;            // [6:1:40]
// Number of tiers
tiers = 4;             // [2:1:7]
// Width of the trunk, mm
trunk_w = 30;          // [10:1:120]
// Height of the trunk (0 = no trunk), mm
trunk_h = 20;          // [0:1:100]
// Show star on top
star = true;
// Outer radius of the 5-point star, mm
star_r = 20;           // [8:1:80]
// Rounding of convex tips, mm
tip_r = 2;             // [1:0.5:10]
// Rounding of concave corners, mm (must be larger than profile tool radius 3.175)
notch_r = 4;           // [3.5:0.5:15]

/* [Hidden] */
export = "";
seg_2d = 0.5;
seg_3d = 2.0;

// ---------------------------------------------------------------- geometry ---

// Tier half-widths shrink geometrically, so every tier steps out clearly
// over the slope of the tier below it.
tier_ratio = 0.78;
function tier_half_width(i) = width / 2 * pow(tier_ratio, i);

function fn_for(r, seg) = max(16, ceil(2 * PI * r / seg));

// Raw union of tiers, trunk and star, centered on the origin.
module raw_region() {
    y0 = trunk_h;
    y1 = star ? height - star_r : height;
    crown = y1 - y0;
    step = crown / (tiers + 1);

    translate([0, -height/2])
    union() {
        // Tiers
        for (i = [0 : tiers-1]) {
            yb = y0 + i * step;
            ya = y0 + (i + 2) * step;
            hw = tier_half_width(i);
            polygon([[-hw, yb], [hw, yb], [0, ya]]);
        }

        // Trunk (if any)
        if (trunk_h > 0) {
            translate([-trunk_w/2, 0])
                square([trunk_w, trunk_h + step * 0.5]);
        }

        // Star (if enabled)
        if (star) {
            translate([0, y1]) {
                pts = [for (j = [0:9])
                    (j % 2 == 0 ? star_r : 0.42 * star_r) *
                    [cos(90 + j * 36), sin(90 + j * 36)]
                ];
                polygon(pts);
            }
        }
    }
}

module outline_region(seg) {
    offset(r = -notch_r, $fn = fn_for(notch_r, seg)) offset(delta = notch_r)      // concave corners
        offset(r = tip_r, $fn = fn_for(tip_r, seg)) offset(delta = -tip_r)        // convex tips
            raw_region();
}

module model() {
    $fa = 2;
    translate([0, 0, -thick])
        linear_extrude(thick)
            outline_region(seg_3d);
}

// ------------------------------------------------------------- contract boardcam ---

function top_tier_half_width() = tier_half_width(tiers - 1);

function messages() = concat(
    (width + 20 > blank_x || height + 20 > blank_y)
        ? [["error", "BLANK_SMALL", str("tree ", width, " x ", height, " does not fit blank ", blank_x, " x ", blank_y, " with 10 mm margins")]] : [],
    (thick > blank_thick)
        ? [["error", "THICK_BLANK", str("thick ", thick, " exceeds blank thickness ", blank_thick)]] : [],
    (top_tier_half_width() < notch_r + tip_r + 2)
        ? [["error", "TOP_TIER_NARROW", str("top tier half-width ", top_tier_half_width(), " is too narrow to survive rounding (notch_r + tip_r + 2 = ", notch_r + tip_r + 2, ")")]] : [],
    (trunk_h > 0 && trunk_w < 2 * notch_r + 4)
        ? [["error", "TRUNK_NARROW", str("trunk width ", trunk_w, " is too narrow for rounding (2*notch_r + 4 = ", 2 * notch_r + 4, ")")]] : [],
    (height > 8 * thick)
        ? [["warning", "TIPPY", str("the figurine stands on an edge only ", thick, " mm deep and tips over easily")]] : []
);

function has_error() = len([for (m = messages()) if (m[0] == "error") m]) > 0;

echo(boardcam_design = [
    ["schema", 1], ["shape", "tree"], ["variant", "figurine"], ["units", "mm"],
    ["blank", [blank_x, blank_y, blank_thick]], ["origin", "corner"],
    ["thick", thick],
    ["outline", ["svg", "outline"]],
    ["features", []],
    ["derived", [["size", height], ["width", width]]],
    ["messages", messages()]
]);

if (!has_error()) {
    if (export == "") {
        model();
    } else if (export == "outline") {
        outline_region(seg_2d);
    }
}
