"""Tests for exact gallery geometry in magpie.wall."""

from __future__ import annotations

import random
import time

import pytest

from magpie.wall import Box, Head, Key, Layout, even, fit, justify


def _slow_visible(boxes: list[Box], top: int, bottom: int) -> tuple[int, int]:
    n = len(boxes)
    if bottom <= top:
        return (n, n)
    hits = [i for i, (_, y, _, h) in enumerate(boxes) if y < bottom and y + h > top]
    if not hits:
        return (n, n)
    return (hits[0], hits[-1] + 1)


def _group_rows(boxes: list[Box]) -> list[list[tuple[int, Box]]]:
    rows: list[list[tuple[int, Box]]] = []
    for idx, box in enumerate(boxes):
        if not rows or box[1] != rows[-1][0][1][1]:
            rows.append([(idx, box)])
        else:
            rows[-1].append((idx, box))
    return rows


def test_empty_layouts_and_queries() -> None:
    for layout in (justify([], 1200, 180, 8), even(0, 1200, 56, 4, least=200)):
        assert layout.width == 1200
        assert layout.height == 0
        assert layout.boxes == []
        assert layout.heads == []
        assert layout.visible(0, 500) == (0, 0)
        assert layout.month_at(0) is None
        with pytest.raises(ValueError):
            layout.month_y((2025, 1))
        with pytest.raises(IndexError):
            layout.beside(0, 1, 0)


def test_mismatched_months_length_raises() -> None:
    with pytest.raises(ValueError):
        justify([(160, 100), (100, 100)], 800, 180, 8, months=[(2025, 3)])
    with pytest.raises(ValueError):
        even(2, 800, 180, 8, least=200, months=[(2025, 3)])


def test_justify_zero_shape_matches_sixteen_ten() -> None:
    a = justify([(0, 0), (0, 0), (0, 0)], 1000, 200, 10)
    b = justify([(160, 100), (320, 200), (16, 10)], 1000, 200, 10)
    assert a == b


def test_justify_clamps_extreme_ratios() -> None:
    # Narrow 1:5 clamps to 0.62; wide 10:1 clamps to 3.4.
    clamped = justify([(100, 500), (1000, 100)], 1000, 200, 10, narrow=0.62, wide=3.4)
    exact = justify([(62, 100), (340, 100)], 1000, 200, 10, narrow=0.62, wide=3.4)
    assert clamped == exact


def test_justify_greedy_picks_height_closer_to_target() -> None:
    # With width=1000, target=200, gap=0:
    # First 3 squares (ratio sum 3.0) give height 333.3 (133.3 above target).
    # Adding 4th square (sum 4.0) gives 250.0, adding 5th (sum 5.0) gives 200.0 (exact).
    # Now compare 5th vs 6th: 5 squares -> 200.0, 6 squares -> 166.7; stays at 5.
    five = justify([(100, 100)] * 6, 1000, 200, 0)
    rows = _group_rows(five.boxes)
    assert len(rows[0]) == 5
    assert rows[0][0][1][3] == 200

    # With 4 items of ratio 1.0 (sum 4.0 -> h=250, +50) and 5th of ratio 2.0 (sum 6.0 -> h=166.7, -33.3),
    # 166.7 is closer to 200 than 250, so the 5th item is included in the first row.
    shapes = [(100, 100)] * 4 + [(200, 100)]
    included = justify(shapes, 1000, 200, 0)
    assert len(_group_rows(included.boxes)) == 1
    assert included.boxes[0][3] == 167


def test_justify_single_wide_tile_below_target() -> None:
    # Single 3.4:1 tile at width=1000 gives height 1000/3.4 = 294 < target=400.
    layout = justify([(3400, 1000), (100, 100)], 1000, 400, 10)
    assert layout.boxes[0] == (0, 0, 1000, 294)
    assert layout.boxes[1][1] == 294 + 10


