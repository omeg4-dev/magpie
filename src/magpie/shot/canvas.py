"""The picture in the editor, drawn by the GPU from things that rarely change.

The editor used to repaint the whole screenshot and every mark with cairo on each
pointer move. Here the picture is one texture and every mark is another, exactly
as big as what it paints, so a pointer move costs one mark and nothing else.

**One painter.** A mark's texture is filled by `Renderer.paint_item`, the code that
also paints the saved file, at the screen's own resolution. At 100 % that is the
very same call with the very same numbers, which is why the file looks like the
editor did.

**Real pixels.** Everything is placed on whole device pixels. On a 1.25x monitor a
texture half a pixel off loses all the contrast of a 1-px pattern, and even
`append_scaled_texture` at exactly 1:1 loses two thirds of it; `append_texture` on
the grid loses none.
"""

from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from .model import Arrow, Blur, Ellipse, Pixelate, extent  # noqa: E402
from .render import Layer, coat, layers, painted  # noqa: E402

__all__ = ["Canvas", "texture_of", "shrink", "HANDLE"]

HANDLE = 13          # diameter of a handle, logical pixels
SETTLE_MS = 120      # after the last wheel notch, before the good copies are made
FIRST_MS = 30        # after a picture is shown: its first frame goes out before that
POP_MS = 120
#: Marks bigger than this (device pixels) are only drawn where they can be seen.
CLIP_ABOVE = 6_000_000
#: A big mark is cut into tiles, and tiles it does not touch cost nothing.
TILE = 512
#: Arrows and rings are looked at more closely, in cells of this size.
CELL = 128


def _rect(x: float, y: float, w: float, h: float) -> Graphene.Rect:
    return Graphene.Rect().init(x, y, w, h)


def _colour(r: float, g: float, b: float, a: float) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


def _stop(at: float, r: float, g: float, b: float) -> Gsk.ColorStop:
    stop = Gsk.ColorStop()
    stop.offset, stop.color = at, _colour(r, g, b, 1)
    return stop


def texture_of(surface: cairo.ImageSurface, opaque: bool = True) -> Gdk.MemoryTexture:
    """A cairo surface as a texture. `bytes()` is not a detail: handed the buffer
    itself, PyGObject copies it one element at a time, 30 to 390 ms for a mark."""
    surface.flush()
    return Gdk.MemoryTexture.new(
        surface.get_width(), surface.get_height(),
        Gdk.MemoryFormat.B8G8R8X8 if opaque else Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
        GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride())


def shrink(surface: cairo.ImageSurface, width: int, height: int) -> Gdk.MemoryTexture:
    """A well-filtered smaller copy. Runs on a worker. The channels are never told
    apart, so they are not reordered either."""
    im = Image.frombuffer("RGBX", (surface.get_width(), surface.get_height()),
                          bytes(surface.get_data()), "raw", "RGBX", surface.get_stride(), 1)
    out = im.resize((width, height), Image.LANCZOS)
    return Gdk.MemoryTexture.new(width, height, Gdk.MemoryFormat.B8G8R8X8,
                                 GLib.Bytes.new(out.tobytes()), width * 4)


@dataclass
class _Stamp:
    """One mark, painted: tiles at whole device pixels from the picture's corner."""

    look: tuple
    k: float                                        # device pixels per image pixel
    box: tuple[int, int, int, int]                  # what is covered, x0 y0 x1 y1
    whole: bool                                     # covers all of the mark
    tiles: list[tuple[Gdk.Texture, int, int]]


