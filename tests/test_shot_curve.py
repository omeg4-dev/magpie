import math
import random
import time

import pytest

from magpie.shot.curve import (
    Cubic,
    RingDraw,
    bend_to,
    fit,
    is_straight,
    line,
    move_end,
    resample,
    turning,
)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _point_to_polyline_dist(pt, poly):
    best = float("inf")
    px, py = pt
    for i in range(len(poly) - 1):
        ax, ay = poly[i]
        bx, by = poly[i + 1]
        dx, dy = bx - ax, by - ay
        d2 = dx * dx + dy * dy
        if d2 == 0:
            d = math.hypot(px - ax, py - ay)
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / d2))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
        if d < best:
            best = d
    return best


def _max_curve_distance(c: Cubic, pts, n=80):
    poly_c = c.flatten(n)
    return max(_point_to_polyline_dist(p, poly_c) for p in pts)


def _segments_cross(a0, a1, b0, b1):
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    d1 = cross(b0, b1, a0)
    d2 = cross(b0, b1, a1)
    d3 = cross(a0, a1, b0)
    d4 = cross(a0, a1, b1)
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and (
        (d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)
    )


def _has_self_intersection(poly):
    n = len(poly) - 1
    for i in range(n):
        for j in range(i + 2, n):
            if _segments_cross(poly[i], poly[i + 1], poly[j], poly[j + 1]):
                return True
    return False


# -- Cubic & primitives -----------------------------------------------------


def test_cubic_basic_operations_and_line():
    c = line((10.0, 20.0), (40.0, 80.0))
    assert c.p0 == (10.0, 20.0)
    assert c.p3 == (40.0, 80.0)
    assert is_straight(c)
    assert _dist(c.at(0.5), (25.0, 50.0)) < 1e-9
    assert math.isclose(c.length(), math.hypot(30.0, 60.0), rel_tol=1e-6)

    flat = c.flatten(12)
    assert len(flat) == 13
    assert flat[0] == c.p0 and flat[-1] == c.p3

    tx, ty = c.tangent(0.5)
    assert math.isclose(math.hypot(tx, ty), 1.0, rel_tol=1e-9)
    assert math.isclose(tx, 30.0 / math.hypot(30.0, 60.0), rel_tol=1e-9)

    moved = c.moved(5.0, -3.0)
    assert moved.p0 == (15.0, 17.0) and moved.p3 == (45.0, 77.0)

    scaled = c.scaled(2.5)
    assert scaled.p0 == (25.0, 50.0) and scaled.p3 == (100.0, 200.0)


def test_tangent_degenerate_fallbacks():
    # Zero derivative at t=0 falls back to chord
    c = Cubic((0.0, 0.0), (0.0, 0.0), (3.0, 4.0), (3.0, 4.0))
    assert c.tangent(0.0) == pytest.approx((0.6, 0.8), abs=1e-9)
    # Completely degenerate cubic falls back to (1, 0)
    pt = Cubic((5.0, 5.0), (5.0, 5.0), (5.0, 5.0), (5.0, 5.0))
    assert pt.tangent(0.5) == (1.0, 0.0)


def test_resample_arc_length_and_exact_ends():
    path = [(0.0, 0.0), (10.0, 0.0), (10.0, 30.0)]
    res = resample(path, 5)
    assert len(res) == 5
    assert res[0] == (0.0, 0.0)
    assert res[-1] == (10.0, 30.0)
    assert res[1] == pytest.approx((10.0, 0.0), abs=1e-9)
    assert res[2] == pytest.approx((10.0, 10.0), abs=1e-9)
    assert res[3] == pytest.approx((10.0, 20.0), abs=1e-9)


# -- fit --------------------------------------------------------------------


def test_fit_preserves_exact_ends_on_degenerate_and_general_paths():
    assert fit([]) == line((0.0, 0.0), (0.0, 0.0))
    assert fit([(7.0, 9.0)]) == line((7.0, 9.0), (7.0, 9.0))
    pts = [(12.3, 45.6), (12.3, 45.6), (100.0, 80.0), (200.7, 19.1)]
    c = fit(pts)
    assert c.p0 == pts[0]
    assert c.p3 == pts[-1]


