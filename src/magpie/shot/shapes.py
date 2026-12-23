"""Pure-maths outlines and strokes for styled arrows and rings.

Every coordinate is in image pixels (y grows downwards). Output shapes are
closed simple polygons (or open polylines for `marker`), ready for cairo.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

from .curve import Cubic, Point

__all__ = [
    "STYLES",
    "LABELS",
    "Shape",
    "reach",
    "arrow",
    "ring_width",
    "ring",
    "spread",
]

STYLES = ("swoosh", "outline", "puffy", "marker", "plain")
LABELS = {
    "swoosh": "Classic swoosh",
    "outline": "White outline",
    "puffy": "Puffy 3D",
    "marker": "Marker",
    "plain": "Plain sharp",
}


@dataclass(frozen=True)
class Shape:
    """Geometry for one arrow or ring, ready to fill or stroke."""

    outline: tuple[tuple[Point, ...], ...]
    strokes: tuple[tuple[Point, ...], ...]
    width: float
    round: float


@dataclass(frozen=True)
class _StyleSpec:
    belly: float
    head_width: float
    head_length: float
    sweep: float
    edge_bow: float
    tail_width: float
    round: float
    ring_factor: float


_SPECS: dict[str, _StyleSpec] = {
    "swoosh": _StyleSpec(0.170, 0.36, 0.30, 0.11, 0.09, 0.000, 0.000, 1.15),
    "outline": _StyleSpec(0.115, 0.27, 0.25, 0.06, 0.00, 0.045, 0.000, 1.00),
    "puffy": _StyleSpec(0.075, 0.40, 0.32, 0.36, 0.10, 0.075, 0.028, 1.10),
    "marker": _StyleSpec(0.045, 0.24, 0.20, 0.00, 0.00, 0.000, 0.000, 0.70),
    "plain": _StyleSpec(0.085, 0.23, 0.24, 0.10, 0.03, 0.000, 0.000, 0.70),
}


def _get_spec(style: str) -> _StyleSpec:
    spec = _SPECS.get(style)
    if spec is None:
        raise ValueError(f"unknown style: {style!r}")
    return spec


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = (x - edge0) / (edge1 - edge0)
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


def _norm(dx: float, dy: float, fallback: Point = (1.0, 0.0)) -> Point:
    mag = math.hypot(dx, dy)
    if mag <= 1e-12:
        return fallback
    return (dx / mag, dy / mag)


def _rotate_toward(v: Point, target: Point, frac: float) -> Point:
    if frac <= 0.0:
        return v
    if frac >= 1.0:
        return target
    ang = math.atan2(v[0] * target[1] - v[1] * target[0], v[0] * target[0] + v[1] * target[1])
    step = ang * frac
    c = math.cos(step)
    s = math.sin(step)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c)


def reach(length: float, size: float = 1.0, unit: float = 1.0) -> float:
    """Effective length all arrow proportions scale from."""
    u = unit if unit > 0.0 else 1.0
    ell = length / u
    if ell < 60.0:
        eff = 60.0
    elif ell <= 250.0:
        eff = ell
    else:
        eff = 250.0 + 170.0 * (1.0 - math.exp(-(ell - 250.0) / 170.0))
    return eff * size * u


# -- segment crossing & polygon repair --------------------------------------


def _find_first_crossing(pts: list[Point], closed: bool) -> tuple[int, int, Point] | None:
    """Sweep-and-prune over x intervals to find the first crossing edges."""
    n_pts = len(pts)
    n_edges = n_pts if closed else n_pts - 1
    if n_edges < 3:
        return None
    edges = []
    for i in range(n_edges):
        a0 = pts[i]
        a1 = pts[(i + 1) % n_pts]
        x0, x1 = a0[0], a1[0]
        edges.append((x0 if x0 < x1 else x1, x0 if x0 > x1 else x1, i, a0, a1))
    edges.sort(key=lambda e: e[0])

    best_i = n_edges
    best_j = -1
    best_hit: Point | None = None

    for idx_a in range(n_edges):
        _, max_xa, i, a0, a1 = edges[idx_a]
        ay0, ay1 = a0[1], a1[1]
        min_ya = ay0 if ay0 < ay1 else ay1
        max_ya = ay0 if ay0 > ay1 else ay1
        ax0, ax1 = a0[0], a1[0]
        r_x, r_y = ax1 - ax0, ay1 - ay0

        for idx_b in range(idx_a + 1, n_edges):
            min_xb, _, j, b0, b1 = edges[idx_b]
            if min_xb > max_xa:
                break
            ii, jj = (i, j) if i < j else (j, i)
            if jj - ii <= 1 or (closed and ii == 0 and jj == n_edges - 1):
                continue
            by0, by1 = b0[1], b1[1]
            if (by0 if by0 > by1 else by1) < min_ya or (by0 if by0 < by1 else by1) > max_ya:
                continue
            s_x, s_y = b1[0] - b0[0], by1 - by0
            denom = r_x * s_y - r_y * s_x
            if -1e-12 <= denom <= 1e-12:
                continue
            qpx, qpy = b0[0] - ax0, by0 - ay0
            t = (qpx * s_y - qpy * s_x) / denom
            if not (0.0 < t < 1.0):
                continue
            u = (qpx * r_y - qpy * r_x) / denom
            if not (0.0 < u < 1.0):
                continue
            if ii < best_i or (ii == best_i and jj > best_j):
                best_i, best_j = ii, jj
                best_hit = (ax0 + t * r_x, ay0 + t * r_y)

    if best_hit is None:
        return None
    return (best_i, best_j, best_hit)


def _decross_polyline(pts: list[Point]) -> list[Point]:
    """Remove self-crossings from an open polyline while keeping its endpoints."""
    out = pts[:]
    for _ in range(32):
        found = _find_first_crossing(out, closed=False)
        if found is None:
            break
        i, j, hit = found
        out = out[: i + 1] + [hit] + out[j + 1 :]
    return out


def _signed_area(poly: list[Point]) -> float:
    area = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def _dedup_ring(pts: list[Point], eps: float) -> list[Point]:
    if not pts:
        return pts
    out: list[Point] = [pts[0]]
    eps2 = eps * eps
    for p in pts[1:]:
        if (p[0] - out[-1][0]) ** 2 + (p[1] - out[-1][1]) ** 2 > eps2:
            out.append(p)
    while len(out) > 1 and (out[-1][0] - out[0][0]) ** 2 + (out[-1][1] - out[0][1]) ** 2 <= eps2:
        out.pop()
    return out


def _remove_polygon_crossings(pts: list[Point], tip: Point, eps: float) -> list[Point]:
    """Split and keep the tip-bearing component if any closed-polygon edges cross."""
    poly = _dedup_ring(pts, eps)
    for _ in range(32):
        if len(poly) < 4:
            break
        found = _find_first_crossing(poly, closed=True)
        if found is None:
            break
        i, j, hit = found
        comp_a = _dedup_ring(poly[i + 1 : j + 1] + [hit], eps)
        comp_b = _dedup_ring(poly[: i + 1] + [hit] + poly[j + 1 :], eps)
        tip_in_a = any((p[0] - tip[0]) ** 2 + (p[1] - tip[1]) ** 2 <= eps * eps for p in comp_a)
        tip_in_b = any((p[0] - tip[0]) ** 2 + (p[1] - tip[1]) ** 2 <= eps * eps for p in comp_b)
        if tip_in_a and not tip_in_b:
            poly = comp_a
        elif tip_in_b and not tip_in_a:
            poly = comp_b
        else:
            poly = comp_a if abs(_signed_area(comp_a)) >= abs(_signed_area(comp_b)) else comp_b
    return poly


# -- arrow helpers ----------------------------------------------------------


def _quad_edge(p0: Point, p2: Point, bow: float, inward_ref: Point, n_seg: int) -> list[Point]:
    """Sample quadratic Bezier from p0 to p2 (excluding endpoints) bowed toward inward_ref."""
    if bow == 0.0 or n_seg <= 1:
        return []
    dx, dy = p2[0] - p0[0], p2[1] - p0[1]
    elen = math.hypot(dx, dy)
    if elen <= 1e-12:
        return []
    mx, my = 0.5 * (p0[0] + p2[0]), 0.5 * (p0[1] + p2[1])
    nx, ny = -dy / elen, dx / elen
    if nx * (inward_ref[0] - mx) + ny * (inward_ref[1] - my) < 0.0:
        nx, ny = -nx, -ny
    offset = 2.0 * bow * elen
    cx, cy = mx + offset * nx, my + offset * ny
    pts: list[Point] = []
    for k in range(1, n_seg):
        t = k / n_seg
        u = 1.0 - t
        pts.append((
            u * u * p0[0] + 2.0 * u * t * cx + t * t * p2[0],
            u * u * p0[1] + 2.0 * u * t * cy + t * t * p2[1],
        ))
    return pts


def _puffy_rear_edge(neck_side: Point, barb: Point, axis: Point, n_axis: Point,
                      side_sign: float, head_len: float, n_seg: int = 8) -> list[Point]:
    """Hooked rear edge from neck_side to barb that stays strictly behind front_edge."""
    out_x, out_y = side_sign * n_axis[0], side_sign * n_axis[1]
    perp_span = max(0.0, (barb[0] - neck_side[0]) * out_x + (barb[1] - neck_side[1]) * out_y)
    # Hug backwards along the neck before sweeping out to the barb so the barbs
    # stay long and hooked without crossing the bowed front edge.
    c1 = (
        neck_side[0] + 0.15 * head_len * axis[0] + 0.15 * perp_span * out_x,
        neck_side[1] + 0.15 * head_len * axis[1] + 0.15 * perp_span * out_y,
    )
    c2 = (
        barb[0] - 0.15 * perp_span * out_x,
        barb[1] - 0.15 * perp_span * out_y,
    )
    c = Cubic(neck_side, c1, c2, barb)
    return [c.at(k / n_seg) for k in range(1, n_seg)]


def _body_half_width(style: str, u: float, belly: float, tail_w: float) -> float:
    if style == "swoosh":
        if u <= 0.8:
            return 0.5 * belly * (math.sin(0.5 * math.pi * (u / 0.8)) ** 0.9)
        return 0.5 * belly * (1.0 - 0.07 * _smoothstep(0.8, 1.0, u))
    if style == "plain":
        return 0.5 * belly * (u ** 0.8)
    if style == "outline":
        if u < 0.7:
            return 0.5 * (tail_w + (belly - tail_w) * _smoothstep(0.0, 0.7, u))
        return 0.5 * belly
    return 0.5 * belly


def _smooth_limits(raw: list[float], ss: list[float]) -> list[float]:
    """Smooth curvature caps downward so limits never jump or exceed raw caps."""
    n = len(raw)
    if n < 2:
        return raw[:]
    slope = 0.15
    lim = raw[:]
    for i in range(1, n):
        lim[i] = min(lim[i], lim[i - 1] + slope * (ss[i] - ss[i - 1]))
    for i in range(n - 2, -1, -1):
        lim[i] = min(lim[i], lim[i + 1] + slope * (ss[i + 1] - ss[i]))
    for _ in range(3):
        nxt = lim[:]
        for i in range(1, n - 1):
            nxt[i] = min(raw[i], 0.25 * lim[i - 1] + 0.5 * lim[i] + 0.25 * lim[i + 1])
        lim = nxt
    return lim


def arrow(curve: Cubic, style: str, size: float = 1.0, unit: float = 1.0) -> Shape:
    """Build the outline polygon (or marker strokes) for a curved arrow."""
    spec = _get_spec(style)
    u_scale = unit if unit > 0.0 else 1.0

    # Build arc-length table for accurate walking along the cubic.
    m_table = 40
    ts_table = [i / m_table for i in range(m_table + 1)]
    pts_table = curve.flatten(m_table)
    cum_s = [0.0]
    total_len = bend = 0.0
    px, py = pts_table[0]
    ex = ey = 0.0
    for qx, qy in pts_table[1:]:
        fx, fy = qx - px, qy - py
        total_len += math.hypot(fx, fy)
        cum_s.append(total_len)
        bend += abs(math.atan2(ex * fy - ey * fx, ex * fx + ey * fy))
        px, py, ex, ey = qx, qy, fx, fy

    if total_len <= 1e-9:
        return Shape(outline=(), strokes=(), width=0.0, round=0.0)

    def at_s(s: float) -> tuple[Point, Point]:
        if s <= 0.0:
            return (curve.p0, curve.tangent(0.0))
        if s >= total_len:
            return (curve.p3, curve.tangent(1.0))
        idx = bisect.bisect_right(cum_s, s) - 1
        if idx >= m_table:
            idx = m_table - 1
        seg = cum_s[idx + 1] - cum_s[idx]
        frac = (s - cum_s[idx]) / seg if seg > 1e-12 else 0.0
        t = ts_table[idx] + frac * (ts_table[idx + 1] - ts_table[idx])
        return (curve.at(t), curve.tangent(t))

    r_eff = reach(total_len, size, u_scale)
    head_len = spec.head_length * r_eff
    if head_len > 0.6 * total_len:
        r_eff *= (0.6 * total_len) / head_len
        head_len = 0.6 * total_len

    belly = spec.belly * r_eff
    head_w = spec.head_width * r_eff
    tail_w = spec.tail_width * r_eff
    round_r = spec.round * r_eff
    sweep_len = spec.sweep * head_len

    s_neck = total_len - head_len
    neck_pt, _ = at_s(s_neck)
    raw_tip = curve.p3
    axis = _norm(raw_tip[0] - neck_pt[0], raw_tip[1] - neck_pt[1], fallback=curve.tangent(1.0))
    n_axis = (-axis[1], axis[0])

    # As many pieces as the bend needs to stay within a fifth of a pixel of the curve:
    # every point is paid for again in each layer, on every pointer move.
    n_body = max(16, min(64, math.ceil(math.sqrt(total_len / u_scale * bend / (8 * 0.2)))))

    if style == "marker":
        body_pts = [curve.p0]
        for i in range(1, n_body):
            body_pts.append(at_s(total_len * i / n_body)[0])
        body_pts.append(raw_tip)
        barb_pos = (neck_pt[0] + 0.5 * head_w * n_axis[0], neck_pt[1] + 0.5 * head_w * n_axis[1])
        barb_neg = (neck_pt[0] - 0.5 * head_w * n_axis[0], neck_pt[1] - 0.5 * head_w * n_axis[1])
        e_pos = _quad_edge(barb_pos, raw_tip, 0.04, neck_pt, 8)
        e_neg = _quad_edge(raw_tip, barb_neg, 0.04, neck_pt, 8)
        head_stroke = tuple([barb_pos] + e_pos + [raw_tip] + e_neg + [barb_neg])
        return Shape(outline=(), strokes=(tuple(body_pts), head_stroke), width=belly, round=0.0)

    if style == "puffy":
        s_start = min(round_r, 0.5 * s_neck)
        tip = (raw_tip[0] - round_r * axis[0], raw_tip[1] - round_r * axis[1])
        eff_belly = max(1e-6 * u_scale, belly - 2.0 * round_r)
        eff_tail = max(1e-6 * u_scale, tail_w - 2.0 * round_r)
        eff_head_w = max(1e-6 * u_scale, head_w - 2.0 * round_r)
    else:
        s_start = 0.0
        tip = raw_tip
        eff_belly = belly
        eff_tail = tail_w
        eff_head_w = head_w

    ss: list[float] = []
    pts: list[Point] = []
    dirs: list[Point] = []
    hws: list[float] = []
    span = s_neck - s_start
    for i in range(n_body + 1):
        u = i / n_body
        s = s_start + span * u
        pt, tan = at_s(s)
        if u > 0.85:
            tan = _rotate_toward(tan, axis, _smoothstep(0.85, 1.0, u))
        ss.append(s)
        pts.append(pt)
        dirs.append(tan)
        hws.append(_body_half_width(style, u, eff_belly, eff_tail))

    # Curvature limit on the inner side of bends (half-width <= 0.9 * radius).
    raw_pos = hws[:]
    raw_neg = hws[:]
    m = len(pts)
    for i in range(m):
        i0 = 0 if i == 0 else i - 1
        i1 = m - 1 if i == m - 1 else i + 1
        ds = ss[i1] - ss[i0]
        if ds <= 1e-9:
            continue
        d0, d1 = dirs[i0], dirs[i1]
        dtheta = math.atan2(d0[0] * d1[1] - d0[1] * d1[0], d0[0] * d1[0] + d0[1] * d1[1])
        kappa = dtheta / ds
        if kappa > 1e-9:
            raw_pos[i] = min(raw_pos[i], 0.9 / kappa)
        elif kappa < -1e-9:
            raw_neg[i] = min(raw_neg[i], 0.9 / (-kappa))

    # Most arrows are nowhere near that limit, and then the sides cannot fold either.
    capped_pos, capped_neg = raw_pos != hws, raw_neg != hws
    lim_pos = _smooth_limits(raw_pos, ss) if capped_pos else hws
    lim_neg = _smooth_limits(raw_neg, ss) if capped_neg else hws

    side_pos: list[Point] = []
    side_neg: list[Point] = []
    for i in range(m):
        px, py = pts[i]
        nx, ny = -dirs[i][1], dirs[i][0]
        side_pos.append((px + lim_pos[i] * nx, py + lim_pos[i] * ny))
        side_neg.append((px - lim_neg[i] * nx, py - lim_neg[i] * ny))

    if capped_pos:
        side_pos = _decross_polyline(side_pos)
    if capped_neg:
        side_neg = _decross_polyline(side_neg)

    # Head geometry.
    barb_c = (neck_pt[0] - sweep_len * axis[0], neck_pt[1] - sweep_len * axis[1])
    barb_pos = (barb_c[0] + 0.5 * eff_head_w * n_axis[0], barb_c[1] + 0.5 * eff_head_w * n_axis[1])
    barb_neg = (barb_c[0] - 0.5 * eff_head_w * n_axis[0], barb_c[1] - 0.5 * eff_head_w * n_axis[1])

    if style == "puffy":
        rear_pos = _puffy_rear_edge(side_pos[-1], barb_pos, axis, n_axis, 1.0, head_len, 8)
        rear_neg = list(reversed(_puffy_rear_edge(side_neg[-1], barb_neg, axis, n_axis, -1.0, head_len, 8)))
    else:
        rear_pos = []
        rear_neg = []

    n_front = 6 if spec.edge_bow > 0.0 else 1
    front_pos = _quad_edge(barb_pos, tip, spec.edge_bow, neck_pt, n_front)
    front_neg = _quad_edge(tip, barb_neg, spec.edge_bow, neck_pt, n_front)

    tail_cap: list[Point] = []
    if style == "outline" and eff_tail > 0.0:
        r_tail = 0.5 * eff_tail
        t0 = dirs[0]
        ang_neg = math.atan2(t0[0], -t0[1])  # angle of -N0
        for k in range(1, 8):
            ang = ang_neg - math.pi * (k / 8.0)
            tail_cap.append((pts[0][0] + r_tail * math.cos(ang), pts[0][1] + r_tail * math.sin(ang)))

    poly = (
        side_pos
        + rear_pos
        + [barb_pos]
        + front_pos
        + [tip]
        + front_neg
        + [barb_neg]
        + rear_neg
        + list(reversed(side_neg))
        + tail_cap
    )
    eps = 1e-6 * u_scale
    poly = _remove_polygon_crossings(poly, tip, eps)

    return Shape(
        outline=(tuple(poly),),
        strokes=(),
        width=belly,
        round=round_r if style == "puffy" else 0.0,
    )


# -- rings ------------------------------------------------------------------


def ring_width(w: float, h: float, style: str, size: float = 1.0, unit: float = 1.0) -> float:
    """Ring stroke thickness in pixels, clamped to 35% of the smaller box side."""
    spec = _get_spec(style)
    u = unit if unit > 0.0 else 1.0
    aw, ah = abs(w), abs(h)
    small = min(aw, ah)
    if small < u:
        d = max(aw, ah) / u * 0.5
    else:
        d = math.sqrt(aw * ah) / u
    t = 0.075 * d
    if t < 4.0:
        base = 4.0
    elif t <= 14.0:
        base = t
    else:
        base = 14.0 + 10.0 * (1.0 - math.exp(-(t - 14.0) / 10.0))
    raw = base * spec.ring_factor * size * u
    return min(raw, 0.35 * small)


def ring(x: float, y: float, w: float, h: float, style: str, size: float = 1.0, unit: float = 1.0) -> Shape:
    """Build the outline polygons (or marker stroke) for a ring centred on the box."""
    _get_spec(style)
    u = unit if unit > 0.0 else 1.0
    aw, ah = abs(w), abs(h)
    cx = x + 0.5 * w
    cy = y + 0.5 * h
    rx = 0.5 * aw
    ry = 0.5 * ah
    rw = ring_width(aw, ah, style, size, unit)

    if style == "marker":
        # Starts around -110 deg (just left of top), runs 385 deg clockwise.
        n_pts = max(96, min(240, round(2.2 * math.sqrt(max(rx, ry) / u) * 3)))
        start_deg = -110.0
        sweep_deg = 385.0
        pts: list[Point] = []
        for i in range(n_pts + 1):
            frac = i / n_pts
            deg = start_deg + sweep_deg * frac
            theta = math.radians(deg)
            wobble = 0.010 * math.sin(2.0 * theta + 0.7) + 0.005 * math.sin(5.0 * theta - 1.2)
            drift = 0.9 * rw * _smoothstep(230.0, 385.0, sweep_deg * frac)
            px = cx + (rx * (1.0 + wobble) + drift) * math.cos(theta)
            py = cy + (ry * (1.0 + wobble) + drift) * math.sin(theta)
            pts.append((px, py))
        return Shape(outline=(), strokes=(tuple(pts),), width=rw, round=0.0)

    # Enough corners that no side is further than a tenth of a pixel from the curve.
    n_seg = max(48, min(240, math.ceil(math.pi / math.sqrt(0.2 * u / max(u, rx, ry)))))
    round_r = 0.25 * rw if style == "puffy" else 0.0
    inset = round_r
    outer: list[Point] = []
    inner: list[Point] = []

    if style == "swoosh":
        # Thickest at lower-left (3*pi/4 in y-down), thinnest at upper-right (-pi/4).
        peak_ang = 0.75 * math.pi
        for i in range(n_seg):
            theta = 2.0 * math.pi * i / n_seg
            ct = math.cos(theta)
            st = math.sin(theta)
            local_w = rw * (0.90 + 0.35 * math.cos(theta - peak_ang))
            half = 0.5 * local_w
            outer.append((cx + (rx + half) * ct, cy + (ry + half) * st))
        for i in range(n_seg - 1, -1, -1):
            theta = 2.0 * math.pi * i / n_seg
            ct = math.cos(theta)
            st = math.sin(theta)
            local_w = rw * (0.90 + 0.35 * math.cos(theta - peak_ang))
            half = 0.5 * local_w
            inner.append((cx + max(0.0, rx - half) * ct, cy + max(0.0, ry - half) * st))
    else:
        orx = rx + 0.5 * rw - inset
        ory = ry + 0.5 * rw - inset
        irx = max(0.0, rx - 0.5 * rw + inset)
        iry = max(0.0, ry - 0.5 * rw + inset)
        for i in range(n_seg):
            theta = 2.0 * math.pi * i / n_seg
            outer.append((cx + orx * math.cos(theta), cy + ory * math.sin(theta)))
        for i in range(n_seg - 1, -1, -1):
            theta = 2.0 * math.pi * i / n_seg
            inner.append((cx + irx * math.cos(theta), cy + iry * math.sin(theta)))

    return Shape(outline=(tuple(outer), tuple(inner)), strokes=(), width=rw, round=round_r)


# -- growing an outline -----------------------------------------------------


def spread(polygon: tuple[Point, ...], round_corners: bool = False,
           limit: float = 4.5) -> list[tuple[float, float, float, float]]:
    """The outline as (x, y, dx, dy): moved by d along (dx, dy) it is grown by d.

    Edges, shadows and highlights are all the same outline a bit bigger. Working the
    directions out once and filling is several times cheaper than letting cairo
    stroke round the shape for every layer. Corners come out as points up to `limit`
    (or as arcs); at an inward corner the path runs through the corner itself, so a
    non-zero fill has no holes there. An outline has its body on the same side all
    the way round, and a ring's hole runs the other way, so it grows inwards.
    """
    n = len(polygon)
    if n < 3:
        return []
    side = 1.0 if _signed_area(list(polygon)) > 0 else -1.0
    normals: list[Point] = []
    ax, ay = polygon[-1]
    for x, y in polygon:                    # normals[i] belongs to the edge ending at i
        ex, ey = x - ax, y - ay
        size = math.hypot(ex, ey) or 1.0
        normals.append((side * ey / size, -side * ex / size))
        ax, ay = x, y
    out: list[tuple[float, float, float, float]] = []
    for i, (x, y) in enumerate(polygon):
        (ux, uy), (vx, vy) = normals[i], normals[(i + 1) % n]
        dot = ux * vx + uy * vy
        if dot > 0.94:                      # a curve's next step, under 20 degrees
            f = 1.0 / (1.0 + dot)
            out.append((x, y, (ux + vx) * f, (uy + vy) * f))
            continue
        turn = side * (ux * vy - uy * vx)
        if turn < 0:
            out += ((x, y, ux, uy), (x, y, 0.0, 0.0), (x, y, vx, vy))
        elif round_corners:
            angle = math.atan2(ux * vy - uy * vx, dot)
            steps = max(2, math.ceil(abs(angle) / 0.35))
            for k in range(steps + 1):
                c, s = math.cos(angle * k / steps), math.sin(angle * k / steps)
                out.append((x, y, ux * c - uy * s, ux * s + uy * c))
        elif 2.0 / max(1e-9, 1.0 + dot) <= limit * limit:
            f = 1.0 / (1.0 + dot)
            out.append((x, y, (ux + vx) * f, (uy + vy) * f))
        else:
            out += ((x, y, ux, uy), (x, y, vx, vy))
    return out
