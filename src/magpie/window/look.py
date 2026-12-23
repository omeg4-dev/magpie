"""The colours the window asks for, out of the palette the wallpaper gave.

`palette.py` decides what the desktop's colours are; this decides which of them goes where, and refuses to pass on a
text colour that cannot be read. A wallpaper is free to be pale yellow on white. A clipboard is not.
"""

from __future__ import annotations

from ..palette import Palette, mix

__all__ = ["roles", "contrast", "readable"]

#: Where a colour of code starts, before the wallpaper and the contrast have had their say.
CODE = {"keyword": "#b48ef0", "string": "#7fbf7a", "number": "#e0a05e", "name": "#6aa9e8", "tag": "#e07f8a"}


def _light(colour: str) -> float:
    def part(at: int) -> float:
        c = int(colour[at:at + 2], 16) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * part(1) + 0.7152 * part(3) + 0.0722 * part(5)


def contrast(a: str, b: str) -> float:
    """WCAG's ratio, 1 to 21."""
    high, low = sorted((_light(a), _light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def readable(colour: str, grounds: list[str], least: float = 4.5) -> str:
    """The colour, moved towards black or white only as far as every ground needs."""
    if min(contrast(colour, g) for g in grounds) >= least:
        return colour
    ends = sorted(("#ffffff", "#000000"), key=lambda end: -min(contrast(end, g) for g in grounds))
    for step in range(1, 51):
        better = mix(colour, ends[0], step / 50)
        if min(contrast(better, g) for g in grounds) >= least:
            return better
    return ends[0]


def roles(p: Palette) -> dict[str, str | bool]:
    chosen = mix(p.surface, p.primary, 0.20)
    hover = p._step(0.055)
    well = p._toward_edge(0.30) if p.dark else p._step(0.045)
    raised = p._step(0.10)
    grounds = [p.surface, p.pane, hover, chosen, well, raised]
    text = readable(p.bone, grounds, 7)
    soft = readable(p.ash, grounds)
    accent = readable(p.accent, [p.surface, p.pane, p.rail, chosen], 3)
    mark = mix(p.surface, p.primary, 0.42)
    code = {f"code_{name}": readable(mix(colour, p.primary, 0.22), [p.surface, p.pane, hover, chosen]) for name, colour in CODE.items()}
    return {
        "dark": p.dark, "rail": p.rail, "ink": p.surface, "pane": p.pane, "well": well, "raised": raised, "hover": hover, "chosen": chosen,
        "pressed": mix(p.surface, p.primary, 0.28), "line": p.quill, "edge": p.edge, "tile": p._step(0.045),
        "text": text, "soft": soft, "railText": readable(p.ash, [p.rail]), "accent": accent, "accentHover": mix(accent, text, 0.18),
        "onAccent": readable(p.on_accent, [accent, mix(accent, text, 0.18)]), "danger": readable(p.danger, [p.surface, p.pane, raised]),
        "gold": readable(p.gold, grounds, 3), "mark": mark, "onMark": readable(text, [mark]), "code_comment": soft, **code,
    }
