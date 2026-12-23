"""Painting an edited screenshot — for the window and for the file, by one code path.

The editor shows what `Renderer.paint_item` draws, and saving calls the very same
method at scale 1 onto a surface the size of the picture. There is no second
renderer to drift out of step with the first, which is how "it looked right in
the editor" turns into a saved file that does not.

Blur, pixelate and redact are applied to *pixels*, once, from the untouched
original: whatever is under a redaction bar is not hidden in the PNG, it is
gone. They never read the other annotations, so a blur does not smear an arrow
drawn across it.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import cairo
import gi
from PIL import Image, ImageFilter

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

from . import shapes
from .model import (Arrow, Badge, Blur, Ellipse, Highlighter, Item, Line, Pen,  # noqa: E402
                    extent,
                    Pixelate, Rect, Redact, Sticker, Text, contrast)

__all__ = ["Renderer", "painted", "paint_mark", "measure_text", "to_pil", "from_pil", "FONT"]

FONT = "IBM Plex Sans SemiBold"

#: The marker is see-through; a solid one would just be a bar.
HIGHLIGHT_ALPHA = 0.42


def to_pil(surface: cairo.ImageSurface) -> Image.Image:
    """A cairo ARGB32 surface as an RGBA picture (cairo is premultiplied; the
    surfaces here are opaque, so no un-premultiplying is needed)."""
    surface.flush()
    return Image.frombuffer("RGBA", (surface.get_width(), surface.get_height()),
                            bytes(surface.get_data()), "raw", "BGRA",
                            surface.get_stride(), 1)


def from_pil(image: Image.Image) -> cairo.ImageSurface:
    image = image.convert("RGBA")
    w, h = image.size
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    stride = surface.get_stride()
    if image.getextrema()[3][0] < 255:
        # cairo is premultiplied: straight colour under low alpha (the bled
        # edges of a sharpened emoji) would otherwise paint as a coloured haze.
        rows = image.convert("RGBa").tobytes("raw", "BGRa")
    else:
        rows = image.tobytes("raw", "BGRA")
    surface.flush()
    buf = surface.get_data()
    if stride == w * 4:
        buf[:] = rows
    else:  # pragma: no cover - ARGB32 rows are 4-byte aligned already
        for y in range(h):
            buf[y * stride:y * stride + w * 4] = rows[y * w * 4:(y + 1) * w * 4]
    surface.mark_dirty()
    return surface


# -- text --------------------------------------------------------------------

_scratch = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))


def _layout(ctx: cairo.Context, text: str, size: float) -> Pango.Layout:
    layout = PangoCairo.create_layout(ctx)
    layout.set_font_description(Pango.FontDescription(f"{FONT} {size}px"))
    layout.set_text(text or " ", -1)
    return layout


def measure_text(item: Text) -> tuple[float, float]:
    """Set and return the size of a text object. Call after its text or size
    changes; hits and handles read the stored numbers."""
    layout = _layout(_scratch, item.text, item.size)
    _, logical = layout.get_pixel_extents()
    item.w = float(max(logical.width, item.size * 0.6))
    item.h = float(max(logical.height, item.size))
    return item.w, item.h


# -- region effects -----------------------------------------------------------

def _effect(source: Image.Image, kind: str, strength: float,
            box: tuple[int, int, int, int]) -> Image.Image:
    left, top, right, bottom = box
    if kind == "blur":
        # Blur with some of the surroundings included, so the edge of the
        # region is not a smear towards nothing; then cut back to the region.
        pad = int(strength * 3)
        wide = (max(0, left - pad), max(0, top - pad),
                min(source.width, right + pad), min(source.height, bottom + pad))
        blurred = source.crop(wide).filter(ImageFilter.GaussianBlur(strength))
        return blurred.crop((left - wide[0], top - wide[1],
                             right - wide[0], bottom - wide[1]))
    crop = source.crop(box)
    block = max(2, int(strength))
    small = crop.resize((max(1, math.ceil(crop.width / block)),
                         max(1, math.ceil(crop.height / block))), Image.BOX)
    return small.resize(crop.size, Image.NEAREST)


class Renderer:
    """Draws one picture's annotations. Holds the original and the cache of
    effects computed from it; make a new one for a new picture."""

    def __init__(self, base: cairo.ImageSurface) -> None:
        self.base = base
        self.width = base.get_width()
        self.height = base.get_height()
        self._pil: Image.Image | None = None
        self._effects: dict[tuple, cairo.ImageSurface] = {}

    # -- public -------------------------------------------------------------

    def paint(self, ctx: cairo.Context, items, scale: float = 1.0, *,
              hide: int | None = None) -> None:
        """The picture and everything on it, at `scale` pixels per image pixel.
        `hide` leaves one object out."""
        ctx.save()
        ctx.scale(scale, scale)
        ctx.set_source_surface(self.base, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_GOOD if scale < 1.0 else cairo.FILTER_NEAREST)
        ctx.paint()
        for item in items:
            if item.id != hide:
                self.paint_item(ctx, item)
        ctx.restore()

    def cropped(self, x: int, y: int, w: int, h: int) -> "Renderer":
        """A new Renderer over just the (x, y, w, h) window of the picture."""
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(surface)
        ctx.set_source_surface(self.base, -x, -y)
        ctx.paint()
        return Renderer(surface)

    def export_png(self, items) -> bytes:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.width, self.height)
        self.paint(cairo.Context(surface), items, 1.0)
        out = io.BytesIO()
        surface.write_to_png(out)
        return out.getvalue()

    def export_surface(self, items) -> cairo.ImageSurface:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.width, self.height)
        self.paint(cairo.Context(surface), items, 1.0)
        return surface

    # -- blur and pixelate -----------------------------------------------------

    def _source(self) -> Image.Image:
        if self._pil is None:
            self._pil = to_pil(self.base).convert("RGB")
        return self._pil

    def _region(self, item: Blur | Pixelate) -> tuple | None:
        """What names the pixels of one region effect; None when it covers nothing."""
        x, y, w, h = item.bounds()
        left, top = max(0, int(x)), max(0, int(y))
        right, bottom = min(self.width, math.ceil(x + w)), min(self.height, math.ceil(y + h))
        if right - left < 1 or bottom - top < 1:
            return None
        return (item.kind, left, top, right, bottom, round(item.strength, 1))

    def effect_ready(self, item: Blur | Pixelate) -> bool:
        key = self._region(item)
        return key is None or key in self._effects

    def make_effect(self, item: Blur | Pixelate) -> cairo.ImageSurface | None:
        """The exact pixels, from the untouched original. Tens of ms for a big region,
        so the editor calls it on a worker; saving always goes through here."""
        key = self._region(item)
        if key is None:
            return None
        surface = self._effects.get(key)
        if surface is None:
            surface = from_pil(_effect(self._source(), item.kind, item.strength, key[1:5]))
            if len(self._effects) > 64:
                self._effects.pop(next(iter(self._effects)), None)
            self._effects[key] = surface
        return surface

    def rough(self, kind: str, strength: float) -> tuple[cairo.ImageSurface, float]:
        """The whole picture, roughly blurred or in blocks, small; and how many image
        pixels one of its pixels stands for. Only ever a preview while dragging."""
        if kind == "blur":
            step = 4 if strength >= 4 else 1
            small = self._source().reduce(step)
            return from_pil(small.filter(ImageFilter.GaussianBlur(strength / step))), step
        block = max(2, int(strength))
        return from_pil(self._source().reduce(block)), block

    # -- items --------------------------------------------------------------

    def paint_item(self, ctx: cairo.Context, item: Item) -> None:
        ctx.save()
        try:
            if isinstance(item, (Arrow, Ellipse)):
                paint_mark(ctx, item)
            elif isinstance(item, Line):
                self._line(ctx, item)
            elif isinstance(item, Rect):
                self._box(ctx, item)
            elif isinstance(item, Highlighter):
                self._stroke(ctx, item, item.width * item.SCALE, HIGHLIGHT_ALPHA,
                             cap=cairo.LINE_CAP_BUTT)
            elif isinstance(item, Pen):
                self._stroke(ctx, item, item.width, None, cap=cairo.LINE_CAP_ROUND)
            elif isinstance(item, Text):
                self._text(ctx, item)
            elif isinstance(item, Badge):
                self._badge(ctx, item)
            elif isinstance(item, (Blur, Pixelate)):
                self._effect_region(ctx, item)
            elif isinstance(item, Redact):
                x, y, w, h = item.bounds()
                ctx.set_source_rgba(*item.color)
                ctx.rectangle(round(x), round(y), round(w), round(h))
                ctx.fill()
            elif isinstance(item, Sticker):
                self._sticker(ctx, item)
        finally:
            ctx.restore()

    def _line(self, ctx: cairo.Context, item: Line) -> None:
        ctx.set_source_rgba(*item.color)
        ctx.set_line_width(item.width)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.move_to(*item.p0)
        ctx.line_to(*item.p1)
        ctx.stroke()

    def _box(self, ctx: cairo.Context, item: Rect) -> None:
        x, y, w, h = item.bounds()
        if w < 1 and h < 1:
            return
        ctx.set_source_rgba(*item.color)
        ctx.set_line_width(item.width)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        _rounded(ctx, x, y, w, h, min(item.width * 1.2, w / 2, h / 2))
        if item.fill:
            ctx.fill()
        else:
            ctx.stroke()

    def _stroke(self, ctx: cairo.Context, item, width: float, alpha: float | None,
                cap: int) -> None:
        points = item.points
        if not points:
            return
        r, g, b, a = item.color
        ctx.set_source_rgba(r, g, b, a if alpha is None else alpha)
        ctx.set_line_width(width)
        ctx.set_line_cap(cap)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        if len(points) == 1:
            ctx.arc(points[0][0], points[0][1], width / 2, 0, 2 * math.pi)
            ctx.fill()
            return
        # Midpoint smoothing: each recorded point is a control point, so a
        # shaky hand comes out as a curve instead of a polyline.
        ctx.move_to(*points[0])
        for (px, py), (nx, ny) in zip(points[1:], points[2:]):
            mx, my = (px + nx) / 2, (py + ny) / 2
            _quad(ctx, px, py, mx, my)
        ctx.line_to(*points[-1])
        ctx.stroke()

    def _text(self, ctx: cairo.Context, item: Text) -> None:
        if not item.text:
            return
        layout = _layout(ctx, item.text, item.size)
        ctx.translate(item.x, item.y)
        # An outline in the opposite tone keeps text legible on any picture.
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_line_width(max(2.0, item.size / 7))
        halo = contrast(item.color)
        ctx.set_source_rgba(halo[0], halo[1], halo[2], 0.9)
        PangoCairo.layout_path(ctx, layout)
        ctx.stroke()
        ctx.set_source_rgba(*item.color)
        PangoCairo.show_layout(ctx, layout)

    def _badge(self, ctx: cairo.Context, item: Badge) -> None:
        ink = contrast(item.color)
        ctx.arc(item.x, item.y, item.radius, 0, 2 * math.pi)
        ctx.set_source_rgba(*item.color)
        ctx.fill_preserve()
        ctx.set_source_rgba(ink[0], ink[1], ink[2], 0.95)
        ctx.set_line_width(max(1.5, item.radius * 0.12))
        ctx.stroke()

        label = str(item.n)
        size = item.radius * (1.15 if len(label) < 2 else 0.95 if len(label) < 3 else 0.75)
        layout = _layout(ctx, label, size)
        _, logical = layout.get_pixel_extents()
        ctx.move_to(item.x - logical.width / 2 - logical.x,
                    item.y - logical.height / 2 - logical.y)
        ctx.set_source_rgba(*ink)
        PangoCairo.show_layout(ctx, layout)

    def _effect_region(self, ctx: cairo.Context, item: Blur | Pixelate) -> None:
        surface = self.make_effect(item)
        if surface is None:
            return
        _, left, top, right, bottom, _ = self._region(item)
        ctx.set_source_surface(surface, left, top)
        ctx.rectangle(left, top, right - left, bottom - top)
        ctx.fill()

    def _sticker(self, ctx: cairo.Context, item: Sticker) -> None:
        surface = item.surface
        if surface is None:
            return
        sw, sh = surface.get_width(), surface.get_height()
        ctx.translate(item.x - item.size / 2, item.y - item.size / 2)
        ctx.scale(item.size / sw, item.size / sh)
        ctx.set_source_surface(surface, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_BEST)
        ctx.paint()


# -- arrows and rings ---------------------------------------------------------
#
# Both come as outlines from shapes.py and are dressed here, one style per
# function. All shading is derived from the one colour that was picked, so a blue
# swoosh is as much a swoosh as the red one.

def _mix(color, other, amount: float) -> tuple[float, float, float]:
    return tuple(a + (b - a) * amount for a, b in zip(color[:3], other))


def _luma(color) -> float:
    return 0.2126 * color[0] + 0.7152 * color[1] + 0.0722 * color[2]


def _dress(item: Arrow | Ellipse) -> tuple[float, float]:
    """(width of the pale edge, shadow offset) of a mark, in image pixels."""
    t, unit = item.shape().width, item.unit
    if item.style == "swoosh":
        return max(1.3 * unit, 0.045 * t), max(1.6 * unit, 0.085 * t)
    if item.style == "outline":
        return max(2.2 * unit, 0.13 * t), max(2.0 * unit, 0.12 * t)
    return 0.0, 0.0


@dataclass(frozen=True)
class Layer:
    """One coat of paint on an arrow or a ring: its outline, grown and moved a little."""

    paint: tuple                    # r, g, b, a; or (y0, y1, ((at, r, g, b), ...)), top to bottom
    grow: float = 0.0
    dx: float = 0.0
    dy: float = 0.0


def layers(item: Arrow | Ellipse) -> list[Layer]:
    """What a style looks like, bottom coat first. The file and the live preview are
    both painted from this list."""
    shape, body = item.shape(), item.color[:3]
    luma = _luma(body)
    edge, drop = _dress(item)
    if item.style == "swoosh":
        ys = [y for polygon in shape.outline for _x, y in polygon] or [0.0]
        if luma < 0.06:             # nothing is darker than black: light it from below
            stops = ((0.0, *body), (1.0, *_mix(body, (1, 1, 1), 0.3)))
        else:
            stops = ((0.0, *_mix(body, (0, 0, 0), 0.34)), (0.55, *_mix(body, (0, 0, 0), 0.16)),
                     (1.0, *_mix(body, (1, 1, 1), 0.04)))
        return [Layer((0, 0, 0, 0.55), edge, drop, drop),
                Layer((1, 0.985, 0.93, 1) if luma < 0.8 else (0.25, 0.25, 0.27, 1), edge),
                Layer((min(ys), max(ys) + 0.01, stops))]
    if item.style == "outline":
        # A soft shadow out of three see-through coats; a real blur would cost more
        # than the rest of the arrow.
        return [Layer((0, 0, 0, alpha), edge + 0.42 * drop * i, 0, drop)
                for i, alpha in ((3, 0.09), (2, 0.12), (1, 0.16))] + [
                Layer((1, 1, 1, 1) if luma < 0.85 else (0.1, 0.1, 0.11, 1), edge),
                Layer((*body, 1))]
    if item.style == "puffy":
        # A balloon: each coat a little thinner and a little further up and to the
        # left, from the dark lower edge to the highlight.
        r = shape.round or shape.width * 0.18
        dark = _mix(body, (0, 0, 0), 0.42) if luma > 0.02 else (0, 0, 0)
        light = _mix(body, (1, 1, 1), 0.62)
        return [Layer((*colour, 1), r * (1 - inset), -0.6 * shift * r, -shift * r)
                for colour, inset, shift in (
                    (dark, 0, 0),
                    (_mix(dark, body, 0.4), 0.2, 0.16),
                    (_mix(dark, body, 0.8), 0.42, 0.33),
                    (_mix(body, light, 0.5), 0.6, 0.52),
                    (light, 0.72, 0.6),
                    (_mix(body, light, 0.18), 0.86, 0.42),
                    (body, 0.95, 0.24))]
    return [Layer(tuple(item.color))]


def coat(item: Arrow | Ellipse):
    """A function `(ctx, layer)` that fills one layer in whatever colour is set.

    Edges and shadows are fills of a grown outline, never strokes: cairo strokes a
    long arrow several times slower than it fills one."""
    shape = item.shape()
    filled = isinstance(item, Ellipse) and item.fill
    if shape.strokes:
        def stroke(ctx: cairo.Context, _layer: Layer) -> None:
            ctx.set_line_width(shape.width)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.set_line_join(cairo.LINE_JOIN_ROUND)
            for line in shape.strokes:
                ctx.new_path()
                for x, y in line:
                    ctx.line_to(x, y)
                if filled:
                    ctx.fill_preserve()
                ctx.stroke()
        return stroke

    outline = shape.outline[:1] if filled else shape.outline     # the hole makes the ring
    if item.style == "plain":
        spokes = [[(x, y, 0.0, 0.0) for x, y in polygon] for polygon in outline]
    else:
        spokes = [shapes.spread(polygon, item.style == "puffy") for polygon in outline]
        if len(spokes) == 2:        # out of the body is into the middle here
            spokes[1] = [(x, y, -dx, -dy) for x, y, dx, dy in spokes[1]]

    def fill(ctx: cairo.Context, layer: Layer) -> None:
        grow, dx, dy = layer.grow, layer.dx, layer.dy
        ctx.new_path()
        ctx.set_fill_rule(cairo.FILL_RULE_WINDING)
        line_to = ctx.line_to
        for polygon in spokes:
            ctx.new_sub_path()
            for x, y, mx, my in polygon:
                line_to(x + mx * grow + dx, y + my * grow + dy)
            ctx.close_path()
        ctx.fill()
    return fill


def paint_mark(ctx: cairo.Context, item: Arrow | Ellipse) -> None:
    fill = coat(item)
    for layer in layers(item):
        if len(layer.paint) == 3:
            y0, y1, stops = layer.paint
            shade = cairo.LinearGradient(0, y0, 0, y1)
            for stop in stops:
                shade.add_color_stop_rgb(*stop)
            ctx.set_source(shade)
        else:
            ctx.set_source_rgba(*layer.paint)
        fill(ctx, layer)


def painted(item: Item) -> tuple[float, float, float, float]:
    """The box a mark leaves paint in, edges and shadows included (bounds() is the
    box you would click on)."""
    x, y, w, h = item.bounds()
    pad = 0.0
    if isinstance(item, (Arrow, Ellipse)):
        # Not bounds(): a ring's runs along the middle of its line, and a marker's
        # hand overshoots it.
        x, y, w, h = extent(item.shape(), (item.p0, item.p1))
        edge, drop = _dress(item)
        # A mitred edge reaches past the point by its limit; the shadow goes on from there.
        pad = edge * 4.5 + drop * 2.4
    elif isinstance(item, (Rect, Line)):
        pad = item.width
    elif isinstance(item, Text):
        pad = max(2.0, item.size / 7) + item.size * 0.3
    elif isinstance(item, Badge):
        pad = max(1.5, item.radius * 0.12)
    return (x - pad - 1, y - pad - 1, w + 2 * pad + 2, h + 2 * pad + 2)


def _rounded(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    if r <= 0.5:
        ctx.rectangle(x, y, w, h)
        return
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def _quad(ctx: cairo.Context, cx: float, cy: float, x: float, y: float) -> None:
    """A quadratic Bézier from the current point, as cairo only draws cubics."""
    x0, y0 = ctx.get_current_point()
    ctx.curve_to(x0 + 2 / 3 * (cx - x0), y0 + 2 / 3 * (cy - y0),
                 x + 2 / 3 * (cx - x), y + 2 / 3 * (cy - y), x, y)
