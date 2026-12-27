"""Where the picture lies on the monitor: a Viewport with a home instead of a centre.

Everything is in native pixels of the monitor. At home one picture pixel is `home_scale` of them (1.0: exactly where it was cut out);
zooming and panning leave home, `home()` comes back to it, and zooming back to the home scale lands on it exactly.
"""

from __future__ import annotations

from ..shot.viewport import Viewport

__all__ = ["Place", "fitted", "between", "MARGIN"]

MARGIN = 0.05


def fitted(width: int, height: int, room: tuple[int, int], foot: float) -> tuple[int, int, float]:
    """(x, y, scale) of a picture shown whole and centred, with a margin and `foot` pixels free below it for the tools.
    Never magnified: a picture that fits stays at 100 %."""
    rw, rh = room
    wide, high = rw * (1 - 2 * MARGIN), rh * (1 - 2 * MARGIN) - foot
    scale = min(1.0, wide / width, high / height)
    return round((rw - width * scale) / 2), round(rh * MARGIN + (high - height * scale) / 2), scale


class Place(Viewport):
    def __init__(self, width: int, height: int, room: tuple[int, int], home: tuple[float, float], scale: float = 1.0) -> None:
        self.home_x, self.home_y, self.home_scale = float(home[0]), float(home[1]), float(scale)
        super().__init__(width, height, room[0], room[1], max_zoom=max(32.0, scale))

    @property
    def min_scale(self) -> float:
        return min(self.home_scale, super().min_scale)

    @property
    def at_home(self) -> bool:
        return abs(self.scale - self.home_scale) < 1e-9 and abs(self.ox - self.home_x) < 1e-6 and abs(self.oy - self.home_y) < 1e-6

    def reset(self, scale: float | None = None) -> None:
        self.scale, self.ox, self.oy = self.home_scale, self.home_x, self.home_y

    def clamp(self) -> None:
        """The picture stays on the monitor if it is smaller than it, and covers it if it is larger."""
        for axis, length, room in (("ox", self.image_w, self.view_w), ("oy", self.image_h, self.view_h)):
            spare = room - length * self.scale
            setattr(self, axis, max(min(0.0, spare), min(max(0.0, spare), getattr(self, axis))))

    def zoom_at(self, sx: float, sy: float, factor: float) -> bool:
        before = (self.scale, self.ox, self.oy)
        changed = super().zoom_at(sx, sy, factor)
        if abs(self.scale - self.home_scale) < 1e-6 * self.home_scale:
            self.reset()
            return before != (self.scale, self.ox, self.oy)
        return changed

    def stands(self) -> tuple[float, float, float]:
        return (self.ox, self.oy, self.scale)

    def stand(self, ox: float, oy: float, scale: float) -> None:
        """Be exactly there (a step of the way home, or after the picture changed under the view)."""
        self.ox, self.oy, self.scale = ox, oy, scale


def between(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return tuple(p + (q - p) * t for p, q in zip(a, b))
