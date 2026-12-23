"""How large everything is, in logical pixels, for Python's layouts and QML alike.

All of it is a multiple of four. A monitor at 1.25 has whole pixels only there, and a picture that starts between two
pixels is a blurred picture.
"""

from __future__ import annotations

SMALL = (1040, 688)             # the list and the starred ones, with their preview
LARGE = (1480, 900)             # the galleries, and any picture looked at large
SHADOW = 36                     # clear room around the card, for its shadow
RAIL = 56
PANE = 424                      # the preview beside the list and the cards
PAD = 16                        # left of the entries
SLIDE = 28                      # right of them, for the date slider
SLIM = 16                       # the same beside the list
TOP = 72                        # the search box and its air
ROW = 60
CARD = 212
CARD_LEAST = 220
TILE = 184
GAP = 12
WALL_GAP = 8
HEAD = 60                       # a month's heading in the galleries
BAR = 88                        # under the picture in the big view

LAYERS = {"clipboard": "list", "starred": "list", "grid": "cards", "screenshots": "wall"}


def fitting(screen: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int]]:
    """Both sizes on this screen, never closer than 24 pixels to its edges."""
    room = [(side - 48) // 4 * 4 for side in screen]
    return tuple(tuple(min(want, have) for want, have in zip(size, room)) for size in (SMALL, LARGE))  # type: ignore[return-value]


def inner(kind: str, size: tuple[int, int]) -> int:
    """The width the entries have."""
    return size[0] - RAIL - PAD - (SLIM if kind == "list" else SLIDE) - (0 if kind == "wall" else PANE)


def numbers() -> dict[str, int]:
    return {"shadow": SHADOW, "rail": RAIL, "pane": PANE, "pad": PAD, "slide": SLIDE, "slim": SLIM, "top": TOP, "row": ROW, "card": CARD, "head": HEAD, "bar": BAR}