class Canvas(Gtk.Widget):
    """Draws what the editor holds. The editor owns the state, this owns the pixels."""

    def __init__(self, editor) -> None:
        super().__init__()
        self.editor = editor
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self._work = ThreadPoolExecutor(max_workers=1, thread_name_prefix="shot-canvas")
        self._texture: Gdk.Texture | None = None
        self._source = None                         # the Renderer the textures belong to
        self._small: tuple[tuple[int, int], Gdk.Texture] | None = None
        self._asked: tuple[int, int] | None = None
        self._stamps: dict[int, _Stamp] = {}
        self._rough: dict[tuple, tuple[Gdk.Texture, float]] = {}
        self._pending: set[tuple] = set()
        self._settle = 0
        self._first = False
        self._handle: tuple[float, Gdk.Texture] | None = None
        self._pop: tuple[int, float] | None = None
        self._size = (0, 0)
        self._sheet: cairo.ImageSurface | None = None   # always left empty
        self._pad = bytearray()                         # what _mask paints on
        self._rest: tuple[tuple, Gsk.RenderNode | None] | None = None

    # -- what the editor calls -------------------------------------------------

    def show(self, renderer) -> None:
        """A new picture (or none): forget everything made from the old one."""
        self._source = renderer
        self._texture = texture_of(renderer.base) if renderer is not None else None
        self._small = self._asked = None
        self._stamps.clear()
        self._rough.clear()
        self._pending.clear()
        self._pop = self._rest = None
        if self._settle:
            GLib.source_remove(self._settle)
            self._settle = 0
        if renderer is not None:
            # Not at once: the worker would compete with the very first frame.
            self._first = True
            self._settle = GLib.timeout_add(FIRST_MS, self._settled)
        self.queue_draw()

    def prepare(self, kind: str, strength: float) -> None:
        """The blur tool was picked: have its quick preview ready before the first drag."""
        source, key = self._source, (kind, round(strength, 1))
        if source is None or key in self._rough:
            return

        def work() -> None:
            made = source.rough(kind, strength)
            GLib.idle_add(done, made)

        def done(made) -> bool:
            if self._source is source:
                self._rough.setdefault(key, (texture_of(made[0]), made[1]))
            return GLib.SOURCE_REMOVE

        self._work.submit(work)

    def pop(self, item_id: int) -> None:
        """The tiny bounce of a mark that was just let go."""
        self._pop = (item_id, time.monotonic())
        self.add_tick_callback(self._popping)

    def _popping(self, _widget, _clock) -> bool:
        if self._pop is None:
            return GLib.SOURCE_REMOVE
        if (time.monotonic() - self._pop[1]) * 1000 >= POP_MS:
            self._pop = None
        self.queue_draw()
        return GLib.SOURCE_CONTINUE if self._pop else GLib.SOURCE_REMOVE

    # -- geometry -----------------------------------------------------------------

    def device(self) -> float:
        """Device pixels per logical pixel."""
        native = self.get_native()
        surface = native.get_surface() if native is not None else None
        return surface.get_scale() if surface is not None else 1.0

    def origin(self) -> tuple[float, float]:
        """Where the picture's corner is drawn: the viewport's idea of it, moved by
        less than a pixel so that it lands on the device's grid."""
        view, s = self.editor.view, self.device()
        native = self.get_native()
        ax = ay = 0.0
        if native is not None:
            ok, at = self.compute_point(native, Graphene.Point().init(0, 0))
            if ok:
                tx, ty = native.get_surface_transform()
                ax, ay = at.x + tx, at.y + ty
        return (round((ax + view.ox) * s) / s - ax, round((ay + view.oy) * s) / s - ay)

    # -- drawing --------------------------------------------------------------------

    def do_size_allocate(self, width: int, height: int, _baseline: int) -> None:
        if (width, height) != self._size:
            self._size = (width, height)
            self.editor._canvas_resized(self, width, height)

    def do_snapshot(self, snap: Gtk.Snapshot) -> None:
        editor = self.editor
        if self._texture is None or editor.renderer is None or editor.renderer is not self._source:
            return
        s = self.device()
        k = editor.view.scale * s
        ox, oy = self.origin()
        doc = editor.doc
        w, h = max(1, round(doc.width * k)), max(1, round(doc.height * k))
        sheet = _rect(ox, oy, w / s, h / s)

        # A thin edge so the picture reads as a sheet on the dark background.
        self._frame(snap, ox - 1 / s, oy - 1 / s, (w + 2) / s, (h + 2) / s, 1 / s,
                    _colour(1, 1, 1, 0.12))
        self._picture(snap, sheet, k, w, h)

        # What hangs over the picture's edge is not in the saved file, so it is not
        # shown either (a crop can push things past it).
        snap.push_clip(sheet)
        drawing = bool(editor._drag) and editor._drag[0] == "draw"
        active = editor._drag[1] if drawing or (editor._drag and editor._drag[0] == "handle") else None
        if drawing and doc.items and doc.items[-1] is active:
            # Nothing else can change until the button goes up: draw the rest once.
            key = (active.id, k, ox, oy, self.get_width(), self.get_height(), len(self._pending))
            if self._rest is None or self._rest[0] != key:
                rest = Gtk.Snapshot()
                self._marks(rest, doc.items[:-1], None, k, s, ox, oy, w, h)
                self._rest = (key, rest.to_node())
            if self._rest[1] is not None:
                snap.append_node(self._rest[1])
            self._marks(snap, doc.items[-1:], active, k, s, ox, oy, w, h)
        else:
            self._rest = None
            self._marks(snap, doc.items, active, k, s, ox, oy, w, h)
        snap.pop()
        for gone in self._stamps.keys() - {item.id for item in doc.items}:
            del self._stamps[gone]

        # Handles would only be in the way of what is just being drawn.
        if editor.selected not in (None, editor.editing) and not drawing:
            self._selection(snap, editor.selected, s, ox, oy)
        if editor._crop is not None:
            self._crop(snap, editor._crop, s, ox, oy, sheet)

    def _picture(self, snap, sheet, k: float, w: int, h: int) -> None:
        if abs(k - 1.0) < 1e-6:
            snap.append_texture(self._texture, sheet)
        elif k > 1.0:
            snap.append_scaled_texture(self._texture, Gsk.ScalingFilter.NEAREST, sheet)
        elif self._small is not None and self._small[0] == (w, h):
            snap.append_texture(self._small[1], sheet)
        else:
            snap.append_scaled_texture(self._texture, Gsk.ScalingFilter.TRILINEAR if k < 0.5
                                       else Gsk.ScalingFilter.LINEAR, sheet)
            if self._asked != (w, h):
                self._settle_soon()

    # -- the good copy of a shrunk picture ----------------------------------------------

    def _settle_soon(self) -> None:
        """While the wheel turns the GPU's own scaling will do; when it stops, not."""
        if self._first:
            return
        if self._settle:
            GLib.source_remove(self._settle)
        self._settle = GLib.timeout_add(SETTLE_MS, self._settled)

    def _settled(self) -> bool:
        self._settle, self._first = 0, False
        self._ask_small()
        self.queue_draw()
        return GLib.SOURCE_REMOVE

    def _ask_small(self) -> None:
        editor, source = self.editor, self._source
        k = editor.view.scale * (self.device() if self.get_mapped() else editor._ppl)
        if source is None or k >= 1.0 - 1e-6:
            return
        size = (max(1, round(source.width * k)), max(1, round(source.height * k)))
        if self._asked == size or (self._small is not None and self._small[0] == size):
            return
        self._asked = size

        def work() -> None:
            if self._asked == size and self._source is source:
                GLib.idle_add(done, shrink(source.base, *size))

        def done(texture) -> bool:
            if self._source is source and self._asked == size:
                self._small, self._asked = (size, texture), None
                self.queue_draw()
            return GLib.SOURCE_REMOVE

        self._work.submit(work)

    # -- marks ----------------------------------------------------------------------------

    def _marks(self, snap, items, active, k, s, ox, oy, w, h) -> None:
        for item in items:
            if item is not self.editor.editing:
                self._mark(snap, item, item is active, k, s, ox, oy, w, h)

    def _mark(self, snap, item, active: bool, k, s, ox, oy, w, h) -> None:
        if isinstance(item, (Blur, Pixelate)) and (active or not self._source.effect_ready(item)):
            self._preview(snap, item, k, s, ox, oy)
            if not active:
                self._ask_effect(item)
            return
        if active and isinstance(item, (Arrow, Ellipse)) and item.style not in ("outline", "puffy"):
            self._draft(snap, item, k, s, ox, oy, w, h)
            return
        stamp = self._stamps.get(item.id)
        look = item.look()
        if stamp is None or stamp.look != look:
            stamp = self._paint(item, look, k, s, ox, oy, w, h)
        elif stamp.k != k:
            # Zooming: stretch what is there, paint it properly when the wheel stops.
            if self._settle or not stamp.whole:
                if not self._settle:
                    stamp = self._paint(item, look, k, s, ox, oy, w, h)
            else:
                stamp = self._paint(item, look, k, s, ox, oy, w, h)
        elif not stamp.whole and not self._covers(stamp, s, ox, oy, w, h):
            stamp = self._paint(item, look, k, s, ox, oy, w, h)

        popping = self._pop is not None and self._pop[0] == item.id
        if popping:
            t = min(1.0, (time.monotonic() - self._pop[1]) * 1000 / POP_MS)
            f = 1 + 0.045 * math.sin(math.pi * t)
            x0, y0, x1, y1 = (v / s for v in stamp.box)
            cx, cy = ox + (x0 + x1) / 2, oy + (y0 + y1) / 2
            snap.save()
            snap.translate(Graphene.Point().init(cx, cy))
            snap.scale(f, f)
            snap.translate(Graphene.Point().init(-cx, -cy))
        if stamp.k == k:
            for texture, x, y in stamp.tiles:
                snap.append_texture(texture, _rect(ox + x / s, oy + y / s,
                                                   texture.get_width() / s, texture.get_height() / s))
        else:
            f = k / stamp.k / s
            for texture, x, y in stamp.tiles:
                snap.append_scaled_texture(texture, Gsk.ScalingFilter.LINEAR,
                                           _rect(ox + x * f, oy + y * f,
                                                 texture.get_width() * f, texture.get_height() * f))
        if popping:
            snap.restore()

    def _seen(self, s, ox, oy, w, h) -> tuple[int, int, int, int]:
        """The part of the picture inside the widget, in its device pixels."""
        return (max(0, math.floor(-ox * s)), max(0, math.floor(-oy * s)),
                min(w, math.ceil((self.get_width() - ox) * s)),
                min(h, math.ceil((self.get_height() - oy) * s)))

    def _covers(self, stamp: _Stamp, s, ox, oy, w, h) -> bool:
        a, b = stamp.box, self._seen(s, ox, oy, w, h)
        return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]

    def _paint(self, item, look: tuple, k, s, ox, oy, w, h) -> _Stamp:
        bx, by, bw, bh = painted(item)
        x0, y0 = max(0, math.floor(bx * k) - 1), max(0, math.floor(by * k) - 1)
        x1, y1 = min(w, math.ceil((bx + bw) * k) + 1), min(h, math.ceil((by + bh) * k) + 1)
        whole = True
        if (x1 - x0) * (y1 - y0) > CLIP_ABOVE:
            seen = self._seen(s, ox, oy, w, h)
            x0, y0, x1, y1 = max(x0, seen[0]), max(y0, seen[1]), min(x1, seen[2]), min(y1, seen[3])
            whole = False
            box = seen
        else:
            box = (x0, y0, x1, y1)
        if isinstance(item, (Arrow, Ellipse)) and x1 > x0 and y1 > y0:
            tiles = self._paint_shape(item, k, x0, y0, x1, y1)
            stamp = self._stamps[item.id] = _Stamp(look, k, box, whole, tiles)
            return stamp
        tiles = []
        for tx, ty, tw, th in _tiles(x0, y0, x1, y1):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, tw, th)
            ctx = cairo.Context(surface)
            ctx.translate(-tx, -ty)
            ctx.scale(k, k)
            self._source.paint_item(ctx, item)
            tiles.append((texture_of(surface, opaque=False), tx, ty))
        stamp = self._stamps[item.id] = _Stamp(look, k, box, whole, tiles)
        return stamp

    def _draft(self, snap, item, k, s, ox, oy, w, h) -> None:
        """The arrow or ring under the pointer, remade on every move. The CPU only makes
        one-byte masks of the layers and the GPU colours them: a quarter of the upload,
        and no gradients. (The two styles with many layers are quicker painted.) A few layers are moved by less than a pixel for it; the
        painter that also writes the file takes over when the button goes up."""
        todo, masks, looks = layers(item), [], []
        while todo:
            first, group = todo[0], [todo.pop(0)]
            while todo and len(first.paint) == 4 and todo[0].paint[:3] == first.paint[:3]:
                group.append(todo.pop(0))       # the same colour again: the same mask
            if len(group) > 1:
                masks.append([(each, each.paint[3]) for each in group])
                looks.append((len(masks) - 1, (*first.paint[:3], 1), 0, 0))
                continue
            still = [(Layer((), first.grow), 1.0)]
            if still not in masks:              # a shadow is the edge again, moved
                masks.append(still)
            looks.append((masks.index(still), first.paint, round(first.dx * k), round(first.dy * k)))

        # Corners reach out up to 4.5 times as far as the edge; only a merged mask has
        # its layers' offsets painted in.
        px, py, pw, ph = extent(item.shape(), (item.p0, item.p1))
        pad = 1 + max(layer.grow * 4.5 + (max(abs(layer.dx), abs(layer.dy)) if len(coats) > 1 else 0)
                      for coats in masks for layer, _alpha in coats)
        seen = self._seen(s, ox, oy, w, h)
        x0, y0 = max(seen[0], math.floor((px - pad) * k)), max(seen[1], math.floor((py - pad) * k))
        x1 = min(seen[2], math.ceil((px + pw + pad) * k))
        y1 = min(seen[3], math.ceil((py + ph + pad) * k))
        if x1 <= x0 or y1 <= y0:
            return
        w, h = x1 - x0, y1 - y0
        fill = coat(item)
        textures = [self._mask(fill, coats, k, x0, y0, w, h) for coats in masks]
        for number, paint, dx, dy in looks:
            box = _rect(ox + (x0 + dx) / s, oy + (y0 + dy) / s, w / s, h / s)
            snap.push_mask(Gsk.MaskMode.ALPHA)
            snap.append_texture(textures[number], box)
            snap.pop()
            if len(paint) == 3:
                top, bottom, stops = paint
                snap.append_linear_gradient(
                    box, Graphene.Point().init(0, oy + top * k / s),
                    Graphene.Point().init(0, oy + bottom * k / s), [_stop(*each) for each in stops])
            else:
                snap.append_color(_colour(*paint), box)
            snap.pop()

    def _mask(self, fill, coats, k, x0, y0, w, h) -> Gdk.Texture:
        # The same memory every time: fresh pages cost more than wiping used ones.
        stride = (w + 3) & ~3
        if len(self._pad) < stride * h:
            self._pad = bytearray(max(stride * h, 1 << 20))
        surface = cairo.ImageSurface.create_for_data(self._pad, cairo.FORMAT_A8, w, h, stride)
        ctx = cairo.Context(surface)
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        ctx.paint()
        ctx.set_operator(cairo.OPERATOR_OVER)
        ctx.translate(-x0, -y0)
        ctx.scale(k, k)
        for layer, alpha in coats:
            ctx.set_source_rgba(0, 0, 0, alpha)
            fill(ctx, layer)
        surface.finish()
        data = GLib.Bytes.new(bytes(memoryview(self._pad)[:stride * h]))
        return Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.A8, data, stride)

    def _paint_shape(self, item, k, x0, y0, x1, y1) -> list[tuple[Gdk.Texture, int, int]]:
        """An arrow or a ring, painted once on a sheet that is kept, and only the parts
        with paint on them made into textures: most of a bowed arrow's box is empty."""
        w, h = x1 - x0, y1 - y0
        sheet = self._sheet
        if sheet is None or sheet.get_width() < w or sheet.get_height() < h:
            sheet = self._sheet = cairo.ImageSurface(
                cairo.FORMAT_ARGB32, max(w, sheet.get_width() if sheet else 1024),
                max(h, sheet.get_height() if sheet else 512))
        ctx = cairo.Context(sheet)
        ctx.rectangle(0, 0, w, h)
        ctx.clip()
        ctx.save()
        ctx.translate(-x0, -y0)
        ctx.scale(k, k)
        self._source.paint_item(ctx, item)
        ctx.restore()
        parts = [(0, 0, w, h)] if w * h <= CELL * CELL * 4 else occupied(item, k, x0, y0, w, h)
        tiles = []
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        for px, py, pw, ph in parts:
            piece = cairo.ImageSurface(cairo.FORMAT_ARGB32, pw, ph)
            copy = cairo.Context(piece)
            copy.set_operator(cairo.OPERATOR_SOURCE)
            copy.set_source_surface(sheet, -px, -py)
            copy.paint()
            tiles.append((texture_of(piece, opaque=False), x0 + px, y0 + py))
            ctx.rectangle(px, py, pw, ph)
        ctx.fill()
        return tiles

    # -- blur and pixelate -------------------------------------------------------------------

    def _preview(self, snap, item, k, s, ox, oy) -> None:
        """Good enough while the mouse moves: one rough copy of the whole picture,
        seen through the region. The exact pixels follow from a worker."""
        key = (item.kind, round(item.strength, 1))
        if key not in self._rough:
            surface, factor = self._source.rough(item.kind, item.strength)
            self._rough[key] = (texture_of(surface), factor)
        texture, factor = self._rough[key]
        x, y, w, h = item.bounds()
        f = k / s
        snap.push_clip(_rect(ox + x * f, oy + y * f, w * f, h * f))
        snap.append_scaled_texture(
            texture, Gsk.ScalingFilter.LINEAR if item.kind == "blur" else Gsk.ScalingFilter.NEAREST,
            _rect(ox, oy, texture.get_width() * factor * f, texture.get_height() * factor * f))
        snap.pop()

    def _ask_effect(self, item) -> None:
        source, key = self._source, item.look()
        if key in self._pending:
            return
        self._pending.add(key)
        frozen = item.copy()

        def work() -> None:
            try:
                source.make_effect(frozen)
            finally:
                GLib.idle_add(done)

        def done() -> bool:
            self._pending.discard(key)
            if self._source is source:
                self.queue_draw()
            return GLib.SOURCE_REMOVE

        self._work.submit(work)

    # -- handles, selection, crop -----------------------------------------------------------------

    def _frame(self, snap, x, y, w, h, t, colour) -> None:
        """A rectangle's outline from four thin strips: no surface the size of what it frames."""
        snap.append_color(colour, _rect(x, y, w, t))
        snap.append_color(colour, _rect(x, y + h - t, w, t))
        snap.append_color(colour, _rect(x, y + t, t, h - 2 * t))
        snap.append_color(colour, _rect(x + w - t, y + t, t, h - 2 * t))

    def _dots(self, snap, points, s, ox, oy) -> None:
        if self._handle is None or self._handle[0] != s:
            side = math.ceil((HANDLE + 4) * s)
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, side, side)
            ctx = cairo.Context(surface)
            mid = side / 2
            for radius, tone, alpha in ((HANDLE / 2 + 1.2, 0, 0.45), (HANDLE / 2, 1, 1),
                                        (HANDLE / 2 - 2.6, 0.13, 1)):
                ctx.arc(mid, mid, radius * s, 0, 2 * math.pi)
                ctx.set_source_rgba(tone, tone, tone, alpha)
                ctx.fill()
            self._handle = (s, texture_of(surface, opaque=False))
        texture = self._handle[1]
        side = texture.get_width() / s
        f = self.editor.view.scale
        for x, y in points:
            snap.append_texture(texture, _rect(round((ox + x * f - side / 2) * s) / s,
                                               round((oy + y * f - side / 2) * s) / s, side, side))

    def _selection(self, snap, item, s, ox, oy) -> None:
        handles, f = item.handles(), self.editor.view.scale
        if not item.framed:
            self._dots(snap, handles.values(), s, ox, oy)
            return
        x, y, w, h = item.bounds()
        x, y = round((ox + x * f) * s) / s, round((oy + y * f) * s) / s
        w, h = round(w * f * s) / s, round(h * f * s) / s
        self._frame(snap, x - 1 / s, y - 1 / s, w + 2 / s, h + 2 / s, 3 / s, _colour(0, 0, 0, 0.35))
        self._frame(snap, x, y, w, h, 1 / s, _colour(1, 1, 1, 0.95))
        self._dots(snap, handles.values(), s, ox, oy)

    def _crop(self, snap, crop, s, ox, oy, sheet) -> None:
        f = self.editor.view.scale
        x, y, w, h = crop.rect
        x, y = round((ox + x * f) * s) / s, round((oy + y * f) * s) / s
        w, h = round(w * f * s) / s, round(h * f * s) / s
        px, py, pw, ph = sheet.origin.x, sheet.origin.y, sheet.size.width, sheet.size.height
        shade = _colour(0, 0, 0, 0.58)
        snap.append_color(shade, _rect(px, py, pw, max(0, y - py)))
        snap.append_color(shade, _rect(px, y + h, pw, max(0, py + ph - y - h)))
        snap.append_color(shade, _rect(px, y, max(0, x - px), h))
        snap.append_color(shade, _rect(x + w, y, max(0, px + pw - x - w), h))
        third = _colour(1, 1, 1, 0.35)
        for i in (1, 2):
            snap.append_color(third, _rect(x + w * i / 3, y, 1 / s, h))
            snap.append_color(third, _rect(x, y + h * i / 3, w, 1 / s))
        self._frame(snap, x, y, w, h, 1 / s, _colour(1, 1, 1, 0.95))
        self._dots(snap, crop.handles().values(), s, ox, oy)