def test_justify_last_row_stretch_threshold_115_percent() -> None:
    # Width=1000, target=200, gap=0.
    # Two 2.2:1 tiles give sum ratio 4.4 -> stretch height = 1000/4.4 = 227.27 <= 1.15 * 200 (230) -> stretched.
    stretched = justify([(220, 100), (220, 100)], 1000, 200, 0)
    assert stretched.boxes == [(0, 0, 500, 227), (500, 0, 500, 227)]

    # Two 2.1:1 tiles give sum ratio 4.2 -> stretch height = 1000/4.2 = 238.1 > 230 -> left-aligned at height 200.
    left = justify([(210, 100), (210, 100)], 1000, 200, 0)
    assert left.boxes == [(0, 0, 420, 200), (420, 0, 420, 200)]


def test_justify_spreads_rounding_error_exactly() -> None:
    # Seven equal tiles across 1000 px with gap 0: ideal width = 1000/7 = 142.857.
    layout = justify([(100, 100)] * 7, 1000, 143, 0)
    widths = [b[2] for b in layout.boxes]
    assert sum(widths) == 1000
    assert all(w in (142, 143) for w in widths)
    assert all(abs(w - 1000 / 7) <= 1.0 for w in widths)


def test_justify_months_and_headings_spacing() -> None:
    shapes = [(200, 100), (200, 100), (100, 100)]
    months: list[Key] = [(2025, 5), (2025, 5), (2025, 4)]

    with_head = justify(shapes, 600, 150, 10, months=months, head=32)
    assert with_head.heads == [
        Head(key=(2025, 5), y=0, first=0, count=2),
        Head(key=(2025, 4), y=190, first=2, count=1),
    ]
    # Month 1: head 0..32, row 32..172 (2 tiles of ratio 2.0 across 590px -> 147.5 -> 148).
    # Wait: (600 - 10) / 4.0 = 147.5 -> round(147.5) = 148, so bottom = 32 + 148 = 180? No, wait:
    # round(147.5) is 148 in Python, wait why 182? Let's check:
    # Item 0 alone: 600/2 = 300. Adding item 1: (600-10)/4 = 147.5 (< 150).
    # 150 - 147.5 = 2.5 < 300 - 150 = 150 -> includes item 1, row_h = round(147.5) = 148.
    # Month 1 ends at 32 + 148 = 180; gap 10 -> Month 2 head at 190!
    assert with_head.heads[1].y == 190
    assert with_head.boxes[0][1] == 32
    assert with_head.boxes[1][1] == 32
    assert with_head.boxes[2][1] == 190 + 32
    # Month 2 has 1 square tile -> stretch 600 > 1.15*150, so left-aligned height 150.
    assert with_head.boxes[2] == (0, 222, 150, 150)
    assert with_head.height == 222 + 150

    no_head = justify(shapes, 600, 150, 10, months=months, head=0)
    assert no_head.heads == [
        Head(key=(2025, 5), y=0, first=0, count=2),
        Head(key=(2025, 4), y=158, first=2, count=1),
    ]
    assert no_head.boxes[0][1] == 0
    assert no_head.boxes[2][1] == 158
    assert no_head.height == 158 + 150


def test_even_plain_list() -> None:
    layout = even(5, 640, 56, 0)
    assert layout.heads == []
    assert layout.height == 280
    assert layout.boxes == [
        (0, 0, 640, 56),
        (0, 56, 640, 56),
        (0, 112, 640, 56),
        (0, 168, 640, 56),
        (0, 224, 640, 56),
    ]


def test_even_grid_columns_and_months() -> None:
    # (1003 + 8) // (200 + 8) = 1011 // 208 = 4 columns.
    # Usable = 1003 - 3 * 8 = 979 -> 245, 245, 245, 244.
    months: list[Key] = [(2025, 6)] * 5 + [(2025, 5)] * 2
    layout = even(7, 1003, 120, 8, least=200, months=months, head=28)

    assert layout.heads == [
        Head(key=(2025, 6), y=0, first=0, count=5),
        Head(key=(2025, 5), y=284, first=5, count=2),
    ]
    # Month 1: head 0..28, row0 28..148, gap 8, row1 156..276, gap 8 -> head2 at 284.
    # Month 2: head 284..312, row0 312..432 -> height 432.
    assert layout.height == 432

    # Same column keeps exact same x and w across all rows and months.
    assert layout.boxes[0] == (0, 28, 245, 120)
    assert layout.boxes[3] == (245 + 8 + 245 + 8 + 245 + 8, 28, 244, 120)
    assert layout.boxes[3][0] + layout.boxes[3][2] == 1003
    assert layout.boxes[4] == (0, 156, 245, 120)
    assert layout.boxes[5] == (0, 312, 245, 120)
    assert layout.boxes[6] == (253, 312, 245, 120)


