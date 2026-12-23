"""The editor: a card in the middle of the screen, over a dimmed desktop.

It is a layer surface like the clipboard, not an ordinary window, so it appears
at once, takes the keyboard without a fight with the window manager, and has
nothing to focus, tile, animate or lose behind another window. The card in the
middle is the window as far as anyone can tell.

Two keys matter and they are the two the whole tool is built around:
**Enter** saves (to the folder, to the clipboard, and into magpie) and
**Escape** closes without saving. Everything else is optional.

There is one bar, under the picture. What only matters for the tool in hand (the
style, the colour, the size) floats above it and is gone when no tool is. The
editor opens with none: just the picture.
"""

from __future__ import annotations

import gc
import copy
import math
import time
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gtk  # noqa: E402

from ..config import load  # noqa: E402
from . import icons, prefs, shapes, upscale  # noqa: E402
from .canvas import Canvas, _colour  # noqa: E402
from .crop import CropBox  # noqa: E402
from .curve import RingDraw  # noqa: E402
from .style import DIM, OPENING  # noqa: E402
from .emojipicker import EmojiPicker  # noqa: E402
from .model import (PALETTE, Arrow, Badge, Blur, Doc, Ellipse, Highlighter, Item,  # noqa: E402
                    Line, Pen, Pixelate, Rect, Redact, Sticker, Text, Tool, rgba)
from .overlay import as_layer  # noqa: E402
from .render import Renderer, from_pil, measure_text, paint_mark, to_pil  # noqa: E402
from .viewport import Viewport  # noqa: E402

__all__ = ["Editor"]

#: Stroke-width multipliers behind the four size buttons.
SIZES = (0.6, 1.0, 1.7, 2.7)
#: The same four for arrows and rings, which are already as fat as their length asks
#: for: at 2.7 times that, an arrow would be all head.
MARK_SIZES = (0.65, 1.0, 1.4, 1.9)

#: (tool, icon, tooltip, key). SELECT is what you have when you have no tool.
TOOLS = (
    (Tool.SELECT, "select", "No tool: select and move", "v"),
    (Tool.ARROW, "arrow", "Arrow", "a"),
    (Tool.LINE, "line", "Line", "l"),
    (Tool.RECT, "rect", "Box", "r"),
    (Tool.ELLIPSE, "ellipse", "Circle: loop round something, or drag corner to corner", "o"),
    (Tool.PEN, "pen", "Pen", "p"),
    (Tool.HIGHLIGHTER, "highlighter", "Highlighter", "h"),
    (Tool.TEXT, "text", "Text", "t"),
    (Tool.BADGE, "badge", "Numbered step", "n"),
    (Tool.BLUR, "blur", "Blur", "b"),
    (Tool.PIXELATE, "pixelate", "Pixelate", "x"),
    (Tool.REDACT, "redact", "Redact (solid bar)", "d"),
    (Tool.CROP, "crop", "Crop  (drag a box, Enter applies, Esc drops it)", "c"),
    (Tool.STICKER, "sticker", "Emoji", "e"),
)

#: On the bar, in this order; the others are behind "More".
#: Longest wait for the compositor to confirm a frame before going on without it.
HANDOVER_S = 0.3

FRONT = (Tool.ARROW, Tool.ELLIPSE, Tool.RECT, Tool.PEN, Tool.TEXT, Tool.BLUR, Tool.CROP, Tool.STICKER)
MORE = (Tool.LINE, Tool.HIGHLIGHTER, Tool.BADGE, Tool.PIXELATE, Tool.REDACT)

#: Where each kind of mark remembers its style.
STYLED = {"arrow": "arrow_style", "ellipse": "circle_style"}

#: Colour each tool starts with, as an index into PALETTE.
DEFAULT_COLOR = {Tool.HIGHLIGHTER: 2, Tool.REDACT: 8}

HANDLE_PX = 10.0  # reach of a handle in screen pixels, whatever the zoom
ZOOM_STEP = 1.15   # one wheel notch, one + or - key press
MAX_UPSCALED_PIXELS = 36_000_000   # the biggest picture a 2x/4x upscale may produce

CURSORS = {"nw": "nwse-resize", "se": "nwse-resize", "ne": "nesw-resize",
           "sw": "nesw-resize", "n": "ns-resize", "s": "ns-resize",
           "e": "ew-resize", "w": "ew-resize", "p0": "crosshair", "p1": "crosshair",
           "mid": "grab"}

# The card, in logical pixels.
PAD = 16            # round the picture
FOOT = 58           # under it, where the options float
BAR = 53
MIN_W, MIN_H = 880, 300


class _Dot(Gtk.DrawingArea):
    """A filled circle for the size buttons, coloured by CSS like an icon."""

    def __init__(self, radius: float) -> None:
        super().__init__()
        self.radius = radius
        self.set_content_width(22)
        self.set_content_height(22)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.set_draw_func(self._draw)
        self.connect("state-flags-changed", lambda *_: self.queue_draw())

    def _draw(self, _area, ctx, width, height) -> None:
        color = self.get_color()
        ctx.set_source_rgba(color.red, color.green, color.blue, color.alpha)
        ctx.arc(width / 2, height / 2, self.radius, 0, 2 * math.pi)
        ctx.fill()


class _Preview(Gtk.DrawingArea):
    """One style, shown by the painter that will draw it, in the colour it will have."""

    def __init__(self, editor: "Editor", style: str) -> None:
        super().__init__()
        self.editor, self.style = editor, style
        self.set_content_width(46)
        self.set_content_height(30)
        self.set_draw_func(self._draw)

    def _draw(self, _area, ctx, width, height) -> None:
        color = self.editor._color()
        if self.editor._subject() == "ellipse":
            item = Ellipse(p0=(8, 6), p1=(width - 8, height - 6), color=color, style=self.style,
                           size=1.25, unit=0.6)
        else:
            item = Arrow(p0=(4, height - 7), p1=(width - 5, 7), c1=(width * 0.35, height + 1),
                         c2=(width * 0.72, height - 7), color=color, style=self.style, unit=0.5,
                         size=1.1)
        paint_mark(ctx, item)


class _Backdrop(Gtk.Widget):
    """The frozen screen behind the card, for the few frames in which the region
    overlay leaves and the editor arrives. Without it the desktop shows in between."""

    def __init__(self) -> None:
        super().__init__()
        self.texture = None

    def set_texture(self, texture) -> None:
        self.texture = texture
        self.queue_draw()

    def do_snapshot(self, snap) -> None:
        if self.texture is None:
            return
        box = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
        snap.append_texture(self.texture, box)
        snap.append_color(_colour(0, 0, 0, DIM), box)


def _unfocusable(widget: Gtk.Widget) -> Gtk.Widget:
    """Buttons that keep the keyboard make Enter press *them* instead of saving."""
    widget.set_focusable(False)
    widget.set_focus_on_click(False)
    return widget


def _key_label(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text)
    label.add_css_class("key")
    label.set_valign(Gtk.Align.CENTER)
    return label


def _button(text: str, key: str, css: str, callback: Callable) -> Gtk.Button:
    box = Gtk.Box(spacing=0)
    box.append(Gtk.Label(label=text))
    box.append(_key_label(key))
    button = _unfocusable(Gtk.Button())
    button.set_child(box)
    button.add_css_class(css)
    button.connect("clicked", lambda *_: callback())
    return button