def _tiles(x0: int, y0: int, x1: int, y1: int):
    """Cut a box into pieces. A small one stays whole: every piece repeats the path."""
    if x1 <= x0 or y1 <= y0:
        return
    if (x1 - x0) * (y1 - y0) <= 4 * TILE * TILE:
        yield x0, y0, x1 - x0, y1 - y0
        return
    for ty in range(y0, y1, TILE):
        for tx in range(x0, x1, TILE):
            yield tx, ty, min(TILE, x1 - tx), min(TILE, y1 - ty)


def occupied(item, k: float, x0: int, y0: int, w: int, h: int) -> list[tuple[int, int, int, int]]:
    """Which parts of a mark's box have paint on them, as runs of cells side by side.

    A cell counts when an edge of the outline comes near it, or when it lies inside."""
    shape = item.shape()
    bx, by, _bw, _bh = extent(shape, (item.p0, item.p1))
    px, py, _pw, _ph = painted(item)
    pad = max(bx - px, by - py) + shape.round + (shape.width / 2 if shape.strokes else 0)
    cols, rows = -(-w // CELL), -(-h // CELL)
    full = [bytearray(cols) for _ in range(rows)]
    crossings: list[list[float]] = [[] for _ in range(rows)]
    f, reach = k / CELL, pad * k / CELL
    ox, oy = x0 / CELL, y0 / CELL
    filled = isinstance(item, Ellipse) and item.fill
    outline = shape.outline[:1] if filled else shape.outline
    loops = [(*polygon, polygon[0]) for polygon in outline]
    loops += [(*line, line[0]) if filled else line for line in shape.strokes]
    for number, loop in enumerate(loops):
        solid = number < len(outline) or filled
        # Two edges at a time: what matters is the box round them.
        points = [(x * f - ox, y * f - oy) for x, y in loop]
        for i in range(0, len(points) - 1, 2):
            xs, ys = zip(*points[i:i + 3])
            c0, c1 = max(0, int(min(xs) - reach)), min(cols, int(max(xs) + reach) + 1)
            if c1 > c0:
                marks = b"\1" * (c1 - c0)
                for r in range(max(0, int(min(ys) - reach)), min(rows, int(max(ys) + reach) + 1)):
                    full[r][c0:c1] = marks
        if solid:
            for (ax, ay), (x, y) in zip(points, points[1:]):
                # Rows whose middle line this edge crosses; for nearly every edge, none.
                a, b = math.floor(ay + 0.5), math.floor(y + 0.5)
                if a != b:
                    for r in range(max(0, min(a, b)), min(rows, max(a, b))):
                        crossings[r].append(ax + (r + 0.5 - ay) * (x - ax) / (y - ay))
    runs = []
    for r, row in enumerate(full):
        at = sorted(crossings[r])
        for a, b in zip(at[::2], at[1::2]):
            for c in range(max(0, int(a)), min(cols, int(b) + 1)):
                row[c] = 1
        c = 0
        while c < cols:
            if row[c]:
                start = c
                while c < cols and row[c]:
                    c += 1
                runs.append((start * CELL, r * CELL, min(w, c * CELL) - start * CELL,
                             min(h, (r + 1) * CELL) - r * CELL))
            else:
                c += 1
    return runs