def test_fit_rules() -> None:
    assert fit((0, 0), 320, 180) == (0, 0, 320, 180)
    # Never enlarged beyond its own pixels.
    assert fit((48, 32), 200, 180) == (76, 74, 48, 32)
    # Snaps side within 1 px to avoid hairline letterbox gap.
    assert fit((1600, 900), 321, 180) == (0, 0, 321, 180)
    # Extreme narrow centered on neutral tile.
    assert fit((100, 1000), 112, 180) == (47, 0, 18, 180)
    # Extreme wide centered on neutral tile, always at least 1x1.
    assert fit((10000, 1), 300, 180) == (0, 89, 300, 1)


def test_layout_visible_month_queries_and_beside() -> None:
    # Build 3 rows across 2 months with a gap and heading in between:
    # Row 0 (idx 0, 1, 2): y=24..124, centres at 50, 200, 450
    # Row 1 (idx 3, 4):    y=132..232, centres at 150, 450
    # Head 2 at y=240..264
    # Row 2 (idx 5, 6, 7): y=264..364, centres at 55, 210, 450
    months: list[Key] = [(2025, 2)] * 5 + [(2025, 1)] * 3
    boxes: list[Box] = [
        (0, 24, 100, 100), (108, 24, 184, 100), (300, 24, 300, 100),
        (0, 132, 300, 100), (308, 132, 292, 100),
        (0, 264, 110, 100), (118, 264, 184, 100), (310, 264, 290, 100),
    ]
    heads = [Head((2025, 2), 0, 0, 5), Head((2025, 1), 240, 5, 3)]
    layout = Layout(width=600, height=364, boxes=boxes, heads=heads)

    assert layout.y_of(0) == 24
    assert layout.y_of(6) == 264
    assert layout.month_y((2025, 2)) == 0
    assert layout.month_y((2025, 1)) == 240
    with pytest.raises(ValueError):
        layout.month_y((2024, 12))

    assert layout.month_at(-20) == (2025, 2)
    assert layout.month_at(0) == (2025, 2)
    assert layout.month_at(239) == (2025, 2)
    assert layout.month_at(240) == (2025, 1)
    assert layout.month_at(500) == (2025, 1)

    assert layout.visible(0, 24) == (8, 8)
    assert layout.visible(124, 132) == (8, 8)
    assert layout.visible(232, 264) == (8, 8)
    assert layout.visible(100, 100) == (8, 8)
    assert layout.visible(123, 133) == (0, 5)
    assert layout.visible(232, 265) == (5, 8)

    # Horizontal clamping.
    assert layout.beside(0, -1, 0) == 0
    assert layout.beside(0, 1, 0) == 1
    assert layout.beside(7, 1, 0) == 7

    # Vertical movement crosses heading and remembers original horizontal centre.
    # Item 0 (centre 50) -> dy=1 goes to item 3 (centre 150) -> dy=1 would aim at 50 (not 150!),
    # landing on item 5 (centre 55) rather than item 6 (centre 210).
    assert layout.beside(0, 0, 1) == 3
    assert layout.beside(0, 0, 2) == 5
    # Verify single step from 3 goes to 5 (centre 55 vs 210), and from 1 (centre 200) -> 3 -> 6.
    assert layout.beside(1, 0, 1) == 3
    assert layout.beside(1, 0, 2) == 6
    assert layout.beside(0, 0, -1) == 0
    assert layout.beside(7, 0, 1) == 7