def test_fit_straight_and_shaky_straight_are_straight():
    straight = [(i * 4.0, 50.0 + i * 2.0) for i in range(101)]
    assert is_straight(fit(straight))

    rng = random.Random(42)
    shaky = [(float(i), 100.0 + rng.uniform(-2.0, 2.0)) for i in range(401)]
    c = fit(shaky)
    assert c.p0 == shaky[0] and c.p3 == shaky[-1]
    assert is_straight(c)


def test_fit_synthetic_bow_and_s_within_error_bounds():
    # Synthetic bow: 400 px long, 60 px height
    bow = [(t * 400.0, -240.0 * t * (1.0 - t)) for t in (i / 100.0 for i in range(101))]
    c_bow = fit(bow)
    assert c_bow.p0 == bow[0] and c_bow.p3 == bow[-1]
    assert not is_straight(c_bow)
    assert _max_curve_distance(c_bow, bow) <= 0.03 * 400.0
    assert not _has_self_intersection(c_bow.flatten(48))

    # Synthetic S-curve: 400 px long, +-50 px amplitude
    s_pts = [(t * 400.0, 50.0 * math.sin(2.0 * math.pi * t)) for t in (i / 120.0 for i in range(121))]
    c_s = fit(s_pts)
    assert c_s.p0 == s_pts[0] and c_s.p3 == s_pts[-1]
    assert _max_curve_distance(c_s, s_pts) <= 0.05 * 400.0
    assert not _has_self_intersection(c_s.flatten(48))


def test_fit_hook_at_end_has_no_loop_or_cusp():
    # Straight run then sharp hook at the end
    pts = [(float(i * 4), 100.0) for i in range(60)]
    for k in range(1, 25):
        ang = math.pi * k / 24.0
        pts.append((236.0 + 40.0 * math.sin(ang), 100.0 + 40.0 * (1.0 - math.cos(ang))))
    c = fit(pts)
    assert c.p0 == pts[0] and c.p3 == pts[-1]
    assert not _has_self_intersection(c.flatten(64))


def test_fit_growing_bow_smooth_transition_without_jump():
    length = 400.0
    step_frac = 0.0025  # 1 px step on 400 px
    step_px = step_frac * length
    prev_mid = None
    for k in range(0, 81):  # 0 to 20%
        amp = (k * step_frac) * length
        pts = [(t * length, 4.0 * amp * t * (1.0 - t)) for t in (i / 60.0 for i in range(61))]
        mid = fit(pts).at(0.5)
        if prev_mid is not None:
            assert _dist(mid, prev_mid) <= 4.0 * step_px
        prev_mid = mid


# -- bend_to and move_end ---------------------------------------------------


def test_bend_to_shifts_controls_equally_and_hits_midpoint():
    c = line((0.0, 0.0), (300.0, 0.0))
    bent = bend_to(c, 160.0, -75.0)
    assert bent.p0 == c.p0 and bent.p3 == c.p3
    assert bent.at(0.5) == pytest.approx((160.0, -75.0), abs=1e-9)
    dc1 = (bent.c1[0] - c.c1[0], bent.c1[1] - c.c1[1])
    dc2 = (bent.c2[0] - c.c2[0], bent.c2[1] - c.c2[1])
    assert dc1 == pytest.approx(dc2, abs=1e-9)


def test_move_end_carries_bend_and_preserves_shape_ratio():
    c = bend_to(line((0.0, 0.0), (200.0, 0.0)), 100.0, -60.0)
    old_chord = _dist(c.p0, c.p3)
    old_ratio = _dist(c.at(0.5), (100.0, 0.0)) / old_chord

    moved_p3 = move_end(c, "p3", 0.0, 400.0)
    assert moved_p3.p0 == c.p0 and moved_p3.p3 == (0.0, 400.0)
    new_chord = _dist(moved_p3.p0, moved_p3.p3)
    new_ratio = _dist(moved_p3.at(0.5), (0.0, 200.0)) / new_chord
    assert new_ratio == pytest.approx(old_ratio, rel=1e-9)

    moved_p0 = move_end(c, "p0", 100.0, 100.0)
    assert moved_p0.p3 == c.p3 and moved_p0.p0 == (100.0, 100.0)
    chord_mid = ((moved_p0.p0[0] + moved_p0.p3[0]) / 2, (moved_p0.p0[1] + moved_p0.p3[1]) / 2)
    ratio_p0 = _dist(moved_p0.at(0.5), chord_mid) / _dist(moved_p0.p0, moved_p0.p3)
    assert ratio_p0 == pytest.approx(old_ratio, rel=1e-9)

    # Degenerate old chord falls back to line
    deg = Cubic((50.0, 50.0), (70.0, 80.0), (30.0, 20.0), (50.0, 50.0))
    res = move_end(deg, "p3", 150.0, 50.0)
    assert res == line((50.0, 50.0), (150.0, 50.0))


