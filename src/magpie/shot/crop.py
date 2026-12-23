"""The crop box: a rectangle on the picture that can be drawn, moved and resized.

Pure geometry, no toolkit, so the awkward parts (edges, minimum size, keeping a
ratio, never leaving the picture) are tested without a window. The editor owns
one while a crop is pending and turns it into pixels with `box()`.
"""

from __future__ import annotations

__all__ = ["CropBox", "MIN_SIZE", "HANDLES"]

#: Smallest side a crop may have, in image pixels.
MIN_SIZE = 8

HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")


class CropBox:
    """x0,y0 / x1,y1 in image pixels, kept inside (0, 0, width, height)."""

    def __init__(self, width: int, height: int, x0: float = 0.0, y0: float = 0.0,
                 x1: float | None = None, y1: float | None = None) -> None:
        self.width = width
        self.height = height
        self.x0, self.y0 = x0, y0
        self.x1 = float(width) if x1 is None else x1
        self.y1 = float(height) if y1 is None else y1
        self._clamp_points()

    # -- reading ------------------------------------------------------------

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """Normalised (x, y, w, h); the corners may have been dragged past each other."""
        x0, x1 = sorted((self.x0, self.x1))
        y0, y1 = sorted((self.y0, self.y1))
        return (x0, y0, x1 - x0, y1 - y0)

    @property
    def big_enough(self) -> bool:
        _, _, w, h = self.rect
        return w >= MIN_SIZE and h >= MIN_SIZE

    def box(self) -> tuple[int, int, int, int]:
        """(x, y, w, h) in whole pixels, inside the picture, at least 1 px each way."""
        x, y, w, h = self.rect
        left, top = max(0, round(x)), max(0, round(y))
        right, bottom = min(self.width, round(x + w)), min(self.height, round(y + h))
        return (left, top, max(1, right - left), max(1, bottom - top))

    def handles(self) -> dict[str, tuple[float, float]]:
        x, y, w, h = self.rect
        cx, cy = x + w / 2, y + h / 2
        return {"nw": (x, y), "n": (cx, y), "ne": (x + w, y), "e": (x + w, cy),
                "se": (x + w, y + h), "s": (cx, y + h), "sw": (x, y + h), "w": (x, cy)}

    def contains(self, x: float, y: float) -> bool:
        bx, by, bw, bh = self.rect
        return bx <= x <= bx + bw and by <= y <= by + bh

    # -- changing -----------------------------------------------------------

    def draw_to(self, start: tuple[float, float], x: float, y: float, *,
                keep_ratio: bool = False) -> None:
        """A new box from `start` to the pointer, as when dragging on empty picture."""
        sx, sy = self._clamp(*start)
        x, y = self._clamp(x, y)
        if keep_ratio:
            x, y = self._square(sx, sy, x, y)
        self.x0, self.y0, self.x1, self.y1 = sx, sy, x, y

    def move(self, dx: float, dy: float) -> None:
        """Slide the whole box; it stops at the picture's edge instead of squashing."""
        x, y, w, h = self.rect
        nx = min(max(0.0, x + dx), self.width - w)
        ny = min(max(0.0, y + dy), self.height - h)
        self.x0, self.y0, self.x1, self.y1 = nx, ny, nx + w, ny + h

    def drag_handle(self, name: str, x: float, y: float, *, keep_ratio: bool = False) -> None:
        """Pull one handle to (x, y); the opposite side or corner stays put."""
        if name not in HANDLES:
            return
        bx, by, bw, bh = self.rect
        left, top, right, bottom = bx, by, bx + bw, by + bh
        x, y = self._clamp(x, y)
        if "w" in name:
            left = min(x, right - MIN_SIZE)
        if "e" in name:
            right = max(x, left + MIN_SIZE)
        if "n" in name:
            top = min(y, bottom - MIN_SIZE)
        if "s" in name:
            bottom = max(y, top + MIN_SIZE)
        if keep_ratio and len(name) == 2:
            fixed_x = right if "w" in name else left
            fixed_y = bottom if "n" in name else top
            moving_x = left if "w" in name else right
            moving_y = top if "n" in name else bottom
            mx, my = self._square(fixed_x, fixed_y, moving_x, moving_y)
            left, right = sorted((fixed_x, mx))
            top, bottom = sorted((fixed_y, my))
        self.x0, self.y0, self.x1, self.y1 = left, top, right, bottom

    # -- internals ----------------------------------------------------------

    def _clamp(self, x: float, y: float) -> tuple[float, float]:
        return (min(max(0.0, x), float(self.width)), min(max(0.0, y), float(self.height)))

    def _clamp_points(self) -> None:
        self.x0, self.y0 = self._clamp(self.x0, self.y0)
        self.x1, self.y1 = self._clamp(self.x1, self.y1)

    def _square(self, fx: float, fy: float, x: float, y: float) -> tuple[float, float]:
        """The point that makes a square with the fixed corner, as large as the
        pointer asks but not past the picture."""
        dx, dy = x - fx, y - fy
        sign_x = 1.0 if dx >= 0 else -1.0
        sign_y = 1.0 if dy >= 0 else -1.0
        room_x = self.width - fx if sign_x > 0 else fx
        room_y = self.height - fy if sign_y > 0 else fy
        side = min(max(abs(dx), abs(dy)), room_x, room_y)
        return (fx + sign_x * side, fy + sign_y * side)
