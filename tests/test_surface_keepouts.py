# Surfacing with clamp keep-out zones. Draft: qwen3-coder:30b; fixed by lead.
from boardcam.surface import generate, free_spans, surface_preview_svg
from boardcam.relief import keepout

TOOL = {'dia': 12.0, 'feed': 2000, 'plunge': 500, 'name': 't'}
MACHINE = {'z_safe': 5.0}
ZONES = [
    {'id':'c1','kind':'rect','x0':0,'y0':180,'x1':50,'y1':210,'z':20},
    {'id':'c2','kind':'circle','cx':100,'cy':100,'r':10,'z':15}
]

def test_free_spans_no_zones():
    result = free_spans(10, 249, None, 6.0)
    assert result == [(0.0, 249.0)]

def test_free_spans_with_zones():
    spans = free_spans(100, 249, keepout.normalize(ZONES), 6.0)
    assert len(spans) == 2
    assert spans[0][0] == 0.0
    assert spans[1][1] == 249.0
    assert 83.0 < spans[0][1] <= 84.0
    assert 116.0 <= spans[1][0] < 117.0

def test_generate_with_keepouts():
    g, z_safe = generate(249, 208, 1.0, 0.5, 0.4, TOOL, MACHINE, keepouts=ZONES)
    assert z_safe == 22.0
    assert keepout.check(g.moves, keepout.normalize(ZONES), 6.0) == []

def test_generate_without_keepouts():
    g, z_safe = generate(249, 208, 1.0, 0.5, 0.4, TOOL, MACHINE)
    assert z_safe == 5.0
    rows = [(a, b) for (a, b) in g.segs if a != b]  # plunges are zero-length XY segs
    assert rows
    for (a, b) in rows:
        assert {a[0], b[0]} == {0.0, 249.0}

def test_surface_preview_svg_with_keepouts():
    g, _ = generate(249, 208, 1.0, 0.5, 0.4, TOOL, MACHINE, keepouts=ZONES)
    svg = surface_preview_svg(249, 208, g.segs, TOOL, lang='en', keepouts=ZONES)
    assert 'id="keepouts"' in svg
    assert 'c1 z=20' in svg

def test_surface_preview_svg_without_keepouts():
    g, _ = generate(249, 208, 1.0, 0.5, 0.4, TOOL, MACHINE)
    svg = surface_preview_svg(249, 208, g.segs, TOOL, lang='en')
    assert 'keepouts' not in svg