# -- turning ----------------------------------------------------------------


def test_turning_clockwise_ccw_and_cancellation():
    cw = [(200.0 + 120.0 * math.cos(2 * math.pi * i / 120),
           200.0 + 120.0 * math.sin(2 * math.pi * i / 120)) for i in range(121)]
    ccw = list(reversed(cw))
    t_cw = turning(cw)
    t_ccw = turning(ccw)
    assert 340.0 <= t_cw <= 360.0
    assert -360.0 <= t_ccw <= -340.0

    # S-bend cancels
    s_curve = [(t * 400.0, 60.0 * math.sin(2 * math.pi * t)) for t in (i / 100.0 for i in range(101))]
    assert abs(turning(s_curve)) < 15.0


# -- RingDraw ---------------------------------------------------------------


def _ellipse_pts(cx, cy, rx, ry, deg_start, deg_end, step_px=2.0, jitter=0.0, seed=0):
    rng = random.Random(seed)
    approx_len = math.pi * (rx + ry) * abs(deg_end - deg_start) / 180.0
    n = max(12, int(approx_len / step_px))
    pts = []
    for i in range(n + 1):
        ang = math.radians(deg_start + (deg_end - deg_start) * i / n)
        jx = rng.uniform(-jitter, jitter) if jitter else 0.0
        jy = rng.uniform(-jitter, jitter) if jitter else 0.0
        pts.append((cx + rx * math.cos(ang) + jx, cy + ry * math.sin(ang) + jy))
    return pts


def _box_from_corners(c0, c1):
    x0, x1 = sorted((c0[0], c1[0]))
    y0, y1 = sorted((c0[1], c1[1]))
    return (x0, y0, x1 - x0, y1 - y0)


def _assert_box_close(actual_corners, cx, cy, rx, ry, tol=0.08):
    ax, ay, aw, ah = _box_from_corners(*actual_corners)
    tw, th = 2.0 * rx, 2.0 * ry
    tx, ty = cx - rx, cy - ry
    assert abs(aw - tw) <= tol * tw
    assert abs(ah - th) <= tol * th
    assert abs(ax - tx) <= tol * tw
    assert abs(ay - ty) <= tol * th


@pytest.mark.parametrize("rx,ry,deg_end,jitter", [
    (150.0, 150.0, 360.0, 0.0),     # clean CW circle
    (150.0, 150.0, -360.0, 0.0),    # clean CCW circle
    (180.0, 55.0, 360.0, 0.0),      # flat ellipse CW
    (55.0, 180.0, -360.0, 0.0),     # tall ellipse CCW
    (140.0, 110.0, 360.0, 3.5),     # clumsy jittery loop
    (150.0, 150.0, 320.0, 0.0),     # gap (320 deg)
    (150.0, 150.0, -320.0, 0.0),    # gap CCW
    (150.0, 150.0, 420.0, 0.0),     # overlap (420 deg)
    (150.0, 150.0, -420.0, 0.0),    # overlap CCW
])
def test_ring_draw_loops_detected_and_box_accurate(rx, ry, deg_end, jitter):
    pts = _ellipse_pts(300.0, 250.0, rx, ry, 0.0, deg_end, step_px=3.0, jitter=jitter, seed=7)
    rd = RingDraw(*pts[0])
    out = None
    for p in pts[1:]:
        out = rd.to(*p)
    assert rd.looped
    _assert_box_close(out, 300.0, 250.0, rx, ry, tol=0.08)


