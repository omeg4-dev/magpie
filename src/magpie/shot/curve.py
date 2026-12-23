"""Pure-maths geometry for curved arrows and hand-drawn ring recognition.

No toolkit, no randomness: cubic Beziers, arc-length resampling, curve fitting,
signed turning angles, and live loop recognition for drawn rings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

__all__ = [
    "Point",
    "Cubic",
    "line",
    "is_straight",
    "resample",
    "fit",
    "bend_to",
    "move_end",
    "turning",
    "RingDraw",
]

Point = tuple[float, float]

# 8-point Gauss-Legendre nodes and weights mapped to [0, 1] for fast arc length.
_GL_T = (
    0.019855071751231884,
    0.10166676129318663,
    0.2372337950418355,
    0.40828267875217505,
    0.5917173212478249,
    0.7627662049581645,
    0.8983332387068134,
    0.9801449282487681,
)
_GL_W = (
    0.05061426814518813,
    0.11119051722668723,
    0.15685332293894364,
    0.181341891689181,
    0.181341891689181,
    0.15685332293894364,
    0.11119051722668723,
    0.05061426814518813,
)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0 if x < edge0 else 1.0
    t = (x - edge0) / (edge1 - edge0)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def _lerp_pt(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _segment_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    d2 = dx * dx + dy * dy
    if d2 <= 1e-24:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / d2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _segments_cross(a0: Point, a1: Point, b0: Point, b1: Point) -> bool:
    ax0, ay0 = a0
    ax1, ay1 = a1
    bx0, by0 = b0
    bx1, by1 = b1
    if (ax0 if ax0 > ax1 else ax1) < (bx0 if bx0 < bx1 else bx1):
        return False
    if (bx0 if bx0 > bx1 else bx1) < (ax0 if ax0 < ax1 else ax1):
        return False
    if (ay0 if ay0 > ay1 else ay1) < (by0 if by0 < by1 else by1):
        return False
    if (by0 if by0 > by1 else by1) < (ay0 if ay0 < ay1 else ay1):
        return False
    d1 = (bx1 - bx0) * (ay0 - by0) - (by1 - by0) * (ax0 - bx0)
    d2 = (bx1 - bx0) * (ay1 - by0) - (by1 - by0) * (ax1 - bx0)
    if (d1 > 0.0 and d2 > 0.0) or (d1 < 0.0 and d2 < 0.0) or (d1 == 0.0 and d2 == 0.0):
        return False
    d3 = (ax1 - ax0) * (by0 - ay0) - (ay1 - ay0) * (bx0 - ax0)
    d4 = (ax1 - ax0) * (by1 - ay0) - (ay1 - ay0) * (bx1 - ax0)
    return (d3 > 0.0 and d4 < 0.0) or (d3 < 0.0 and d4 > 0.0)


@dataclass(frozen=True)
class Cubic:
    """A 2D cubic Bezier curve defined by endpoints p0, p3 and controls c1, c2."""

    p0: Point
    c1: Point
    c2: Point
    p3: Point

    def at(self, t: float) -> Point:
        u = 1.0 - t
        u2 = u * u
        t2 = t * t
        b0 = u2 * u
        b1 = 3.0 * u2 * t
        b2 = 3.0 * u * t2
        b3 = t2 * t
        return (
            b0 * self.p0[0] + b1 * self.c1[0] + b2 * self.c2[0] + b3 * self.p3[0],
            b0 * self.p0[1] + b1 * self.c1[1] + b2 * self.c2[1] + b3 * self.p3[1],
        )

    def _deriv(self, t: float) -> Point:
        u = 1.0 - t
        a = 3.0 * u * u
        b = 6.0 * u * t
        c = 3.0 * t * t
        return (
            a * (self.c1[0] - self.p0[0]) + b * (self.c2[0] - self.c1[0]) + c * (self.p3[0] - self.c2[0]),
            a * (self.c1[1] - self.p0[1]) + b * (self.c2[1] - self.c1[1]) + c * (self.p3[1] - self.c2[1]),
        )

    def _deriv2(self, t: float) -> Point:
        u = 1.0 - t
        a = 6.0 * u
        b = 6.0 * t
        return (
            a * (self.c2[0] - 2.0 * self.c1[0] + self.p0[0]) + b * (self.p3[0] - 2.0 * self.c2[0] + self.c1[0]),
            a * (self.c2[1] - 2.0 * self.c1[1] + self.p0[1]) + b * (self.p3[1] - 2.0 * self.c2[1] + self.c1[1]),
        )

    def tangent(self, t: float) -> Point:
        """Unit tangent at t; falls back to the chord, then (1, 0), if degenerate."""
        dx, dy = self._deriv(t)
        mag = math.hypot(dx, dy)
        if mag > 1e-12:
            return (dx / mag, dy / mag)
        cdx = self.p3[0] - self.p0[0]
        cdy = self.p3[1] - self.p0[1]
        cmag = math.hypot(cdx, cdy)
        if cmag > 1e-12:
            return (cdx / cmag, cdy / cmag)
        return (1.0, 0.0)

    def flatten(self, n: int = 48) -> list[Point]:
        """n + 1 points uniform in t, with exact p0 and p3 ends."""
        steps = max(1, n)
        pts = [self.p0]
        for i in range(1, steps):
            pts.append(self.at(i / steps))
        pts.append(self.p3)
        return pts

    def length(self) -> float:
        """Arc length approximated via 8-point Gauss-Legendre quadrature."""
        total = 0.0
        for t, w in zip(_GL_T, _GL_W):
            dx, dy = self._deriv(t)
            total += w * math.hypot(dx, dy)
        return total

    def moved(self, dx: float, dy: float) -> Cubic:
        return Cubic(
            (self.p0[0] + dx, self.p0[1] + dy),
            (self.c1[0] + dx, self.c1[1] + dy),
            (self.c2[0] + dx, self.c2[1] + dy),
            (self.p3[0] + dx, self.p3[1] + dy),
        )

    def scaled(self, f: float) -> Cubic:
        return Cubic(
            (self.p0[0] * f, self.p0[1] * f),
            (self.c1[0] * f, self.c1[1] * f),
            (self.c2[0] * f, self.c2[1] * f),
            (self.p3[0] * f, self.p3[1] * f),
        )


def line(a: Point, b: Point) -> Cubic:
    """Straight cubic from `a` to `b` with controls at 1/3 and 2/3."""
    return Cubic(
        a,
        (a[0] + (b[0] - a[0]) / 3.0, a[1] + (b[1] - a[1]) / 3.0),
        (a[0] + 2.0 * (b[0] - a[0]) / 3.0, a[1] + 2.0 * (b[1] - a[1]) / 3.0),
        b,
    )


def is_straight(c: Cubic) -> bool:
    """True when both controls lie within 1e-6 * chord of the chord line."""
    dx = c.p3[0] - c.p0[0]
    dy = c.p3[1] - c.p0[1]
    chord2 = dx * dx + dy * dy
    if chord2 <= 1e-24:
        return (
            math.hypot(c.c1[0] - c.p0[0], c.c1[1] - c.p0[1]) <= 1e-12
            and math.hypot(c.c2[0] - c.p0[0], c.c2[1] - c.p0[1]) <= 1e-12
        )
    limit = 1e-6 * chord2
    d1 = abs(dx * (c.c1[1] - c.p0[1]) - dy * (c.c1[0] - c.p0[0]))
    d2 = abs(dx * (c.c2[1] - c.p0[1]) - dy * (c.c2[0] - c.p0[0]))
    return d1 <= limit and d2 <= limit


def resample(path: Sequence[Point], n: int) -> list[Point]:
    """Return `n` points equally spaced by arc length, keeping ends exact."""
    if n <= 0 or not path:
        return []
    if n == 1:
        return [path[0]]
    if len(path) == 1:
        return [path[0]] * n

    cum = [0.0]
    total = 0.0
    px, py = path[0]
    for i in range(1, len(path)):
        qx, qy = path[i]
        total += math.hypot(qx - px, qy - py)
        cum.append(total)
        px, py = qx, qy

    if total <= 1e-12:
        return [path[0]] + [path[-1]] * (n - 1) if path[0] != path[-1] else [path[0]] * n

    out: list[Point] = [path[0]]
    j = 0
    last_idx = len(path) - 1
    inv = total / (n - 1)
    for i in range(1, n - 1):
        target = i * inv
        while j < last_idx - 1 and cum[j + 1] < target:
            j += 1
        seg = cum[j + 1] - cum[j]
        if seg <= 1e-15:
            out.append(path[j])
        else:
            frac = (target - cum[j]) / seg
            ax, ay = path[j]
            bx, by = path[j + 1]
            out.append((ax + (bx - ax) * frac, ay + (by - ay) * frac))
    out.append(path[-1])
    return out


# -- fitting ----------------------------------------------------------------

#: A drawn path is brought down to this many points. It runs on every pointer move.
SAMPLES = 24


def _solve_controls(pts: list[Point], ts: list[float]) -> tuple[Point, Point]:
    p0 = pts[0]
    p3 = pts[-1]
    a11 = a12 = a22 = 0.0
    x1 = y1 = x2 = y2 = 0.0
    for i in range(1, len(pts) - 1):
        t = ts[i]
        u = 1.0 - t
        u2 = u * u
        t2 = t * t
        b0 = u2 * u
        b1 = 3.0 * u2 * t
        b2 = 3.0 * u * t2
        b3 = t2 * t
        rx = pts[i][0] - b0 * p0[0] - b3 * p3[0]
        ry = pts[i][1] - b0 * p0[1] - b3 * p3[1]
        a11 += b1 * b1
        a12 += b1 * b2
        a22 += b2 * b2
        x1 += b1 * rx
        y1 += b1 * ry
        x2 += b2 * rx
        y2 += b2 * ry

    det = a11 * a22 - a12 * a12
    scale = (a11 + a22) * (a11 + a22)
    if abs(det) <= 1e-12 * max(1.0, scale):
        # Underdetermined (e.g. 3 points): shift straight-line controls equally
        # to pull the midpoint toward the interior sample.
        base = line(p0, p3)
        if len(pts) >= 3:
            t = ts[1]
            b12 = 3.0 * t * (1.0 - t)
            if b12 > 1e-6:
                bt = base.at(t)
                dx = (pts[1][0] - bt[0]) / b12
                dy = (pts[1][1] - bt[1]) / b12
                return ((base.c1[0] + dx, base.c1[1] + dy), (base.c2[0] + dx, base.c2[1] + dy))
        return (base.c1, base.c2)

    inv = 1.0 / det
    c1 = ((a22 * x1 - a12 * x2) * inv, (a22 * y1 - a12 * y2) * inv)
    c2 = ((a11 * x2 - a12 * x1) * inv, (a11 * y2 - a12 * y1) * inv)
    return (c1, c2)


def _turns_less_than_half(c: Cubic) -> bool:
    """The control polygon bends by less than 180 degrees in all: such a curve can
    neither cross itself nor come to a cusp, and nearly every drawn one is like that."""
    legs = [(b[0] - a[0], b[1] - a[1]) for a, b in ((c.p0, c.c1), (c.c1, c.c2), (c.c2, c.p3))]
    legs = [v for v in legs if v[0] or v[1]]
    return sum(abs(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]))
               for a, b in zip(legs, legs[1:])) < math.pi - 0.05


def _has_loop_or_cusp(c: Cubic) -> bool:
    if _turns_less_than_half(c):
        return False
    poly = c.flatten(32)
    n = len(poly) - 1
    # Adjacent segment sharp reversal detects cusps / sub-segment loops.
    px, py = poly[1][0] - poly[0][0], poly[1][1] - poly[0][1]
    plen = math.hypot(px, py)
    for i in range(1, n):
        qx, qy = poly[i + 1][0] - poly[i][0], poly[i + 1][1] - poly[i][1]
        qlen = math.hypot(qx, qy)
        if plen > 1e-9 and qlen > 1e-9:
            if (px * qx + py * qy) < -0.85 * plen * qlen:
                return True
        px, py, plen = qx, qy, qlen

    closed_ends = math.hypot(poly[0][0] - poly[-1][0], poly[0][1] - poly[-1][1]) <= 1e-9
    for i in range(n):
        a0, a1 = poly[i], poly[i + 1]
        for j in range(i + 2, n):
            if closed_ends and i == 0 and j == n - 1:
                continue
            if _segments_cross(a0, a1, poly[j], poly[j + 1]):
                return True
    return False


def fit(path: Sequence[Point]) -> Cubic:
    """Fit one cubic Bezier with exact endpoints to a drawn path."""
    if not path:
        return line((0.0, 0.0), (0.0, 0.0))

    pts: list[Point] = [path[0]]
    for p in path[1:]:
        dx = p[0] - pts[-1][0]
        dy = p[1] - pts[-1][1]
        if dx * dx + dy * dy > 1e-24:
            pts.append(p)
    if len(pts) == 1:
        return line(path[0], path[-1])
    pts[-1] = path[-1]

    if len(pts) > SAMPLES:
        pts = resample(pts, SAMPLES)

    p0, p3 = pts[0], pts[-1]
    m = len(pts)
    if m == 2:
        return line(p0, p3)

    cum = [0.0]
    arc_len = 0.0
    for i in range(1, m):
        arc_len += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        cum.append(arc_len)

    if arc_len <= 1e-12:
        return line(p0, p3)

    chord = math.hypot(p3[0] - p0[0], p3[1] - p0[1])
    if chord < 0.05 * arc_len:
        ratio = 1.0
    else:
        max_dev = 0.0
        ax, ay = p0
        bx, by = p3
        for px, py in pts[1:-1]:
            d = _segment_dist(px, py, ax, ay, bx, by)
            if d > max_dev:
                max_dev = d
        ratio = max_dev / arc_len

    straight = line(p0, p3)
    if ratio <= 0.04:
        return straight

    inv_arc = 1.0 / arc_len
    ts = [s * inv_arc for s in cum]
    c1, c2 = _solve_controls(pts, ts)
    cubic = Cubic(p0, c1, c2, p3)

    # Three Newton reparameterisation passes.
    for _ in range(3):
        # The curve as a polynomial, written out: this is the innermost loop.
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p0, c1, c2, p3
        ax, bx, cx = x3 - 3 * x2 + 3 * x1 - x0, 3 * (x2 - 2 * x1 + x0), 3 * (x1 - x0)
        ay, by, cy = y3 - 3 * y2 + 3 * y1 - y0, 3 * (y2 - 2 * y1 + y0), 3 * (y1 - y0)
        for i in range(1, m - 1):
            t = ts[i]
            px, py = pts[i]
            qx = ((ax * t + bx) * t + cx) * t + x0 - px
            qy = ((ay * t + by) * t + cy) * t + y0 - py
            dx = (3 * ax * t + 2 * bx) * t + cx
            dy = (3 * ay * t + 2 * by) * t + cy
            den = dx * dx + dy * dy + qx * (6 * ax * t + 2 * bx) + qy * (6 * ay * t + 2 * by)
            if den > 1e-12:
                nt = t - (qx * dx + qy * dy) / den
                nt = 0.0 if nt < 0.0 else 1.0 if nt > 1.0 else nt
                nx = ((ax * nt + bx) * nt + cx) * nt + x0 - px
                ny = ((ay * nt + by) * nt + cy) * nt + y0 - py
                if nx * nx + ny * ny < qx * qx + qy * qy:
                    ts[i] = nt
        c1, c2 = _solve_controls(pts, ts)
        cubic = Cubic(p0, c1, c2, p3)

    # Cap handle lengths at 0.75 * arc_len.
    max_h = 0.75 * arc_len
    h1x, h1y = c1[0] - p0[0], c1[1] - p0[1]
    h1 = math.hypot(h1x, h1y)
    if h1 > max_h:
        s1 = max_h / h1
        h1x *= s1
        h1y *= s1
    h2x, h2y = c2[0] - p3[0], c2[1] - p3[1]
    h2 = math.hypot(h2x, h2y)
    if h2 > max_h:
        s2 = max_h / h2
        h2x *= s2
        h2y *= s2

    cubic = Cubic(p0, (p0[0] + h1x, p0[1] + h1y), (p3[0] + h2x, p3[1] + h2y), p3)

    # Shrink handles if the curve loops or cusps.
    for _ in range(30):
        if not _has_loop_or_cusp(cubic):
            break
        h1x *= 0.85
        h1y *= 0.85
        h2x *= 0.85
        h2y *= 0.85
        cubic = Cubic(p0, (p0[0] + h1x, p0[1] + h1y), (p3[0] + h2x, p3[1] + h2y), p3)

    if ratio < 0.08:
        w = _smoothstep(0.04, 0.08, ratio)
        return Cubic(p0, _lerp_pt(straight.c1, cubic.c1, w), _lerp_pt(straight.c2, cubic.c2, w), p3)
    return cubic


# -- editing ----------------------------------------------------------------


def bend_to(c: Cubic, x: float, y: float) -> Cubic:
    """Shift both controls equally so `at(0.5) == (x, y)`."""
    mx, my = c.at(0.5)
    dx = (4.0 / 3.0) * (x - mx)
    dy = (4.0 / 3.0) * (y - my)
    return Cubic(
        c.p0,
        (c.c1[0] + dx, c.c1[1] + dy),
        (c.c2[0] + dx, c.c2[1] + dy),
        c.p3,
    )


def move_end(c: Cubic, end: str, x: float, y: float) -> Cubic:
    """Move `p0` or `p3` to `(x, y)`, carrying the bend with the new chord."""
    if end == "p0":
        fixed = c.p3
        moving = c.p0
    elif end == "p3":
        fixed = c.p0
        moving = c.p3
    else:
        raise ValueError(f"end must be 'p0' or 'p3', got {end!r}")

    ovx = moving[0] - fixed[0]
    ovy = moving[1] - fixed[1]
    d2 = ovx * ovx + ovy * ovy
    if d2 <= 1e-24:
        return line((x, y), fixed) if end == "p0" else line(fixed, (x, y))

    nvx = x - fixed[0]
    nvy = y - fixed[1]
    wx = (nvx * ovx + nvy * ovy) / d2
    wy = (nvy * ovx - nvx * ovy) / d2

    def _xform(pt: Point) -> Point:
        dx = pt[0] - fixed[0]
        dy = pt[1] - fixed[1]
        return (fixed[0] + wx * dx - wy * dy, fixed[1] + wy * dx + wx * dy)

    nc1 = _xform(c.c1)
    nc2 = _xform(c.c2)
    return Cubic((x, y), nc1, nc2, fixed) if end == "p0" else Cubic(fixed, nc1, nc2, (x, y))


# -- turning & ring recognition ---------------------------------------------


def turning(path: Sequence[Point]) -> float:
    """Signed total turning in degrees after arc-length resampling.

    Positive is clockwise in image coordinates (y downwards).
    """
    if len(path) < 2:
        return 0.0

    min_x = max_x = path[0][0]
    min_y = max_y = path[0][1]
    total_len = 0.0
    px, py = path[0]
    for qx, qy in path[1:]:
        if qx < min_x:
            min_x = qx
        elif qx > max_x:
            max_x = qx
        if qy < min_y:
            min_y = qy
        elif qy > max_y:
            max_y = qy
        total_len += math.hypot(qx - px, qy - py)
        px, py = qx, qy

    diag = math.hypot(max_x - min_x, max_y - min_y)
    step = max(4.0, 0.03 * diag)
    if total_len < step:
        return 0.0

    n = max(2, round(total_len / step) + 1)
    pts = resample(path, n)
    if len(pts) < 3:
        return 0.0

    total_rad = 0.0
    vx = pts[1][0] - pts[0][0]
    vy = pts[1][1] - pts[0][1]
    for i in range(1, len(pts) - 1):
        nx = pts[i + 1][0] - pts[i][0]
        ny = pts[i + 1][1] - pts[i][1]
        if (vx * vx + vy * vy) > 1e-24 and (nx * nx + ny * ny) > 1e-24:
            total_rad += math.atan2(vx * ny - vy * nx, vx * nx + vy * ny)
        vx, vy = nx, ny
    return math.degrees(total_rad)


def _solve_4x4(a: list[list[float]], b: list[float]) -> list[float] | None:
    # Gaussian elimination with partial pivoting for 4x4 system.
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(4):
        piv = col
        best = abs(m[col][col])
        for row in range(col + 1, 4):
            val = abs(m[row][col])
            if val > best:
                best = val
                piv = row
        if best <= 1e-12:
            return None
        if piv != col:
            m[col], m[piv] = m[piv], m[col]
        inv = 1.0 / m[col][col]
        for row in range(col + 1, 4):
            factor = m[row][col] * inv
            for k in range(col, 5):
                m[row][k] -= factor * m[col][k]
    sol = [0.0] * 4
    for col in range(3, -1, -1):
        s = m[col][4]
        for k in range(col + 1, 4):
            s -= m[col][k] * sol[k]
        sol[col] = s / m[col][col]
    return sol


def _fit_loop_box(pts: Sequence[Point]) -> tuple[Point, Point]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    bx0, bx1 = min(xs), max(xs)
    by0, by1 = min(ys), max(ys)
    bw = bx1 - bx0
    bh = by1 - by0
    bbox = ((bx0, by0), (bx1, by1))
    if bw < 1.0 or bh < 1.0:
        return bbox

    cx0 = 0.5 * (bx0 + bx1)
    cy0 = 0.5 * (by0 + by1)

    # Bin by angle around bbox centre so overlaps do not bias weights or size.
    sums_x = [0.0] * 36
    sums_y = [0.0] * 36
    counts = [0] * 36
    scale_bin = 36.0 / (2.0 * math.pi)
    for x, y in pts:
        ang = math.atan2(y - cy0, x - cx0) + math.pi
        idx = int(ang * scale_bin) % 36
        sums_x[idx] += x
        sums_y[idx] += y
        counts[idx] += 1

    binned = [(sums_x[i] / counts[i], sums_y[i] / counts[i]) for i in range(36) if counts[i] > 0]
    if len(binned) < 6:
        return bbox

    # Fit A*u^2 + B*v^2 + C*u + D*v = 1 in centred, normalised coordinates.
    inv_u = 2.0 / bw
    inv_v = 2.0 / bh
    ata = [[0.0] * 4 for _ in range(4)]
    atb = [0.0] * 4
    for x, y in binned:
        u = (x - cx0) * inv_u
        v = (y - cy0) * inv_v
        row = (u * u, v * v, u, v)
        for r in range(4):
            atb[r] += row[r]
            for c in range(r, 4):
                ata[r][c] += row[r] * row[c]
    for r in range(4):
        for c in range(r):
            ata[r][c] = ata[c][r]

    sol = _solve_4x4(ata, atb)
    if sol is None:
        return bbox

    a_coef, b_coef, c_coef, d_coef = sol
    if a_coef <= 1e-6 or b_coef <= 1e-6:
        return bbox
    k = 1.0 + (c_coef * c_coef) / (4.0 * a_coef) + (d_coef * d_coef) / (4.0 * b_coef)
    if k <= 1e-6:
        return bbox

    uc = -c_coef / (2.0 * a_coef)
    vc = -d_coef / (2.0 * b_coef)
    ua = math.sqrt(k / a_coef)
    vb = math.sqrt(k / b_coef)

    cx = cx0 + uc / inv_u
    cy = cy0 + vc / inv_v
    rx = ua / inv_u
    ry = vb / inv_v
    ew = 2.0 * rx
    eh = 2.0 * ry

    dev = max(
        abs(ew - bw) / bw,
        abs(eh - bh) / bh,
        abs(cx - cx0) / bw,
        abs(cy - cy0) / bh,
    )
    if dev >= 0.15:
        return bbox

    # Smoothly fade from bbox to fitted ellipse across 15%..8% deviation so
    # crossing the 15% acceptance boundary never causes a sudden jump.
    w = _smoothstep(0.15, 0.08, dev)
    fit_box = ((cx - rx, cy - ry), (cx + rx, cy + ry))
    if w >= 1.0:
        return fit_box
    return (_lerp_pt(bbox[0], fit_box[0], w), _lerp_pt(bbox[1], fit_box[1], w))


class RingDraw:
    """Tracks one pointer drag and returns the ring's bounding corners."""

    def __init__(self, x: float, y: float) -> None:
        self._start: Point = (float(x), float(y))
        self._points: list[Point] = [self._start]
        self.looped: bool = False

    def to(self, x: float, y: float, square: bool = False) -> tuple[Point, Point]:
        pt = (float(x), float(y))
        lx, ly = self._points[-1]
        if math.hypot(pt[0] - lx, pt[1] - ly) >= 1.5:
            self._points.append(pt)
            path = self._points
        elif pt != (lx, ly):
            path = self._points + [pt]
        else:
            path = self._points

        sx, sy = self._start
        if square:
            dx, dy = pt[0] - sx, pt[1] - sy
            side = max(abs(dx), abs(dy))
            ex = sx + (side if dx >= 0.0 else -side)
            ey = sy + (side if dy >= 0.0 else -side)
            corner_box = (self._start, (ex, ey))
        else:
            corner_box = (self._start, pt)

        work = resample(path, 96) if len(path) > 96 else path
        if self.looped:
            amount = 1.0
        else:
            ang = abs(turning(work))
            if ang >= 200.0:
                self.looped = True
                amount = 1.0
            else:
                amount = _smoothstep(110.0, 200.0, ang)

        if amount <= 0.0:
            return corner_box

        cmin = (min(corner_box[0][0], corner_box[1][0]), min(corner_box[0][1], corner_box[1][1]))
        cmax = (max(corner_box[0][0], corner_box[1][0]), max(corner_box[0][1], corner_box[1][1]))
        lmin, lmax = _fit_loop_box(work)
        if square:
            lcx = 0.5 * (lmin[0] + lmax[0])
            lcy = 0.5 * (lmin[1] + lmax[1])
            rmean = 0.25 * ((lmax[0] - lmin[0]) + (lmax[1] - lmin[1]))
            lmin = (lcx - rmean, lcy - rmean)
            lmax = (lcx + rmean, lcy + rmean)

        if amount >= 1.0:
            return (lmin, lmax)
        return (_lerp_pt(cmin, lmin, amount), _lerp_pt(cmax, lmax, amount))