def _make_bird_gallery_shapes(seed: int, count: int) -> tuple[list[tuple[int, int]], list[Key]]:
    rng = random.Random(seed)
    shapes: list[tuple[int, int]] = []
    # Mix ratios from 0.18 to 29.0 with median 1.6 (half <= 1.6, half >= 1.6).
    for i in range(count):
        if i == 0:
            ratio = 0.18
        elif i == 1:
            ratio = 29.0
        elif i % 2 == 0:
            # 0.18..1.6 concentrated near 1.6
            ratio = 0.18 + (1.6 - 0.18) * (rng.random() ** 0.35)
        else:
            # 1.6..29.0 concentrated near 1.6
            ratio = 1.6 + (29.0 - 1.6) * (rng.random() ** 4.0)
        base = rng.randint(400, 1600)
        w = max(1, round(base * ratio))
        h = base
        shapes.append((w, h))
    rng.shuffle(shapes)

    months: list[Key] = []
    per_month, rem = divmod(count, 53)
    year, month = 2025, 12
    for m_idx in range(53):
        n_items = per_month + (1 if m_idx < rem else 0)
        months.extend([(year, month)] * n_items)
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return shapes, months


def test_large_gallery_invariants_and_speed() -> None:
    shapes, months = _make_bird_gallery_shapes(seed=2025, count=3200)
    ratios_sorted = sorted(w / h for w, h in shapes)
    assert ratios_sorted[0] <= 0.19
    assert ratios_sorted[-1] >= 28.0
    assert 1.55 <= ratios_sorted[len(ratios_sorted) // 2] <= 1.65

    target = 180
    gap = 8
    head_h = 32
    narrow = 0.62
    wide = 3.4

    for width in (1720, 1377, 1104):
        t0 = time.perf_counter()
        layout = justify(shapes, width, target, gap, months=months, head=head_h, narrow=narrow, wide=wide)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 25.0, f"justify took {elapsed_ms:.2f} ms at width={width}"

        assert len(layout.boxes) == 3200
        assert len(layout.heads) == 53

        # Month headings and month_at(month_y(k)) == k.
        for head in layout.heads:
            assert layout.month_y(head.key) == head.y
            assert layout.month_at(head.y) == head.key

        # Order, non-overlap, bounds, row fill and height invariants.
        month_last_idx = {h.first + h.count - 1 for h in layout.heads}
        rows = _group_rows(layout.boxes)
        prev_bottom = -gap
        head_idx = 0

        for row in rows:
            row_y = row[0][1][1]
            row_h = row[0][1][3]
            if head_idx < len(layout.heads) and row[0][0] == layout.heads[head_idx].first:
                head = layout.heads[head_idx]
                assert head.y == prev_bottom + gap
                assert row_y == head.y + head_h
                head_idx += 1
            else:
                assert row_y == prev_bottom + gap

            prev_x_end = -gap
            for idx, (bx, by, bw, bh) in row:
                assert by == row_y
                assert bh == row_h
                assert bw >= 1 and bh >= 1
                assert bx == prev_x_end + gap
                assert bx + bw <= width
                prev_x_end = bx + bw
            prev_bottom = row_y + row_h

            last_idx = row[-1][0]
            is_month_last = last_idx in month_last_idx
            last_box = row[-1][1]
            is_full = last_box[0] + last_box[2] == width
            if not is_month_last:
                assert is_full
            if is_full:
                # Full row: check ideal-width tolerance and height bounds for ordinary rows.
                row_ratios = [min(wide, max(narrow, shapes[idx][0] / shapes[idx][1])) for idx, _ in row]
                avail = width - (len(row) - 1) * gap
                total_r = sum(row_ratios)
                for (idx, (_, _, bw, _)), r in zip(row, row_ratios):
                    ideal_w = avail * (r / total_r)
                    assert abs(bw - ideal_w) <= 1.0
                if not (len(row) == 1 and row_ratios[0] >= wide - 1e-9):
                    assert 0.6 * target <= row_h <= 1.6 * target

        assert prev_bottom == layout.height

        # visible agrees with slow reference across a sweep.
        for top in range(-50, layout.height + 100, 317):
            bottom = top + 640
            assert layout.visible(top, bottom) == _slow_visible(layout.boxes, top, bottom)

        # Arrow down then up from every 50th item (outside the very last row) returns to start row.
        last_row_y = rows[-1][0][1][1]
        for idx in range(0, 3200, 50):
            if layout.y_of(idx) == last_row_y:
                continue
            down = layout.beside(idx, 0, 1)
            assert layout.y_of(down) > layout.y_of(idx)
            up = layout.beside(down, 0, -1)
            assert layout.y_of(up) == layout.y_of(idx)