class Editor(Gtk.Window):
    def __init__(self, app: Gtk.Application, *, on_save: Callable, on_close: Callable,
                 recents_path=None) -> None:
        super().__init__(application=app, title="magpie-shot-editor")
        self.add_css_class("shot-editor")
        self.set_decorated(False)
        self._on_save, self._on_close = on_save, on_close

        # Per-picture state, set by open().
        self.doc = Doc(1, 1)
        self.renderer: Renderer | None = None
        self.view = Viewport(1, 1, 1, 1)
        self._ppl = 1.0                 # image pixels per logical pixel at "100 %"
        self._pointer = (0.0, 0.0)
        self._start_scale = 1.0         # what "fit" meant when the picture opened
        self._user_zoomed = False
        self._space = False             # Space held: drag pans
        self._pan: tuple[float, float, float, float] | None = None   # ox, oy, last dx, last dy
        self._destination = ""
        self._job: upscale.Job | None = None
        self._upscaled = 1
        self._crop: CropBox | None = None   # the box being shaped, not applied yet
        self.selected: Item | None = None
        self.editing: Item | None = None
        self._drag: tuple | None = None
        self._eat_release: set[int] = set()
        self.picker_open = False
        self.more_open = False
        self._path: list[tuple[float, float]] = []      # what the hand drew, for an arrow
        self._ring: RingDraw | None = None
        self._syncing = False           # buttons are being set, not pressed
        self._animate = True
        self._on_shown: Callable | None = None

        # Drawing state that outlives a picture.
        self.tool = Tool.SELECT
        self.styles = {kind: prefs.get(key, shapes.STYLES, shapes.STYLES[0])
                       for kind, key in STYLED.items()}
        self.color_index = 0
        self.tool_color: dict[Tool, int] = dict(DEFAULT_COLOR)
        self.size_index = 1
        self.fill = False

        as_layer(self, None)
        self._build(recents_path)
        self.connect("map", self._mapped)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._pressed)
        keys.connect("key-released", self._released)
        self.add_controller(keys)

    @property
    def scale(self) -> float:
        """Screen pixels per image pixel; the viewport owns it."""
        return self.view.scale

    # -- building -----------------------------------------------------------

    def _build(self, recents_path) -> None:
        self.backdrop = _Backdrop()
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.add_css_class("card")
        self.card.set_overflow(Gtk.Overflow.HIDDEN)
        self.card.set_halign(Gtk.Align.CENTER)
        self.card.set_valign(Gtk.Align.CENTER)
        root = Gtk.Overlay()
        root.set_child(self.backdrop)
        root.add_overlay(self.card)
        self.set_child(root)

        # Clicking the dimmed area around the card does nothing; it must not
        # fall through to the desktop either, and a layer surface that covers
        # the monitor already guarantees that.

        self.canvas = Canvas(self)
        self.overlay = Gtk.Overlay()
        self.overlay.add_css_class("stage")
        self.overlay.set_child(self.canvas)
        self.overlay.set_hexpand(True)
        self.overlay.set_vexpand(True)
        self.card.append(self.overlay)
        self._build_text_entry()
        self.pill = self._options()
        self.overlay.add_overlay(self.pill)
        self.card.append(self._bar())

        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag_update)
        drag.connect("drag-end", self._drag_end)
        self.canvas.add_controller(drag)

        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._clicked)
        self.canvas.add_controller(click)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._hover)
        self.canvas.add_controller(motion)

        # Looking around: wheel zooms, middle button (or Space) drags, pinch zooms.
        pan = Gtk.GestureDrag()
        pan.set_button(2)
        pan.connect("drag-begin", self._pan_begin)
        pan.connect("drag-update", self._pan_update)
        pan.connect("drag-end", self._pan_end)
        self.canvas.add_controller(pan)
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._scrolled)
        self.canvas.add_controller(scroll)
        self._pinch_from = 1.0
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", lambda *_: setattr(self, "_pinch_from", self.view.scale))
        pinch.connect("scale-changed", self._pinched)
        self.canvas.add_controller(pinch)

        self.picker = EmojiPicker(recents_path)
        self.picker.set_position(Gtk.PositionType.TOP)
        self.picker.set_parent(self._tool_buttons[Tool.STICKER])
        self.picker.connect("picked", self._sticker_picked)
        self.picker.connect("sharpened", self._sticker_sharpened)
        self.picker.connect("closed", self._picker_closed)
        # Esc is the search field's own key and would end there: it closes the list.
        self.picker.search.connect("stop-search", self._leave_picker)

    def _bar(self) -> Gtk.Widget:
        """Tools on the left, the way out on the right."""
        bar = Gtk.Box(spacing=2)
        bar.add_css_class("bar")
        about = {tool: (icon, tip, key) for tool, icon, tip, key in TOOLS}
        self._tool_buttons: dict[Tool, Gtk.ToggleButton] = {}
        for tool in FRONT:
            icon, tip, key = about[tool]
            button = _unfocusable(Gtk.ToggleButton())
            button.add_css_class("tool")
            button.set_child(icons.Icon(icon, 20))
            button.set_tooltip_text(f"{tip}  ({key.upper()})")
            button.connect("clicked", self._tool_clicked, tool)
            self._tool_buttons[tool] = button
            bar.append(button)

        self.more_icon = icons.Icon("more", 20)
        self.more_button = _unfocusable(Gtk.ToggleButton())
        self.more_button.add_css_class("tool")
        self.more_button.set_child(self.more_icon)
        self.more_button.set_tooltip_text("More tools")
        self.more_button.connect("clicked", lambda *_: self._open_more())
        bar.append(self.more_button)
        self.more = Gtk.Popover()
        self.more.add_css_class("more")
        self.more.set_has_arrow(False)
        self.more.set_position(Gtk.PositionType.TOP)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for tool in MORE:
            icon, tip, key = about[tool]
            row = Gtk.Box(spacing=10)
            row.append(icons.Icon(icon, 20))
            name = Gtk.Label(label=tip, xalign=0)
            name.set_hexpand(True)
            row.append(name)
            row.append(_key_label(key.upper()))
            button = _unfocusable(Gtk.Button())
            button.set_child(row)
            button.connect("clicked", lambda _b, t=tool: self._take_from_more(t))
            rows.append(button)
        self.more.set_child(rows)
        self.more.set_parent(self.more_button)
        self.more.connect("closed", self._more_closed)

        bar.append(self._sep())
        self.undo_button = self._action("undo", "Undo  (Ctrl+Z)", self._undo)
        self.redo_button = self._action("redo", "Redo  (Ctrl+Shift+Z)", self._redo)
        self.delete_button = self._action("trash", "Delete selected  (Del)", self._delete)
        for b in (self.undo_button, self.redo_button, self.delete_button):
            bar.append(b)

        #: Only ever says something is not as usual: the drive is missing.
        self.info = Gtk.Label(xalign=1)
        self.info.add_css_class("info")
        self.info.set_hexpand(True)
        bar.append(self.info)

        self.up_box = Gtk.Box(spacing=4)
        self.up_box.add_css_class("upscale")
        self.up_box.set_valign(Gtk.Align.CENTER)
        self.up_label = Gtk.Label(label="Upscale")
        self.up_box.append(self.up_label)
        self.up_buttons: dict[int, Gtk.Button] = {}
        for factor in (2, 4):
            b = _unfocusable(Gtk.Button(label=f"{factor}×"))
            b.add_css_class("up")
            b.set_tooltip_text(f"AI upscale to {factor}× size  ({'U' if factor == 2 else 'Shift+U'})")
            b.connect("clicked", lambda _b, f=factor: self._upscale(f))
            self.up_buttons[factor] = b
            self.up_box.append(b)
        self.up_box.set_visible(upscale.available())
        bar.append(self.up_box)

        self.zoom_button = _unfocusable(Gtk.Button(label="100 %"))
        self.zoom_button.add_css_class("zoom")
        self.zoom_button.set_valign(Gtk.Align.CENTER)
        self.zoom_button.connect("clicked", lambda *_: self._zoom_fit())
        bar.append(self.zoom_button)
        close = _button("Close", "Esc", "ghost", self.cancel)
        close.set_margin_end(4)
        bar.append(close)
        self.save_button = _button("Save", "Enter", "cta", self.save)
        bar.append(self.save_button)
        return bar

    def _action(self, icon: str, tip: str, callback: Callable) -> Gtk.Button:
        button = _unfocusable(Gtk.Button())
        button.add_css_class("action")
        button.set_child(icons.Icon(icon, 20))
        button.set_tooltip_text(tip)
        button.connect("clicked", lambda *_: callback())
        return button

    def _options(self) -> Gtk.Widget:
        bar = Gtk.Box(spacing=2)
        bar.add_css_class("pill")
        bar.set_halign(Gtk.Align.CENTER)
        bar.set_valign(Gtk.Align.END)
        bar.set_margin_bottom(8)
        bar.set_visible(False)

        self.style_box = Gtk.Box(spacing=2)
        self._style_buttons: dict[str, Gtk.ToggleButton] = {}
        for style in shapes.STYLES:
            button = _unfocusable(Gtk.ToggleButton())
            button.add_css_class("style")
            button.set_child(_Preview(self, style))
            button.connect("clicked", lambda _b, name=style: self._set_style(name))
            self._style_buttons[style] = button
            self.style_box.append(button)
        bar.append(self.style_box)
        self.style_sep = self._sep()
        bar.append(self.style_sep)

        self.swatch_box = Gtk.Box(spacing=0)
        self._swatches: list[Gtk.ToggleButton] = []
        group = None
        for i, colour in enumerate(PALETTE):
            swatch = _unfocusable(Gtk.ToggleButton())
            swatch.add_css_class("swatch")
            swatch.set_valign(Gtk.Align.CENTER)
            swatch.add_css_class(f"sw{i}")
            swatch.set_tooltip_text(f"Colour {i + 1}  ({i + 1})")
            if group is None:
                group = swatch
            else:
                swatch.set_group(group)
            swatch.connect("toggled", self._swatch_toggled, i)
            self._swatches.append(swatch)
            self.swatch_box.append(swatch)
        bar.append(self.swatch_box)

        self.size_sep = self._sep()
        bar.append(self.size_sep)
        self.size_box = Gtk.Box(spacing=0)
        self._sizes: list[Gtk.ToggleButton] = []
        group = None
        for i, radius in enumerate((2.2, 3.6, 5.2, 7.4)):
            button = _unfocusable(Gtk.ToggleButton())
            button.add_css_class("size")
            button.set_child(_Dot(radius))
            button.set_tooltip_text("Size  ([ and ])")
            if group is None:
                group = button
            else:
                button.set_group(group)
            button.connect("toggled", self._size_toggled, i)
            self._sizes.append(button)
            self.size_box.append(button)
        bar.append(self.size_box)

        self.fill_sep = self._sep()
        bar.append(self.fill_sep)
        self.fill_button = _unfocusable(Gtk.ToggleButton())
        self.fill_button.add_css_class("tool")
        self.fill_button.set_child(icons.Icon("fill", 20))
        self.fill_button.set_tooltip_text("Filled  (F)")
        self.fill_button.connect("toggled", self._fill_toggled)
        bar.append(self.fill_button)
        return bar

    def _sep(self) -> Gtk.Widget:
        sep = Gtk.Box()
        sep.add_css_class("sep")
        return sep

    def _build_text_entry(self) -> None:
        self.entry = Gtk.TextView()
        self.entry.add_css_class("annotation")
        self.entry.set_wrap_mode(Gtk.WrapMode.NONE)
        self.entry.set_halign(Gtk.Align.START)
        self.entry.set_valign(Gtk.Align.START)
        self.entry.set_visible(False)
        self.entry.set_accepts_tab(False)
        self.buffer = self.entry.get_buffer()
        self.tag = self.buffer.create_tag("all")
        self.buffer.connect("changed", self._text_changed)
        self.overlay.add_overlay(self.entry)

    # -- opening and closing ------------------------------------------------

    def open(self, image: cairo.ImageSurface, gdk_monitor, pixels_per_logical: float,
             destination: str = "", *, backdrop=None, on_shown: Callable | None = None) -> None:
        """Show `image` for editing on `gdk_monitor`. Nothing is saved until Enter.

        `backdrop` is the frozen screen the picture was cut from; it stays behind the
        card until the editor's own first frame is out, and then `on_shown` is called,
        which is when whatever was on screen before may go."""
        from gi.repository import Gtk4LayerShell

        self._cancel_job()
        self._animate = load().shot_animation
        Gtk4LayerShell.set_monitor(self, gdk_monitor)
        self.doc = Doc(image.get_width(), image.get_height())
        self.renderer = Renderer(image)
        self.doc.base = self.renderer
        self._crop = None
        self.selected = None
        self.editing = None
        self._drag = None
        self._pan = None
        self._space = False
        self._upscaled = 1
        self._destination = destination
        self._eat_release.clear()
        self.entry.set_visible(False)

        geometry = gdk_monitor.get_geometry()
        avail_w = geometry.width * 0.95 - 2 * PAD
        avail_h = geometry.height * 0.94 - PAD - FOOT - BAR
        # One image pixel on one device pixel whenever that fits; if not, as big as
        # fits, in a size that is a whole number of device pixels.
        natural = 1.0 / pixels_per_logical
        scale = min(natural, avail_w / self.doc.width, avail_h / self.doc.height)
        if scale < natural:
            scale = (max(1, math.floor(self.doc.width * scale * pixels_per_logical))
                     / (self.doc.width * pixels_per_logical))
        # The card is sized for the picture as it first appears; from then on the
        # canvas is a window onto it that can be zoomed and moved.
        view_w = max(math.ceil(self.doc.width * scale) + 2 * PAD, MIN_W)
        view_h = max(math.ceil(self.doc.height * scale) + PAD + FOOT, MIN_H)
        self.overlay.set_size_request(view_w, view_h)
        self._ppl = pixels_per_logical
        self._new_view(view_w, view_h, scale)
        self.canvas.show(self.renderer)

        self._on_shown = on_shown
        self.backdrop.set_texture(backdrop)
        self._set_tool(Tool.SELECT, force=True)
        self._refresh_actions()
        self._refresh_info()
        self.present()

    def _new_view(self, view_w: float, view_h: float, scale: float | None = None) -> None:
        """A fresh viewport on the current picture, centred, at `scale` (or fit)."""
        self.view = Viewport(self.doc.width, self.doc.height, view_w, view_h,
                             device_ratio=self._ppl, head=PAD, foot=FOOT)
        if scale is None:
            scale = self.view.fit
        self._start_scale = scale
        self._user_zoomed = False
        self.view.max_zoom = max(32.0, scale)
        self.view.reset(scale)

    def save(self) -> None:
        self._finish_text()
        if self.renderer is None or self._sharpening():
            return  # an emoji is still being upscaled; Save comes back when it lands
        renderer, items = self.renderer, copy.deepcopy(self.doc.items)
        self._close()
        self._on_save(renderer, items)

    def cancel(self) -> None:
        self._finish_text(discard=True)
        self._close()
        self._on_close()

    def _mapped(self, *_args) -> None:
        # The class is what plays the animation (style.py); adding it as the window
        # appears restarts it for every screenshot. Coming from the region overlay
        # only the card fades: the screen behind it is already dim.
        if self._animate:
            self.add_css_class(OPENING)
            if self.backdrop.texture is None:
                self.add_css_class("dimming")
        # A frame that is painted is not yet on the monitor: the first one, with all its
        # new textures, takes some 70 ms more. So this waits for the compositor to say
        # that it was shown, lets the overlay go, waits again, and drops the backdrop.
        clock = self.get_frame_clock()
        steps = [self._handed_over, lambda: self.backdrop.set_texture(None)]
        state = {"timings": None, "since": 0.0}

        def painted(*_a) -> None:
            timings, now = state["timings"], time.monotonic()
            if timings is None:
                state["timings"], state["since"] = clock.get_current_timings(), now
            elif timings.get_complete() or now - state["since"] > HANDOVER_S:
                steps.pop(0)()
                state["timings"] = None
            if steps:
                self.backdrop.queue_draw()
            else:
                clock.disconnect(state["id"])

        state["id"] = clock.connect("after-paint", painted)
        self.backdrop.queue_draw()

    def _handed_over(self) -> None:
        shown, self._on_shown = self._on_shown, None
        if shown is not None:
            shown()

    def _close(self) -> None:
        self._cancel_job()
        self.remove_css_class(OPENING)
        self.remove_css_class("dimming")
        self.picker.popdown()
        self.more.popdown()
        self.set_visible(False)
        self.backdrop.set_texture(None)
        self._handed_over()
        self.renderer = None
        self.canvas.show(None)
        self._crop = None
        self.selected = self.editing = None

    # -- tool state ---------------------------------------------------------

    def _tool_clicked(self, _button, tool: Tool) -> None:
        """A click on the tool in hand puts it down."""
        self._set_tool(Tool.SELECT if tool is self.tool else tool)
        self._sync_tools()      # GTK has toggled the button by itself; say what is true

    def _set_tool(self, tool: Tool, force: bool = False) -> None:
        if tool is Tool.STICKER:
            # The emoji tool is a picker, not a mode: pick one and it lands on
            # the picture, ready to move.
            self._open_picker()
            return
        if tool is self.tool and not force:
            return
        self._finish_text()
        if tool is not Tool.CROP:
            self._crop = None
        self.tool = tool
        if tool is not Tool.SELECT:
            self._select(None)
        self.color_index = self.tool_color.get(tool, self.color_index)
        self._sync_tools()
        self._sync_options()
        if tool in (Tool.BLUR, Tool.PIXELATE):
            self.canvas.prepare(tool.value, self._strength())
        self.canvas.set_cursor_from_name("default" if tool is Tool.SELECT else "crosshair")
        self.canvas.queue_draw()

    def _sync_tools(self) -> None:
        for tool, button in self._tool_buttons.items():
            button.set_active(tool is self.tool)
        hidden = self.tool in MORE
        self.more_button.set_active(hidden)
        self.more_icon.set_icon(next(icon for t, icon, *_ in TOOLS if t is self.tool)
                                if hidden else "more")

    def _open_more(self) -> None:
        self._sync_tools()
        if self.tool in MORE:       # the button stands for the tool: put it down
            self._set_tool(Tool.SELECT)
            return
        self._finish_text()
        self.more_open = True
        self.more.popup()

    def _take_from_more(self, tool: Tool) -> None:
        self.more.popdown()
        self._set_tool(tool)

    def _more_closed(self, _popover) -> None:
        self.more_open = False

    def _subject(self) -> str:
        """What the options are about: the selected mark, or else the tool."""
        return self.selected.kind if self.selected is not None else self.tool.value

    def _sync_options(self) -> None:
        """Show only the controls that mean something for what is selected."""
        subject = self._subject()
        has_style = subject in STYLED
        has_colour = subject not in ("blur", "pixelate", "select", "crop", "sticker")
        has_size = subject not in ("redact", "select", "crop")
        has_fill = subject in ("rect", "ellipse")
        self._syncing = True
        try:
            self.style_box.set_visible(has_style)
            self.style_sep.set_visible(has_style)
            if has_style:
                now = getattr(self.selected, "style", self.styles[subject])
                for name, button in self._style_buttons.items():
                    button.set_active(name == now)
                    button.get_child().queue_draw()
                    button.set_tooltip_text(
                        f"{shapes.LABELS[name]}  ({'A' if subject == 'arrow' else 'O'} for the next)")
                size = getattr(self.selected, "size", None)
                if size in MARK_SIZES:
                    self.size_index = MARK_SIZES.index(size)
            self.swatch_box.set_visible(has_colour)
            self.size_sep.set_visible(has_colour and has_size)
            self.size_box.set_visible(has_size)
            self.fill_sep.set_visible(has_fill)
            self.fill_button.set_visible(has_fill)
            if has_fill:
                self.fill_button.set_active(bool(getattr(self.selected, "fill", self.fill)))
            self._swatches[self.color_index].set_active(True)
            self._sizes[self.size_index].set_active(True)
        finally:
            self._syncing = False
        shown = has_style or has_colour or has_size or has_fill
        if shown and not self.pill.get_visible() and self._animate:
            self.pill.remove_css_class(OPENING)
            self.pill.add_css_class(OPENING)
        self.pill.set_visible(shown)

    def _set_style(self, style: str) -> None:
        """Pick a style: for the selected mark, for the next one, and for next time."""
        kind = self._subject()
        if kind not in STYLED:
            return
        self.styles[kind] = style
        prefs.put(**{STYLED[kind]: style})
        item = self.selected
        if item is not None and item.style != style:
            self.doc.checkpoint()
            item.style = style
            self._changed()
        self._sync_options()

    def _next_style(self) -> None:
        now = getattr(self.selected, "style", None) or self.styles[self._subject()]
        self._set_style(shapes.STYLES[(shapes.STYLES.index(now) + 1) % len(shapes.STYLES)])

    def _swatch_toggled(self, button: Gtk.ToggleButton, index: int) -> None:
        if self._syncing or not button.get_active():
            return
        changed = index != self.color_index
        self.color_index = index
        self.tool_color[self.tool] = index
        item = self.selected
        if (changed and item is not None and hasattr(item, "color")
                and not isinstance(item, (Blur, Pixelate))):
            self.doc.checkpoint()
            item.color = self._color()
            self._changed()
        for style in self._style_buttons.values():
            style.get_child().queue_draw()

    def _size_toggled(self, button: Gtk.ToggleButton, index: int) -> None:
        if self._syncing or not button.get_active():
            return
        self.size_index = index
        if self.tool in (Tool.BLUR, Tool.PIXELATE):
            self.canvas.prepare(self.tool.value, self._strength())
        if self.selected is not None:
            self.doc.checkpoint()
            self._apply_size(self.selected)
            self._changed()

    def _fill_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._syncing:
            return
        self.fill = button.get_active()
        item = self.selected
        if item is not None and hasattr(item, "fill") and item.fill != self.fill:
            self.doc.checkpoint()
            item.fill = self.fill
            self._changed()

    def _color(self) -> tuple[float, float, float, float]:
        return rgba(PALETTE[self.color_index])

    def _factor(self) -> float:
        return SIZES[self.size_index]

    def _strength(self) -> float:
        """How hard blur and pixelate work, for a picture of this size."""
        return max(6.0, max(self.doc.width, self.doc.height) / 90) * self._factor()

    def _apply_size(self, item: Item) -> None:
        f, doc = self._factor(), self.doc
        if isinstance(item, (Arrow, Ellipse)):
            item.size = MARK_SIZES[self.size_index]
        elif isinstance(item, (Line, Rect, Pen, Highlighter)):
            item.width = doc.default_width() * f
        elif isinstance(item, Text):
            item.size = doc.default_text_size() * f
            measure_text(item)
        elif isinstance(item, Badge):
            item.radius = doc.badge_radius() * f
        elif isinstance(item, (Blur, Pixelate)):
            item.strength = self._strength()
        elif isinstance(item, Sticker):
            item.size = doc.default_text_size() * 3.4 * f

    def _select(self, item: Item | None) -> None:
        self.selected = item
        if item is not None:
            color = getattr(item, "color", None)
            if color is not None and not isinstance(item, (Blur, Pixelate)):
                for i, hexcolor in enumerate(PALETTE):
                    if all(abs(a - b) < 0.01 for a, b in zip(rgba(hexcolor)[:3], color[:3])):
                        self.color_index = i
                        break
        self._sync_options()
        self._refresh_actions()
        self.canvas.queue_draw()

    def _refresh_actions(self) -> None:
        self.undo_button.set_sensitive(self.doc.can_undo)
        self.redo_button.set_sensitive(self.doc.can_redo)
        self.delete_button.set_sensitive(self.selected is not None)
        busy = self._sharpening()
        self.save_button.set_sensitive(not busy)
        self.save_button.get_child().get_first_child().set_label(
            "Sharpening emoji…" if busy else "Save")

    def _changed(self) -> None:
        self._refresh_actions()
        self.canvas.queue_draw()

    # -- pointer ------------------------------------------------------------

    def _pos(self, x: float, y: float) -> tuple[float, float]:
        return self.view.to_image(x, y)

    def _handle_at(self, item: Item | None, x: float, y: float) -> str | None:
        if item is None:
            return None
        reach = HANDLE_PX / self.scale
        near = [(math.hypot(x - hx, y - hy), name) for name, (hx, hy) in item.handles().items()]
        distance, name = min(near, default=(reach + 1, None))
        return name if distance <= reach else None

    def _hover(self, _controller, sx: float, sy: float) -> None:
        self._pointer = (sx, sy)
        if self._drag is not None or self.renderer is None:
            return
        if self._space:
            self.canvas.set_cursor_from_name("grab")
            return
        x, y = self._pos(sx, sy)
        if self.tool is Tool.CROP:
            name = self._crop_handle_at(x, y)
            inside = self._crop is not None and self._crop.contains(x, y)
            self.canvas.set_cursor_from_name(
                CURSORS.get(name, "default") if name else "move" if inside else "crosshair")
            return
        name = self._handle_at(self.selected, x, y)
        if name:
            cursor = CURSORS.get(name, "default")
        elif self.tool is Tool.SELECT:
            cursor = "move" if self.doc.pick(x, y, 6 / self.scale) else "default"
        else:
            cursor = "crosshair"
        self.canvas.set_cursor_from_name(cursor)

    def _clicked(self, _gesture, n_press: int, sx: float, sy: float) -> None:
        if n_press != 2 or self.renderer is None:
            return
        if self.tool is Tool.CROP:
            x, y = self._pos(sx, sy)
            if self._crop is not None and self._crop.contains(x, y):
                self._apply_crop()
            return
        item = self.doc.pick(*self._pos(sx, sy), 6 / self.scale)
        if isinstance(item, Text):
            self._edit_text(item)

    def _drag_begin(self, gesture, sx: float, sy: float) -> None:
        # Every move makes a few thousand short-lived points, enough to set off
        # Python's garbage collector in the middle of a stroke. It can wait.
        gc.disable()
        self._drag_from(gesture, sx, sy)

    def _drag_from(self, _gesture, sx: float, sy: float) -> None:
        if self.renderer is None:
            return
        self.canvas.grab_focus()
        if self._space:
            self._pan_begin(_gesture, sx, sy)
            self._drag = ("pan",)
            return
        self._finish_text()
        x, y = self._pos(sx, sy)

        if self.tool is Tool.CROP:
            self._crop_begin(x, y)
            return

        name = self._handle_at(self.selected, x, y)
        if name is not None:
            self.doc.checkpoint()
            self._drag = ("handle", self.selected, name, x, y)
            return

        tool = self.tool
        if tool is Tool.SELECT:
            item = self.doc.pick(x, y, 6 / self.scale)
            self._select(item)
            if item is not None:
                self.doc.checkpoint()
                self.doc.raise_to_top(item.id)
                self._drag = ("move", item, x, y, False)
            return

        if tool is Tool.TEXT:
            existing = self.doc.pick(x, y, 6 / self.scale)
            if isinstance(existing, Text):
                self._edit_text(existing)
            else:
                self._new_text(x, y)
            return

        self.doc.checkpoint()
        self._path, self._ring = [(x, y)], RingDraw(x, y)
        item = self._make(tool, x, y)
        self.doc.add(item)
        self._select(item)
        if tool is Tool.BADGE:
            self._drag = ("placed", item, x, y)
        else:
            self._drag = ("draw", item, x, y)
        self.canvas.queue_draw()

    def _make(self, tool: Tool, x: float, y: float) -> Item:
        color, doc, f = self._color(), self.doc, self._factor()
        width = doc.default_width() * f
        if tool is Tool.ARROW:
            return Arrow(p0=(x, y), p1=(x, y), color=color, style=self.styles["arrow"],
                         size=MARK_SIZES[self.size_index], unit=doc.unit)
        if tool is Tool.LINE:
            return Line(p0=(x, y), p1=(x, y), color=color, width=width)
        if tool is Tool.RECT:
            return Rect(p0=(x, y), p1=(x, y), color=color, width=width, fill=self.fill)
        if tool is Tool.ELLIPSE:
            return Ellipse(p0=(x, y), p1=(x, y), color=color, style=self.styles["ellipse"],
                           size=MARK_SIZES[self.size_index], unit=doc.unit, fill=self.fill)
        if tool is Tool.PEN:
            return Pen(points=[(x, y)], color=color, width=width)
        if tool is Tool.HIGHLIGHTER:
            return Highlighter(points=[(x, y)], color=color, width=width)
        if tool is Tool.BADGE:
            return Badge(x=x, y=y, n=doc.next_badge(), color=color, radius=doc.badge_radius() * f)
        strength = self._strength()
        if tool is Tool.BLUR:
            return Blur(p0=(x, y), p1=(x, y), strength=strength)
        if tool is Tool.PIXELATE:
            return Pixelate(p0=(x, y), p1=(x, y), strength=strength)
        return Redact(p0=(x, y), p1=(x, y), color=color)

    def _drag_update(self, gesture, dx: float, dy: float) -> None:
        if self._drag is None:
            return
        if self._drag[0] == "pan":
            self._pan_update(gesture, dx, dy)
            return
        _, sx, sy = gesture.get_start_point()
        x, y = self._pos(sx + dx, sy + dy)
        kind = self._drag[0]
        shift = bool(gesture.get_current_event_state() & Gdk.ModifierType.SHIFT_MASK)

        if kind.startswith("crop"):
            self._crop_update(kind, x, y, shift)
            self.canvas.queue_draw()
            return
        if kind == "move":
            _, item, lx, ly, moved = self._drag
            item.translate(x - lx, y - ly)
            self._drag = ("move", item, x, y, moved or (x != lx or y != ly))
        elif kind == "handle":
            _, item, name, *_ = self._drag
            item.drag_handle(name, x, y, keep_ratio=shift)
            if isinstance(item, Text):
                measure_text(item)
        elif kind == "draw":
            item = self._drag[1]
            if isinstance(item, (Pen, Highlighter)):
                last = item.points[-1]
                if math.hypot(x - last[0], y - last[1]) * self.scale >= 1.5:
                    item.points.append((x, y))
            elif isinstance(item, Arrow):
                # The curve is the hand's: every move refits it to the whole path.
                if math.dist(self._path[-1], (x, y)) * self.scale >= 1.0 or len(self._path) < 2:
                    self._path.append((x, y))
                else:
                    self._path[-1] = (x, y)
                item.follow(self._path, straight=shift)
            elif isinstance(item, Ellipse):
                item.p0, item.p1 = self._ring.to(x, y, square=shift)
            elif isinstance(item, Line):
                item.drag_handle("p1", x, y, keep_ratio=shift)
            else:
                self._drag_box(item, x, y, shift)
        elif kind == "placed":
            # A badge follows the pointer until it is let go.
            _, item, lx, ly = self._drag
            item.translate(x - lx, y - ly)
            self._drag = ("placed", item, x, y)
        self.canvas.queue_draw()

    def _drag_box(self, item, x: float, y: float, shift: bool) -> None:
        """Rectangles and the regions: the corner you started at stays put."""
        start = self._drag[2], self._drag[3]
        if shift:
            side = max(abs(x - start[0]), abs(y - start[1]))
            x = start[0] + math.copysign(side, x - start[0] or 1)
            y = start[1] + math.copysign(side, y - start[1] or 1)
        item.p0, item.p1 = start, (x, y)

    def _drag_end(self, _gesture, _dx, _dy) -> None:
        gc.enable()
        drag, self._drag = self._drag, None
        if drag is None:
            return
        if drag[0] == "pan":
            self._pan_end(_gesture, _dx, _dy)
            return
        if drag[0].startswith("crop"):
            if self._crop is not None and not self._crop.big_enough:
                self._crop = None    # a click, or a sliver: nothing to crop
            self.canvas.queue_draw()
            return
        kind, item = drag[0], drag[1]
        if kind == "move" and not drag[4]:
            self.doc.discard_checkpoint()
        elif kind == "draw" and self._degenerate(item):
            self.doc.discard_checkpoint()
            self.doc.remove(item.id)
            self._select(None)
        elif kind == "draw" and self._animate and isinstance(item, (Arrow, Ellipse)):
            self.canvas.pop(item.id)
        self._refresh_actions()
        self.canvas.queue_draw()

    def _degenerate(self, item: Item) -> bool:
        reach = 4 / self.scale
        if isinstance(item, (Arrow, Line)):
            return item.length() < reach
        if isinstance(item, (Rect, Ellipse, Blur, Pixelate, Redact)):
            _, _, w, h = item.bounds()
            return w < reach and h < reach
        return False

    # -- crop ---------------------------------------------------------------

    def _crop_handle_at(self, x: float, y: float) -> str | None:
        if self._crop is None:
            return None
        reach = HANDLE_PX / self.scale
        for name, (hx, hy) in self._crop.handles().items():
            if math.hypot(x - hx, y - hy) <= reach:
                return name
        return None

    def _crop_begin(self, x: float, y: float) -> None:
        name = self._crop_handle_at(x, y)
        if name is not None:
            self._drag = ("crop-handle", name)
        elif self._crop is not None and self._crop.contains(x, y):
            self._drag = ("crop-move", x, y)
        else:
            self._drag = ("crop-new", x, y)

    def _crop_update(self, kind: str, x: float, y: float, shift: bool) -> None:
        if kind == "crop-new":
            if self._crop is None:
                self._crop = CropBox(self.doc.width, self.doc.height)
            self._crop.draw_to((self._drag[1], self._drag[2]), x, y, keep_ratio=shift)
        elif self._crop is None:
            return
        elif kind == "crop-move":
            _, lx, ly = self._drag
            self._crop.move(x - lx, y - ly)
            self._drag = ("crop-move", x, y)
        else:
            self._crop.drag_handle(self._drag[1], x, y, keep_ratio=shift)

    def _apply_crop(self) -> None:
        crop = self._crop
        if (crop is None or not crop.big_enough or self.renderer is None
                or self._job is not None or self._sharpening()):
            return
        box = crop.box()
        self._crop = None
        if box == (0, 0, self.doc.width, self.doc.height):
            self.canvas.queue_draw()     # the whole picture: nothing to cut
            return
        renderer = self.renderer.cropped(*box)
        self.doc.crop(*box, renderer)
        self.renderer = renderer
        self._refit()
        self.canvas.show(renderer)
        self._select(None)
        self._refresh_info()

    def _refit(self) -> None:
        """A fresh viewport for a picture whose size changed (crop, undo of a crop),
        at the size `open()` would have chosen: never bigger than 100 %."""
        vw, vh = self.view.view_w, self.view.view_h
        probe = Viewport(self.doc.width, self.doc.height, vw, vh, device_ratio=self._ppl,
                         head=PAD, foot=FOOT)
        self._new_view(vw, vh, min(probe.fit, 1.0 / self._ppl))

    # -- text ---------------------------------------------------------------

    def _new_text(self, x: float, y: float) -> None:
        self.doc.checkpoint()
        item = Text(x=x, y=y, text="", color=self._color(),
                    size=self.doc.default_text_size() * self._factor())
        measure_text(item)
        self.doc.add(item)
        self._select(item)
        self._begin_editing(item, new=True)

    def _edit_text(self, item: Text) -> None:
        self.doc.checkpoint()
        self._select(item)
        self._begin_editing(item, new=False)

    def _begin_editing(self, item: Text, new: bool) -> None:
        self.editing = item
        self._editing_new = new
        self.buffer.set_text(item.text)
        self._style_entry(item)
        sx, sy = self.view.to_screen(item.x, item.y)
        self.entry.set_margin_start(round(sx))
        self.entry.set_margin_top(round(sy))
        self.entry.set_visible(True)
        self.entry.grab_focus()
        self.buffer.place_cursor(self.buffer.get_end_iter())
        self.canvas.queue_draw()

    def _style_entry(self, item: Text) -> None:
        r, g, b, _ = item.color
        self.tag.set_property("font", f"IBM Plex Sans SemiBold {item.size * self.scale}px")
        rgba_ = Gdk.RGBA()
        rgba_.red, rgba_.green, rgba_.blue, rgba_.alpha = r, g, b, 1.0
        self.tag.set_property("foreground-rgba", rgba_)
        self.buffer.apply_tag(self.tag, self.buffer.get_start_iter(), self.buffer.get_end_iter())

    def _text_changed(self, _buffer) -> None:
        if self.editing is None:
            return
        self.buffer.apply_tag(self.tag, self.buffer.get_start_iter(), self.buffer.get_end_iter())
        self.editing.text = self.buffer.get_text(self.buffer.get_start_iter(),
                                                 self.buffer.get_end_iter(), False)
        measure_text(self.editing)

    def _finish_text(self, discard: bool = False) -> None:
        item = self.editing
        if item is None:
            return
        self.editing = None
        self.entry.set_visible(False)
        item.text = item.text.rstrip("\n")
        if not item.text.strip():
            self.doc.discard_checkpoint()
            self.doc.remove(item.id)
            if self.selected is item:
                self.selected = None
        else:
            measure_text(item)
        self._sync_options()
        self._refresh_actions()
        self.canvas.queue_draw()

    # -- looking around -----------------------------------------------------

    def _canvas_resized(self, _area, width: int, height: int) -> None:
        if self.renderer is None or width < 2 or height < 2:
            return
        if self._user_zoomed:
            self.view.resize(width, height)
        else:
            self._new_view(width, height, self._start_scale)
        # Not here: this is the middle of a layout, and a label would start another.
        GLib.idle_add(self._refresh_info)

    def _view_changed(self) -> None:
        self._user_zoomed = True
        self._refresh_info()
        self.canvas.queue_draw()

    def _zoom_at(self, sx: float, sy: float, factor: float) -> None:
        if self.renderer is None or self._drag is not None:
            return
        self._finish_text()
        if self.view.zoom_at(sx, sy, factor):
            self._view_changed()

    def _zoom_centre(self, factor: float) -> None:
        self._zoom_at(self.view.view_w / 2, self.view.view_h / 2, factor)

    def _zoom_fit(self) -> None:
        if self.renderer is None:
            return
        self._finish_text()
        self.view.reset(self._start_scale)
        self._user_zoomed = False
        self._refresh_info()
        self.canvas.queue_draw()

    def _scrolled(self, controller, dx: float, dy: float) -> bool:
        if self.renderer is None:
            return False
        ctrl = bool(controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK)
        sx, sy = self._pointer
        if controller.get_unit() == Gdk.ScrollUnit.WHEEL or ctrl:
            self._zoom_at(sx, sy, ZOOM_STEP ** (-dy if dy else -dx))
        elif self._drag is None:
            # Two fingers on a touchpad slide the picture.
            self._finish_text()
            if self.view.pan(-dx * 8, -dy * 8):
                self._view_changed()
        return True

    def _pinched(self, gesture, factor: float) -> None:
        ok, cx, cy = gesture.get_bounding_box_center()
        if ok and self.renderer is not None and self._drag is None:
            self._finish_text()
            if self.view.zoom_to(self._pinch_from * factor, cx, cy):
                self._view_changed()

    def _pan_begin(self, _gesture, _sx: float, _sy: float) -> None:
        self._finish_text()
        self._pan = (self.view.ox, self.view.oy, 0.0, 0.0)
        self.canvas.set_cursor_from_name("grabbing")

    def _pan_update(self, _gesture, dx: float, dy: float) -> None:
        if self._pan is None:
            return
        ox, oy, last_dx, last_dy = self._pan
        self._pan = (ox, oy, dx, dy)
        if self.view.pan(dx - last_dx, dy - last_dy):
            self._view_changed()

    def _pan_end(self, _gesture, _dx, _dy) -> None:
        self._pan = None
        if self._space:
            self.canvas.set_cursor_from_name("grab")
        else:
            self._idle_cursor()

    def _idle_cursor(self) -> None:
        self.canvas.set_cursor_from_name("default" if self.tool is Tool.SELECT else "crosshair")

    def _refresh_info(self) -> None:
        if self.renderer is None:
            return
        self.zoom_button.set_label(f"{self.view.percent} %")
        size = f"{self.doc.width} × {self.doc.height} px"
        if self._upscaled > 1:
            size += f", {self._upscaled}× upscaled"
        self.zoom_button.set_tooltip_text(
            f"{size}\nZoom: scroll wheel, + and −\nMove: middle-drag or Space+drag\nClick or 0: fit")
        self.save_button.set_tooltip_text(self._destination[:1].upper() + self._destination[1:])
        self.info.set_label("Drive missing, saves to Pictures" if "missing" in self._destination else "")
        self._refresh_upscale()

    # -- upscaling ----------------------------------------------------------

    def _refresh_upscale(self) -> None:
        if not self.up_box.get_visible():
            return
        w, h = self.doc.width, self.doc.height
        busy = self._job is not None
        low = upscale.suggest(w, h) and self._upscaled == 1
        self.up_label.set_label("Small picture, upscale" if low else "Upscale")
        for widget in (self.up_box, self.up_label):
            (widget.add_css_class if low else widget.remove_css_class)("suggest")
        for factor, button in self.up_buttons.items():
            fits = w * h * factor * factor <= MAX_UPSCALED_PIXELS and w * h <= upscale.MAX_INPUT_PIXELS
            button.set_sensitive(fits and not busy)
        if busy:
            self.up_label.set_label("Upscaling…")

    def _upscale(self, factor: int) -> None:
        if (self.renderer is None or self._job is not None or not self.up_box.get_visible()
                or not self.up_buttons[factor].get_sensitive()):
            return
        self._finish_text()
        self._crop = None
        renderer = self.renderer
        holder: list[upscale.Job] = []
        try:
            job = upscale.start(
                to_pil(renderer.base), factor,
                on_progress=lambda f: GLib.idle_add(self._upscale_progress, f),
                on_done=lambda j: GLib.idle_add(self._upscale_done, j, renderer, factor))
        except (upscale.UpscaleError, ValueError) as error:
            self.up_label.set_label(str(error))
            return
        holder.append(job)
        self._job = job
        self._refresh_upscale()

    def _upscale_progress(self, fraction: float) -> bool:
        if self._job is not None:
            self.up_label.set_label(f"Upscaling… {round(fraction * 100)} %")
        return GLib.SOURCE_REMOVE

    def _upscale_done(self, job: upscale.Job, renderer: Renderer, factor: int) -> bool:
        if job is not self._job:
            return GLib.SOURCE_REMOVE       # cancelled, or another picture is open now
        self._job = None
        try:
            image = job.result()
        except upscale.Cancelled:
            self._refresh_upscale()
            return GLib.SOURCE_REMOVE
        except upscale.UpscaleError as error:
            self._refresh_upscale()
            self.up_label.set_label(f"Upscale failed: {str(error).splitlines()[-1][:60]}")
            return GLib.SOURCE_REMOVE
        if self.renderer is not renderer:
            return GLib.SOURCE_REMOVE
        self.renderer = Renderer(from_pil(image))
        self.doc.base = self.renderer
        # Everything drawn so far grows with the picture and stays where it was.
        self.doc.scale_all(factor, image.width, image.height)
        self._upscaled *= factor
        self._new_view(self.view.view_w, self.view.view_h)
        self.canvas.show(self.renderer)
        self._refresh_actions()
        self._refresh_info()
        self.canvas.queue_draw()
        return GLib.SOURCE_REMOVE

    def _cancel_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.cancel()

    # -- emoji --------------------------------------------------------------

    def _leave_picker(self, _search) -> None:
        self._eat_release.add(Gdk.KEY_Escape)       # or letting go would close the screenshot
        self.picker.popdown()

    def _open_picker(self) -> None:
        self._finish_text()
        self._sync_tools()
        self.picker_open = True
        self.picker.popup()

    def _picker_closed(self, _popover) -> None:
        self.picker_open = False

    def _sticker_picked(self, _picker, surface, char: str, platform: str) -> None:
        self.picker.popdown()
        if self.renderer is None:
            return
        self.doc.checkpoint()
        size = self.doc.default_text_size() * 3.4 * self._factor()
        item = Sticker(x=self.doc.width / 2, y=self.doc.height / 2, size=size,
                       char=char, platform=platform, surface=surface)
        self.doc.add(item)
        self._set_tool(Tool.SELECT)
        self._select(item)

    def _sharpening(self) -> bool:
        """True while a sticker on the page waits for its AI upscale (save is held)."""
        picker = getattr(self, "picker", None)
        return picker is not None and any(
            isinstance(item, Sticker) and picker.is_sharpening(item.platform, item.char)
            for item in self.doc.items)

    def _sticker_sharpened(self, _picker, surface, char: str, platform: str) -> None:
        # Not a checkpoint: same emoji, same place, only crisper pixels.
        if surface is not None:
            for item in self.doc.every_item():
                if isinstance(item, Sticker) and item.char == char and item.platform == platform:
                    item.surface = surface
        self._changed()  # redraw, and give Save back

    # -- editing commands ---------------------------------------------------

    def _undo(self) -> None:
        self._finish_text()
        if self.doc.undo():
            self._after_history()

    def _redo(self) -> None:
        if self.doc.redo():
            self._after_history()

    def _after_history(self) -> None:
        # The restored objects are copies; the selection points at the old ones.
        if self.selected is not None and self.doc.get(self.selected.id) is None:
            self.selected = None
        elif self.selected is not None:
            self.selected = self.doc.get(self.selected.id)
        self._crop = None
        if self.doc.base is not None and self.doc.base is not self.renderer:
            self.renderer = self.doc.base      # undo/redo of a crop: other pixels, other size
            self._refit()
            self.canvas.show(self.renderer)
            self._refresh_info()
        self._sync_options()
        self._changed()

    def _delete(self) -> None:
        if self.selected is None:
            return
        self.doc.checkpoint()
        self.doc.remove(self.selected.id)
        self._select(None)

    # -- keys ---------------------------------------------------------------

    def _pressed(self, _c, keyval, _code, state) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        self._eat_release.discard(keyval)       # a new press, whatever the last one was for

        if self.picker_open:
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self._eat_release.add(keyval)
            return False  # the picker's own search box takes the typing

        if self.more_open:
            if keyval in (Gdk.KEY_Escape, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self._eat_release.add(keyval)       # closes the list, not the screenshot
                self.more.popdown()
                return True
            self.more.popdown()     # any other key means what it always means

        if self.editing is not None:
            if keyval == Gdk.KEY_Escape or (
                    keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not shift):
                # Finishing the text is not the same as saving or closing: eat
                # the release too, or it would do one of them.
                self._eat_release.add(keyval)
                self._finish_text()
                return True
            return False

        if keyval in (Gdk.KEY_Escape, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return True  # acted on at the release

        if keyval == Gdk.KEY_space and not ctrl:
            if not self._space:
                self._space = True
                self.canvas.set_cursor_from_name("grab")
            return True
        if keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add) and not ctrl:
            self._zoom_centre(ZOOM_STEP)
            return True
        if keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract) and not ctrl:
            self._zoom_centre(1 / ZOOM_STEP)
            return True
        if keyval in (Gdk.KEY_0, Gdk.KEY_KP_0) and not ctrl:
            self._zoom_fit()
            return True
        if keyval in (Gdk.KEY_u, Gdk.KEY_U) and not ctrl:
            self._upscale(4 if shift else 2)
            return True

        if ctrl and keyval in (Gdk.KEY_z, Gdk.KEY_Z):
            (self._redo if shift else self._undo)()
            return True
        if ctrl and keyval in (Gdk.KEY_y, Gdk.KEY_Y):
            self._redo()
            return True
        if keyval in (Gdk.KEY_Delete, Gdk.KEY_BackSpace):
            self._delete()
            return True
        if keyval in (Gdk.KEY_bracketleft, Gdk.KEY_bracketright):
            step = -1 if keyval == Gdk.KEY_bracketleft else 1
            self._sizes[max(0, min(3, self.size_index + step))].set_active(True)
            return True
        if Gdk.KEY_1 <= keyval <= Gdk.KEY_9 and not ctrl:
            self._swatches[keyval - Gdk.KEY_1].set_active(True)
            return True
        if keyval in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down) and self.selected:
            step = (10 if shift else 1)
            dx = {Gdk.KEY_Left: -step, Gdk.KEY_Right: step}.get(keyval, 0)
            dy = {Gdk.KEY_Up: -step, Gdk.KEY_Down: step}.get(keyval, 0)
            self.doc.checkpoint()
            self.selected.translate(dx, dy)
            self._changed()
            return True
        if not ctrl:
            name = Gdk.keyval_name(keyval) or ""
            if name.lower() == "f" and self.fill_button.get_visible():
                self.fill_button.set_active(not self.fill_button.get_active())
                return True
            for tool, _icon, _tip, key in TOOLS:
                if name.lower() == key:
                    if tool is self.tool and tool.value in STYLED:
                        self._next_style()
                    else:
                        self._set_tool(tool)
                    return True
        return False

    def _released(self, _c, keyval, _code, _state) -> bool:
        if keyval == Gdk.KEY_space and self._space:
            self._space = False
            if self._pan is None:
                self._idle_cursor()
            return self.editing is None and not self.picker_open
        if keyval in self._eat_release:
            self._eat_release.discard(keyval)
            return True
        if self.editing is not None or self.picker_open:
            return False
        if keyval == Gdk.KEY_Escape:
            if self._crop is not None:      # Esc drops the box, not the screenshot
                self._crop = None
                self.canvas.queue_draw()
                return True
            GLib.idle_add(self.cancel)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self._crop is not None and self._crop.big_enough:
                GLib.idle_add(self._apply_crop)     # Enter applies the box, then saves as usual
                return True
            GLib.idle_add(self.save)
            return True
        return False