def test_ring_draw_overlap_400_not_bigger_than_360():
    pts = _ellipse_pts(300.0, 300.0, 140.0, 120.0, 0.0, 400.0, step_px=2.5, jitter=2.0, seed=11)
    rd = RingDraw(*pts[0])
    box360 = None
    n360 = int(len(pts) * 360.0 / 400.0)
    for i, p in enumerate(pts[1:], 1):
        out = rd.to(*p)
        if i == n360:
            box360 = _box_from_corners(*out)
    box400 = _box_from_corners(*out)
    assert box400[2] <= box360[2] * 1.03
    assert box400[3] <= box360[3] * 1.03


def test_ring_draw_square_in_loop_mode():
    pts = _ellipse_pts(200.0, 200.0, 160.0, 80.0, 0.0, 360.0, step_px=3.0)
    rd = RingDraw(*pts[0])
    out = None
    for p in pts[1:]:
        out = rd.to(*p, square=True)
    assert rd.looped
    _, _, w, h = _box_from_corners(*out)
    assert w == pytest.approx(h, rel=1e-6)
    assert abs(w - 240.0) <= 0.08 * 240.0


def test_ring_draw_straight_and_curved_diagonal_not_looped():
    # Straight drag backwards (up-left)
    rd = RingDraw(300.0, 300.0)
    for i in range(1, 51):
        out = rd.to(300.0 - i * 4.0, 300.0 - i * 3.0)
    assert not rd.looped
    assert out == ((300.0, 300.0), (100.0, 150.0))

    # Square corner mode with zero dy (sign of 0 counts as +)
    rd_sq = RingDraw(100.0, 100.0)
    assert rd_sq.to(60.0, 100.0, square=True) == ((100.0, 100.0), (60.0, 140.0))

    # Curved diagonal drag up to 25% bow
    rd_bow = RingDraw(50.0, 50.0)
    for i in range(1, 61):
        t = i / 60.0
        x = 50.0 + 300.0 * t
        y = 50.0 + 200.0 * t - 90.0 * 4.0 * t * (1.0 - t)
        out = rd_bow.to(x, y)
    assert not rd_bow.looped
    assert out == ((50.0, 50.0), (350.0, 250.0))


def test_ring_draw_no_jump_on_2px_steps():
    # Start near top-left of loop so corner box is naturally min->max oriented
    pts = _ellipse_pts(300.0, 300.0, 150.0, 150.0, -135.0, -135.0 + 380.0, step_px=2.0)
    rd = RingDraw(*pts[0])
    prev = rd.to(*pts[1])
    max_jump = 0.0
    for p in pts[2:]:
        cur = rd.to(*p)
        jump = max(_dist(cur[0], prev[0]), _dist(cur[1], prev[1]))
        if jump > max_jump:
            max_jump = jump
        assert jump <= 25.0, f"corner jumped {jump:.2f} px at {p}"
        prev = cur


def test_performance_fit_and_ring_draw(capsys):
    pts_400 = [
        (i * 1.5, 100.0 + 60.0 * math.sin(math.pi * i / 400.0))
        for i in range(400)
    ]
    times_fit = []
    for _ in range(200):
        t0 = time.perf_counter()
        fit(pts_400)
        times_fit.append((time.perf_counter() - t0) * 1000.0)
    times_fit.sort()
    med_fit = times_fit[100]

    pts_600 = _ellipse_pts(300.0, 300.0, 150.0, 130.0, 0.0, 360.0, step_px=1.6)[:600]
    rd = RingDraw(*pts_600[0])
    for p in pts_600[1:-1]:
        rd.to(*p)
    times_rd = []
    for i in range(100):
        p = (pts_600[-1][0] + 0.01 * i, pts_600[-1][1])
        t0 = time.perf_counter()
        rd.to(*p)
        times_rd.append((time.perf_counter() - t0) * 1000.0)
    times_rd.sort()
    med_rd = times_rd[50]

    print(f"perf fit(400) median={med_fit:.3f} ms, RingDraw.to(600) median={med_rd:.3f} ms")
    assert med_fit < 3.0  # 3x allowance for 1.0 ms target
    assert med_rd < 4.5   # 3x allowance for 1.5 ms target
