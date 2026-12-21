import pytest
from types import SimpleNamespace
from boardcam.preview.topview import topview_svg


def test_no_keepouts_output_unchanged():
    blank = SimpleNamespace(size_x=200.0, size_y=100.0, origin="center")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    paths = [("profile", [(0, 0), (10, 0), (10, 10)])]
    
    svg1 = topview_svg(design, [], paths, lang="en")
    svg2 = topview_svg(design, [], paths, lang="en", keepouts=None, clearance=None)
    svg3 = topview_svg(design, [], paths, lang="en", keepouts=[], clearance=None)
    
    assert svg1 == svg2 == svg3
    assert "keepouts" not in svg1


def test_zone_status_styles():
    blank = SimpleNamespace(size_x=200.0, size_y=100.0, origin="center")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    paths = [("profile", [(0, 0), (10, 0), (10, 10)])]
    
    keepouts = [
        {"id": "a", "ring": [(-90,-40),(-70,-40),(-70,-20),(-90,-20)], "z": 10, "status": "ok"},
        {"id": "b", "ring": [(70,20),(90,20),(90,40),(70,40)], "z": 8, "status": "over_part"},
        {"id": "c", "ring": [(0,30),(10,30),(10,40)], "z": 5}
    ]
    
    svg = topview_svg(design, [], paths, lang="en", keepouts=keepouts)
    
    assert 'class="ko ko-ok"' in svg
    assert 'class="ko ko-over_part"' in svg
    assert 'class="ko ko-unknown"' in svg
    assert 'fill="#ff3b30"' in svg
    assert 'url(#ko-hatch)' in svg
    assert "None" not in svg
    assert svg.count('<pattern id="ko-hatch"') == 1
    assert "a z=10" in svg
    assert "b z=8" in svg


def test_toolpaths_not_shifted_by_zones():
    blank = SimpleNamespace(size_x=200.0, size_y=100.0, origin="center")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    paths = [("profile", [(0, 0), (10, 0), (10, 10)])]
    
    svg_with_zones = topview_svg(design, [], paths, lang="en", keepouts=[{"id": "a", "ring": [(-90,-40),(-70,-40),(-70,-20),(-90,-20)], "z": 10, "status": "ok"}])
    svg_without_zones = topview_svg(design, [], paths, lang="en")
    
    # Find the profile path line
    lines_with_zones = svg_with_zones.splitlines()
    lines_without_zones = svg_without_zones.splitlines()
    
    profile_line_with_zones = [line for line in lines_with_zones if 'stroke="#22a04a"' in line and line.strip().startswith('<path')][0]
    profile_line_without_zones = [line for line in lines_without_zones if 'stroke="#22a04a"' in line and line.strip().startswith('<path')][0]
    
    assert profile_line_with_zones == profile_line_without_zones


def test_id_is_escaped():
    blank = SimpleNamespace(size_x=200.0, size_y=100.0, origin="center")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    paths = [("profile", [(0, 0), (10, 0), (10, 10)])]
    
    keepouts = [{"id": '<x&"y>', "ring": [(-90,-40),(-70,-40),(-70,-20),(-90,-20)], "z": 10, "status": "ok"}]
    
    svg = topview_svg(design, [], paths, lang="en", keepouts=keepouts)
    
    assert '<x&"y>' not in svg
    assert '&lt;x&amp;' in svg


def test_clearance_band():
    blank = SimpleNamespace(size_x=200.0, size_y=100.0, origin="center")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    paths = [("profile", [(0, 0), (10, 0), (10, 10)])]
    
    clearance = ([(0,0),(10,0),(10,10)], 4.0)
    
    svg = topview_svg(design, [], paths, lang="en", clearance=clearance)
    
    assert '<g id="keepout-clearance">' in svg
    assert 'stroke-width="13.6"' in svg


def test_legend():
    blank = SimpleNamespace(size_x=200.0, size_y=100.0, origin="center")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    paths = [("profile", [(0, 0), (10, 0), (10, 10)])]
    
    keepouts = [{"id": "a", "ring": [(-90,-40),(-70,-40),(-70,-20),(-90,-20)], "z": 10, "status": "ok"}]
    
    svg = topview_svg(design, [], paths, lang="en", keepouts=keepouts)
    
    assert "keep-out" in svg


def test_svg_maps_machine_coords():
    from boardcam.selection.rules import _keepout_ring
    import re
    
    blank = SimpleNamespace(size_x=249.0, size_y=208.0, origin="corner")
    outline = SimpleNamespace(kind="circle", dia=50.0)
    design = SimpleNamespace(blank=blank, outline=outline, shape="t", source={})
    
    zone = {'kind':'rect','x0':10,'y0':20,'x1':40,'y1':60}
    ring = _keepout_ring(zone, 124.5, 104)
    
    svg = topview_svg(design, [], [], lang='en', keepouts=[{'id':'a','ring':ring,'z':5}])
    
    # Parse data-mm-x0, data-mm-y0, data-mm-k from root svg tag
    match = re.search(r'<svg[^>]*data-mm-x0="([^"]*)"[^>]*data-mm-y0="([^"]*)"[^>]*data-mm-k="([^"]*)"', svg)
    x0, y0, k = map(float, match.groups())
    
    # Parse the first point of the path with class="ko"
    path_match = re.search(r'<path d="M ([\d.]+),([\d.]+)[^"]*" class="ko', svg)
    px, py = map(float, path_match.groups())
    
    assert abs(x0 + 10*k - px) < 0.01
    assert abs(y0 - 20*k - py) < 0.01
    assert k == 1.7
