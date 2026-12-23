"""Exact pixel geometry for scrolling galleries.

QML list and grid views estimate content height from a delegate sample, so
scrubbing a date slider across 3,200 pictures of mixed aspect ratios drifts and
jumps. Computing every box once in whole device pixels keeps scrolling exact,
headings anchored, and visibility queries logarithmic.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from operator import itemgetter

__all__ = ["Box", "Key", "Head", "Layout", "justify", "even", "fit"]

Box = tuple[int, int, int, int]
Key = tuple[int, int]

_box_top = itemgetter(1)


def _box_bottom(box: Box) -> int:
    return box[1] + box[3]


def _head_y(head: Head) -> int:
    return head.y


@dataclass(frozen=True)
class Head:
    key: Key
    y: int
    first: int
    count: int


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    boxes: list[Box]
    heads: list[Head]

    def visible(self, top: int, bottom: int) -> tuple[int, int]:
        """Half-open index range [first, last) of boxes touching top..bottom."""
        n = len(self.boxes)
        if n == 0 or bottom <= top:
            return (n, n)
        first = bisect_right(self.boxes, top, key=_box_bottom)
        last = bisect_left(self.boxes, bottom, lo=first, key=_box_top)
        if first >= last:
            return (n, n)
        return (first, last)

    def y_of(self, index: int) -> int:
        return self.boxes[index][1]

    def month_y(self, key: Key) -> int:
        for head in self.heads:
            if head.key == key:
                return head.y
        raise ValueError(f"unknown month: {key!r}")

    def month_at(self, y: int) -> Key | None:
        if not self.heads:
            return None
        if y < self.heads[0].y:
            return self.heads[0].key
        idx = bisect_right(self.heads, y, key=_head_y)
        return self.heads[idx - 1].key

    def beside(self, index: int, dx: int, dy: int) -> int:
        """Step horizontally by dx and vertically by dy rows, keeping original x centre."""
        n = len(self.boxes)
        if not (0 <= index < n):
            raise IndexError(index)
        cur = index
        if dx != 0:
            cur = max(0, min(n - 1, cur + dx))
        if dy == 0:
            return cur

        bx, _, bw, _ = self.boxes[cur]
        target_cx2 = 2 * bx + bw
        step = 1 if dy > 0 else -1

        for _ in range(abs(dy)):
            cur_y = self.boxes[cur][1]
            if step > 0:
                r_end = bisect_right(self.boxes, cur_y, lo=cur, key=_box_top)
                if r_end >= n:
                    break
                next_y = self.boxes[r_end][1]
                t_start = r_end
                t_end = bisect_right(self.boxes, next_y, lo=r_end, key=_box_top)
            else:
                r_start = bisect_left(self.boxes, cur_y, hi=cur + 1, key=_box_top)
                if r_start <= 0:
                    break
                prev_y = self.boxes[r_start - 1][1]
                t_start = bisect_left(self.boxes, prev_y, hi=r_start, key=_box_top)
                t_end = r_start

            cur = min(
                range(t_start, t_end),
                key=lambda i: abs((2 * self.boxes[i][0] + self.boxes[i][2]) - target_cx2),
            )

        return cur


def justify(
    shapes: Sequence[tuple[int, int]],
    width: int,
    target: int,
    gap: int,
    months: Sequence[Key] | None = None,
    head: int = 0,
    narrow: float = 0.62,
    wide: float = 3.4,
) -> Layout:
    """Pack pictures into uniform-height rows that fill `width`."""
    n = len(shapes)
    if months is not None and len(months) != n:
        raise ValueError(f"months length ({len(months)}) does not match shapes ({n})")
    if n == 0:
        return Layout(width=width, height=0, boxes=[], heads=[])

    default_ratio = min(wide, max(narrow, 1.6))
    ratios = [
        min(wide, max(narrow, sw / sh)) if sw > 0 and sh > 0 else default_ratio
        for sw, sh in shapes
    ]

    boxes: list[Box] = []
    heads: list[Head] = []
    y = 0

    if months is None:
        y = _justify_slice(ratios, 0, n, y, width, target, gap, boxes)
    else:
        for idx, (key, first, count) in enumerate(_month_runs(months)):
            if idx > 0:
                y += gap
            heads.append(Head(key=key, y=y, first=first, count=count))
            y += head
            y = _justify_slice(ratios, first, first + count, y, width, target, gap, boxes)

    return Layout(width=width, height=y, boxes=boxes, heads=heads)


def even(
    count: int,
    width: int,
    height: int,
    gap: int,
    least: int = 0,
    months: Sequence[Key] | None = None,
    head: int = 0,
) -> Layout:
    """Uniform-sized grid (or single-column list when `least <= 0`)."""
    if months is not None and len(months) != count:
        raise ValueError(f"months length ({len(months)}) does not match count ({count})")
    if count <= 0:
        return Layout(width=width, height=0, boxes=[], heads=[])

    cols = max(1, (width + gap) // (least + gap)) if least > 0 else 1
    col_x, col_w = _column_geometry(width, gap, cols)

    boxes: list[Box] = []
    heads: list[Head] = []
    y = 0

    if months is None:
        y = _even_slice(count, y, height, gap, cols, col_x, col_w, boxes)
    else:
        for idx, (key, first, m_count) in enumerate(_month_runs(months)):
            if idx > 0:
                y += gap
            heads.append(Head(key=key, y=y, first=first, count=m_count))
            y += head
            y = _even_slice(m_count, y, height, gap, cols, col_x, col_w, boxes)

    return Layout(width=width, height=y, boxes=boxes, heads=heads)


def fit(shape: tuple[int, int], box_w: int, box_h: int) -> Box:
    """Fit a picture whole inside a tile without enlarging beyond its pixels."""
    sw, sh = shape
    bw = max(1, box_w)
    bh = max(1, box_h)
    if sw <= 0 or sh <= 0:
        return (0, 0, bw, bh)

    scale = min(1.0, bw / sw, bh / sh)
    w = max(1, min(bw, round(sw * scale)))
    h = max(1, min(bh, round(sh * scale)))
    if bw - w <= 1:
        w = bw
    if bh - h <= 1:
        h = bh
    return ((bw - w) // 2, (bh - h) // 2, w, h)


def _month_runs(months: Sequence[Key]) -> list[tuple[Key, int, int]]:
    runs: list[tuple[Key, int, int]] = []
    if not months:
        return runs
    cur_key = months[0]
    first = 0
    for idx in range(1, len(months)):
        if months[idx] != cur_key:
            runs.append((cur_key, first, idx - first))
            cur_key = months[idx]
            first = idx
    runs.append((cur_key, first, len(months) - first))
    return runs


def _column_geometry(width: int, gap: int, cols: int) -> tuple[list[int], list[int]]:
    usable = width - (cols - 1) * gap
    base, rem = divmod(usable, cols)
    col_x: list[int] = []
    col_w: list[int] = []
    x = 0
    for col in range(cols):
        w = base + (1 if col < rem else 0)
        col_x.append(x)
        col_w.append(w)
        x += w + gap
    return col_x, col_w


def _even_slice(
    count: int,
    y: int,
    height: int,
    gap: int,
    cols: int,
    col_x: list[int],
    col_w: list[int],
    boxes: list[Box],
) -> int:
    for offset in range(count):
        col = offset % cols
        if offset > 0 and col == 0:
            y += height + gap
        boxes.append((col_x[col], y, col_w[col], height))
    return y + height


def _justify_slice(
    ratios: list[float],
    start: int,
    end: int,
    y: int,
    width: int,
    target: int,
    gap: int,
    boxes: list[Box],
) -> int:
    i = start
    first_row = True
    while i < end:
        if not first_row:
            y += gap
        first_row = False

        s = ratios[i]
        h_cur = width / s
        if h_cur < target:
            j = i + 1
            row_h = max(1, round(h_cur))
            _fill_row(ratios, i, j, y, width, gap, row_h, boxes)
        else:
            j = i + 1
            fill = False
            while j < end:
                k_next = j - i + 1
                avail_next = width - (k_next - 1) * gap
                if avail_next <= 0:
                    row_h = max(1, round(h_cur))
                    fill = True
                    break
                s_next = s + ratios[j]
                h_next = avail_next / s_next
                if h_next < target:
                    if target - h_next <= h_cur - target:
                        s = s_next
                        j += 1
                        row_h = max(1, round(h_next))
                    else:
                        row_h = max(1, round(h_cur))
                    fill = True
                    break
                s = s_next
                h_cur = h_next
                j += 1
            else:
                if h_cur <= 1.15 * target:
                    row_h = max(1, round(h_cur))
                    fill = True
                else:
                    row_h = max(1, round(target))
                    fill = False

            if fill:
                _fill_row(ratios, i, j, y, width, gap, row_h, boxes)
            else:
                _left_row(ratios, i, j, y, gap, row_h, boxes)

        y += row_h
        i = j

    return y


def _fill_row(
    ratios: list[float],
    start: int,
    end: int,
    y: int,
    width: int,
    gap: int,
    row_h: int,
    boxes: list[Box],
) -> None:
    count = end - start
    avail = width - (count - 1) * gap
    total_ratio = sum(ratios[start:end])
    scale = avail / total_ratio
    x = 0
    cum = 0.0
    prev_px = 0
    for idx in range(start, end):
        if idx == end - 1:
            next_px = avail
        else:
            cum += ratios[idx] * scale
            next_px = int(cum + 0.5)
        w = next_px - prev_px
        boxes.append((x, y, w, row_h))
        x += w + gap
        prev_px = next_px


def _left_row(
    ratios: list[float],
    start: int,
    end: int,
    y: int,
    gap: int,
    row_h: int,
    boxes: list[Box],
) -> None:
    x = 0
    for idx in range(start, end):
        w = max(1, round(row_h * ratios[idx]))
        boxes.append((x, y, w, row_h))
        x += w + gap
