import math
import time

import pytest

from magpie.shot.curve import Cubic, bend_to, line
from magpie.shot.shapes import LABELS, STYLES, Shape, arrow, reach, ring, ring_width


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _segments_intersect(a0, a1, b0, b1):
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    # AABB reject
    if max(a0[0], a1[0]) < min(b0[0], b1[0]) or max(b0[0], b1[0]) < min(a0[0], a1[0]):
        return False
    if max(a0[1], a1[1]) < min(b0[1], b1[1]) or max(b0[1], b1[1]) < min(a0[1], a1[1]):
        return False

    d1 = cross(b0, b1, a0)
    d2 = cross(b0, b1, a1)
    d3 = cross(a0, a1, b0)
    d4 = cross(a0, a1, b1)
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and (
        (d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)
    )


def _is_simple_polygon(poly):
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        if _dist(poly[i], poly[(i + 1) % n]) <= 1e-12:
            return False
    for i in range(n):
        a0, a1 = poly[i], poly[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            b0, b1 = poly[j], poly[(j + 1) % n]
            if _segments_intersect(a0, a1, b0, b1):
                return False
    return True


def _signed_area(poly):
    area = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def _point_in_polygon(pt, poly):
    px, py = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if ((y0 > py) != (y1 > py)) and (px < (x1 - x0) * (py - y0) / (y1 - y0) + x0):
            inside = not inside
    return inside


def _curve_battery():
    curves = []
    # 1. Straight arrows across lengths 20..2500 (10 curves)
    for L in (20, 35, 50, 80, 150, 300, 600, 1000, 1600, 2500):
        curves.append(("straight", L, line((0.0, 0.0), (float(L), 0.0))))
    # 2. Bows of varying depth & length (18 curves)
    for L in (25, 60, 150, 350, 800, 2000):
        for frac in (0.08, 0.22, 0.45):
            curves.append(("bow", L, bend_to(line((0.0, 0.0), (float(L), 0.0)), L * 0.5, -L * frac)))
    # 3. S-curves (12 curves)
    for L in (40, 120, 300, 700, 1400, 2200):
        for amp in (0.15, 0.35):
            curves.append((
                "S",
                L,
                Cubic((0.0, 0.0), (L * 0.33, -L * amp), (L * 0.67, L * amp), (float(L), 0.0)),
            ))
    # 4. U-turns (12 curves)
    for W in (30, 80, 200, 500, 1000, 1800):
        for depth in (0.7, 1.4):
            curves.append((
                "U",
                W,
                Cubic((0.0, 0.0), (0.0, -W * depth), (W, -W * depth), (float(W), 0.0)),
            ))
    # 5. Hooks at the end (12 curves)
    for L in (40, 100, 250, 600, 1200, 2000):
        for hook in (0.2, 0.4):
            curves.append((
                "hook",
                L,
                Cubic((0.0, 0.0), (L * 0.6, 0.0), (L * 1.1, L * hook), (L * 0.75, L * hook)),
            ))
    assert len(curves) >= 60
    return curves


# -- reach ------------------------------------------------------------------


def test_reach_shape_smoothness_and_unit_scaling():
    assert reach(10.0) == pytest.approx(60.0)
    assert reach(60.0) == pytest.approx(60.0)
    assert reach(150.0) == pytest.approx(150.0)
    assert reach(250.0) == pytest.approx(250.0)
    assert 250.0 < reach(400.0) < 420.0
    assert reach(10000.0) == pytest.approx(420.0, abs=1e-3)
    # No kink at 250: left and right slopes match
    left_slope = (reach(250.0) - reach(249.9)) / 0.1
    right_slope = (reach(250.1) - reach(250.0)) / 0.1
    assert left_slope == pytest.approx(right_slope, abs=1e-2)
    # Unit scaling
    assert reach(300.0 * 4.0, size=1.3, unit=4.0) == pytest.approx(4.0 * reach(300.0, size=1.3, unit=1.0), rel=1e-9)


# -- arrow ------------------------------------------------------------------


def test_arrow_styles_and_labels_exist():
    assert STYLES == ("swoosh", "outline", "puffy", "marker", "plain")
    assert set(LABELS) == set(STYLES)


def test_arrow_battery_polygons_are_simple():
    battery = _curve_battery()
    outline_styles = ("swoosh", "outline", "puffy", "plain")
    for kind, param, c in battery:
        for style in outline_styles:
            for size in (0.65, 1.0, 1.9):
                sh = arrow(c, style, size=size)
                assert isinstance(sh, Shape)
                assert sh.strokes == ()
                assert len(sh.outline) == 1
                poly = sh.outline[0]
                assert _is_simple_polygon(poly), f"self-intersecting {style} on {kind}({param}) size={size}"
                if style == "puffy":
                    assert sh.round > 0.0
                else:
                    assert sh.round == 0.0


def test_arrow_tip_vertex_equals_p3_and_marker_strokes():
    c = bend_to(line((10.0, 20.0), (310.0, 80.0)), 150.0, -20.0)
    for style in ("swoosh", "outline", "plain"):
        sh = arrow(c, style)
        assert any(_dist(pt, c.p3) < 1e-9 for pt in sh.outline[0])

    mk = arrow(c, "marker")
    assert mk.outline == ()
    assert len(mk.strokes) == 2
    assert mk.strokes[0][0] == c.p0 and mk.strokes[0][-1] == c.p3
    assert any(_dist(pt, c.p3) < 1e-9 for pt in mk.strokes[1])


def test_arrow_tip_sharpness_1px_behind_tip():
    c = line((0.0, 100.0), (300.0, 100.0))
    for style in ("swoosh", "plain"):
        poly = arrow(c, style).outline[0]
        # Intersect polygon edges with vertical line x = 299.0 (1 px behind p3=(300, 100))
        ys = []
        n = len(poly)
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            if (x0 <= 299.0 < x1) or (x1 <= 299.0 < x0):
                t = (299.0 - x0) / (x1 - x0)
                ys.append(y0 + t * (y1 - y0))
        assert len(ys) >= 2
        assert max(ys) - min(ys) < 1.5


def test_arrow_unit_scaling_and_width_monotonic():
    c = bend_to(line((10.0, 20.0), (260.0, 90.0)), 130.0, 10.0)
    f = 4.0
    for style in STYLES:
        s1 = arrow(c, style, size=1.2, unit=1.0)
        s4 = arrow(c.scaled(f), style, size=1.2, unit=f)
        assert s4.width == pytest.approx(s1.width * f, rel=1e-6)
        assert s4.round == pytest.approx(s1.round * f, rel=1e-6)
        assert len(s4.outline) == len(s1.outline)
        for p1, p4 in zip(s1.outline, s4.outline):
            assert len(p4) == len(p1)
            for a, b in zip(p1, p4):
                assert b[0] == pytest.approx(a[0] * f, rel=1e-6, abs=1e-6)
                assert b[1] == pytest.approx(a[1] * f, rel=1e-6, abs=1e-6)
        for st1, st4 in zip(s1.strokes, s4.strokes):
            assert len(st4) == len(st1)
            for a, b in zip(st1, st4):
                assert b[0] == pytest.approx(a[0] * f, rel=1e-6, abs=1e-6)
                assert b[1] == pytest.approx(a[1] * f, rel=1e-6, abs=1e-6)

    for style in STYLES:
        widths = [arrow(line((0.0, 0.0), (float(L), 0.0)), style).width for L in (20, 60, 150, 300, 800, 2000)]
        for a, b in zip(widths, widths[1:]):
            assert b >= a - 1e-9
        assert widths[-1] < 2.0 * widths[3]


# -- ring_width & ring ------------------------------------------------------


def test_ring_width_monotonic_levels_off_and_clamped():
    for style in STYLES:
        ws = [ring_width(float(s), float(s), style) for s in (20, 60, 150, 300, 800, 2000)]
        for a, b in zip(ws, ws[1:]):
            assert b >= a - 1e-9
        assert ws[-1] <= 24.0 * 1.15 + 1e-9
    # Thin box fallback & 0.35 cap
    assert ring_width(200.0, 0.5, "outline") <= 0.35 * 0.5 + 1e-9
    assert ring_width(200.0, 10.0, "outline") <= 0.35 * 10.0 + 1e-9


def test_ring_outline_polygons_inner_inside_outer_and_swoosh_varies():
    for style in ("plain", "outline", "puffy", "swoosh"):
        sh = ring(50.0, 40.0, 240.0, 160.0, style)
        assert sh.strokes == ()
        assert len(sh.outline) == 2
        outer, inner = sh.outline
        assert 48 <= len(outer) == 72 and len(inner) <= 240
        assert _is_simple_polygon(outer)
        assert _is_simple_polygon(inner)
        # Opposite directions
        assert _signed_area(outer) * _signed_area(inner) < 0
        # Every inner vertex strictly inside outer
        for pt in inner:
            assert _point_in_polygon(pt, outer)

    # Swoosh thickest at lower-left (135 deg), thinnest at upper-right (-45 deg)
    sw = ring(0.0, 0.0, 200.0, 200.0, "swoosh")
    outer, inner = sw.outline
    # Match outer[i] with corresponding inner point at same angle
    dists = [min(_dist(op, ip) for ip in inner) for op in outer]
    rw = ring_width(200.0, 200.0, "swoosh")
    assert min(dists) == pytest.approx(0.55 * rw, rel=0.03)
    assert max(dists) == pytest.approx(1.25 * rw, rel=0.03)
    # Thickest in lower-left (x < 100, y > 100), thinnest in upper-right (x > 100, y < 100)
    thick_pt = outer[dists.index(max(dists))]
    thin_pt = outer[dists.index(min(dists))]
    assert thick_pt[0] < 100.0 and thick_pt[1] > 100.0
    assert thin_pt[0] > 100.0 and thin_pt[1] < 100.0


def test_ring_marker_overlaps_and_unit_scaling():
    mk = ring(10.0, 20.0, 200.0, 160.0, "marker")
    assert mk.outline == ()
    assert len(mk.strokes) == 1
    pts = mk.strokes[0]
    assert len(pts) > 40
    # Starts around -110 deg (left of top: x < cx, y < cy)
    cx, cy = 110.0, 100.0
    assert pts[0][0] < cx and pts[0][1] < cy
    # End overlaps past start and drifts outwards
    assert _dist(pts[-1], (cx, cy)) > _dist(pts[0], (cx, cy))

    # Unit scaling on rings
    f = 4.0
    for style in STYLES:
        r1 = ring(10.0, 20.0, 200.0, 140.0, style, size=1.1, unit=1.0)
        r4 = ring(10.0 * f, 20.0 * f, 200.0 * f, 140.0 * f, style, size=1.1, unit=f)
        assert r4.width == pytest.approx(r1.width * f, rel=1e-6)
        assert r4.round == pytest.approx(r1.round * f, rel=1e-6)
        for p1, p4 in zip(r1.outline, r4.outline):
            for a, b in zip(p1, p4):
                assert b[0] == pytest.approx(a[0] * f, rel=1e-6, abs=1e-6)
                assert b[1] == pytest.approx(a[1] * f, rel=1e-6, abs=1e-6)


def test_arrow_performance(capsys):
    c = bend_to(line((0.0, 0.0), (600.0, 0.0)), 300.0, -90.0)
    times = []
    for _ in range(200):
        t0 = time.perf_counter()
        arrow(c, "swoosh")
        times.append((time.perf_counter() - t0) * 1000.0)
    times.sort()
    med = times[100]
    print(f"perf arrow(600px bow, swoosh) median={med:.3f} ms")
    assert med < 3.0  # 3x allowance for 1.0 ms target
