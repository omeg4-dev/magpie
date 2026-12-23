"""How the screenshot tool looks.

Kept apart from `ui/style.py` on purpose: that file belongs to the clipboard
window, this one to two other surfaces (the region overlay and the editor),
and a change to either should not be able to restyle the other.

The region overlay follows the wallpaper like the clipboard does. The editor does
not: it is a frame round somebody else's colours, so it has none of its own, and
the only colourful things on it are the picture and what you can draw with.
"""

from __future__ import annotations

from types import SimpleNamespace

from gi.repository import Gdk, Gio, Gtk

from ..palette import WHERE, Palette, read
from ..ui.style import MONO, SANS
from .model import PALETTE

__all__ = ["apply", "watch", "css", "OPENING"]

#: The class that plays the opening animation, and how long each part takes (ms).
OPENING = "opening"
#: How dark everything gets that is not the picture, in the overlay and round the card:
#: the same, so that going from one to the other does not blink.
DIM = 0.54
DIM_MS, CARD_MS, PILL_MS, HINT_MS = 110, 120, 90, 110

#: The editor's greys, under the names the rest of magpie uses.
NEUTRAL = SimpleNamespace(
    ink="#1b1b1c", rail="#141415", pane="#232325", slate="#38383b", quill="#303033",
    edge="#434347", bone="#ececee", ash="#b4b4b9", faint="#8b8b91", surface_lowest="#101011",
    accent="#ececee", accent_dim="#4a4a4e", on_accent="#161617")


def css(p: Palette) -> str:
    n = NEUTRAL
    swatches = "\n".join(f".sw{i} {{ background: {colour}; }}" for i, colour in enumerate(PALETTE))
    return swatches + f"""
/* ── region overlay ───────────────────────────────────────────────────── */

window.shot-overlay {{ background: transparent; }}

.shot-hint {{
  background: alpha({p.ink}, 0.92);
  color: {p.bone};
  border: 1px solid {p.edge};
  border-radius: 999px;
  padding: 7px 16px;
  font-family: {SANS};
  font-size: 12px;
  font-weight: 500;
}}
.shot-hint .key {{
  font-family: {MONO};
  font-size: 11px;
  background: {p.quill};
  border-radius: 6px;
  padding: 1px 7px;
  margin: 0 3px 0 10px;
  color: {p.bone};
}}
.shot-hint .key:first-child {{ margin-left: 0; }}

/* ── editor ───────────────────────────────────────────────────────────── */

window.shot-editor {{
  background-color: alpha(#000000, {DIM});
  font-family: {SANS};
  color: {n.bone};
}}

.card {{
  background: {n.rail};
  border: 1px solid {n.quill};
  border-radius: 16px;
  box-shadow: 0 24px 70px alpha(#000000, 0.5);
}}
.stage {{ background: {n.rail}; }}

.bar {{
  background: {n.pane};
  border-top: 1px solid {n.quill};
  padding: 8px;
}}
.pill {{
  background: {n.pane};
  border: 1px solid {n.edge};
  border-radius: 13px;
  padding: 3px;
  box-shadow: 0 6px 18px alpha(#000000, 0.35);
}}
.bar .sep, .pill .sep {{
  background: {n.edge};
  min-width: 1px;
  margin: 7px 6px;
}}

.tool, .action {{
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 9px;
  min-width: 36px;
  min-height: 36px;
  padding: 0;
  color: {n.ash};
}}
.pill .tool {{ min-width: 34px; min-height: 34px; }}
.tool:hover, .action:hover {{ background: {n.slate}; color: {n.bone}; }}
.tool:checked {{ background: {n.accent_dim}; color: #ffffff; }}
.action:disabled {{ color: {n.faint}; opacity: 0.45; background: transparent; }}

.style {{
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 9px;
  min-width: 0;
  min-height: 0;
  padding: 2px 4px;
}}
.style:hover {{ background: {n.slate}; }}
.style:checked {{ background: {n.accent_dim}; }}

.swatch {{
  min-width: 18px;
  min-height: 18px;
  border-radius: 999px;
  padding: 0;
  margin: 0 2px;
  border: 2px solid transparent;
  background-clip: content-box;
  box-shadow: none;
}}
.swatch:hover {{ border-color: {n.edge}; }}
.swatch:checked {{ border-color: #ffffff; }}

.size {{
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 9px;
  min-width: 26px;
  min-height: 34px;
  padding: 0;
  color: {n.faint};
}}
.size:hover {{ background: {n.slate}; }}
.size:checked {{ color: #ffffff; }}

.zoom, .upscale button.up {{
  background: transparent;
  color: {n.ash};
  font-size: 12px;
  font-weight: 500;
  min-height: 0;
  min-width: 0;
  padding: 4px 8px;
  border-radius: 8px;
  border: none;
  box-shadow: none;
}}
.zoom:hover, .upscale button.up:hover {{ background: {n.slate}; color: {n.bone}; }}
.zoom {{ min-width: 46px; margin: 0 6px 0 2px; }}
.upscale {{ color: {n.faint}; font-size: 12px; border-radius: 9px; padding: 2px 2px 2px 8px; }}
.upscale button.up {{ background: {n.quill}; }}
.upscale button.up:disabled {{ opacity: 0.4; }}
.upscale.suggest {{ background: {n.quill}; color: {n.bone}; }}
.upscale.suggest button.up {{ background: {n.accent_dim}; color: #ffffff; }}
.bar .info {{ font-size: 12px; color: #ffb35c; margin-right: 8px; }}

button.cta, button.ghost {{
  border-radius: 10px;
  padding: 0 8px 0 14px;
  min-height: 36px;
  font-weight: 600;
  font-size: 13px;
  box-shadow: none;
  border: none;
}}
button.cta {{ background: {n.accent}; color: {n.on_accent}; }}
button.cta:hover {{ background: #ffffff; }}
button.cta:disabled {{ opacity: 0.6; }}
button.ghost {{ background: transparent; color: {n.ash}; }}
button.ghost:hover {{ background: {n.slate}; color: {n.bone}; }}
button.cta .key, button.ghost .key, popover.more .key {{
  font-size: 11px;
  font-weight: 500;
  border-radius: 6px;
  padding: 1px 6px;
  margin-left: 8px;
}}
button.cta .key {{ background: alpha({n.on_accent}, 0.12); }}
button.ghost .key, popover.more .key {{ background: {n.quill}; color: {n.ash}; }}

popover.more > contents {{
  font-family: {SANS};
  background: {n.pane};
  border: 1px solid {n.edge};
  border-radius: 13px;
  padding: 5px;
  box-shadow: 0 10px 30px alpha(#000000, 0.4);
  color: {n.bone};
}}
popover.more button {{
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 9px;
  min-height: 34px;
  min-width: 190px;
  padding: 0 8px;
  font-weight: 500;
  font-size: 13px;
  color: {n.bone};
}}
popover.more button:hover {{ background: {n.slate}; }}

/* ── text being typed onto the picture ────────────────────────────────── */

textview.annotation, textview.annotation text {{
  background: transparent;
  caret-color: {n.accent};
  font-family: {SANS};
  font-weight: 600;
  padding: 0;
  margin: 0;
}}
.annotation-box {{
  border: 1.5px dashed alpha({n.accent}, 0.9);
  border-radius: 4px;
  background: alpha(#000000, 0.12);
}}

/* ── the emoji picker ─────────────────────────────────────────────────── */

popover.emoji > contents {{
  font-family: {SANS};
  background: {n.ink};
  border: 1px solid {n.edge};
  border-radius: 16px;
  padding: 10px;
  box-shadow: 0 18px 60px alpha(#000000, 0.5);
}}
.platforms button {{
  background: transparent;
  border: 1px solid transparent;
  box-shadow: none;
  border-radius: 9px;
  padding: 3px 9px;
  font-size: 11px;
  font-weight: 600;
  color: {n.ash};
  min-height: 0;
}}
.platforms button:hover {{ background: {n.slate}; }}
.platforms button:checked {{ background: {n.accent_dim}; color: {n.accent}; }}
popover.emoji entry {{
  background: {n.pane};
  border: 1px solid {n.quill};
  border-radius: 10px;
  box-shadow: none;
  color: {n.bone};
  padding: 6px 10px;
  min-height: 0;
}}
popover.emoji entry:focus-within {{ border-color: {n.accent}; }}
.groups button {{
  background: transparent;
  border: none;
  box-shadow: none;
  border-radius: 8px;
  padding: 2px 6px;
  min-height: 0;
  font-size: 11px;
  color: {n.faint};
}}
.groups button:checked, .groups button:hover {{ background: {n.slate}; color: {n.bone}; }}
gridview.emoji > child {{ padding: 0; border-radius: 9px; }}
gridview.emoji > child:hover {{ background: {n.slate}; }}
gridview.emoji > child:selected, gridview.emoji > child:focus {{ background: {n.accent_dim}; }}
.empty {{ color: {n.faint}; font-size: 12px; }}

/* ── opening ──────────────────────────────────────────────────────────────
   Short on purpose, and only ever a fade: a card that grows would show the picture
   resampled, and it is there to be looked at. Closing has no animation, so Enter
   is never a pause. The `opening` class is added when the window is mapped (see
   editor.py), which is what restarts the animation on every screenshot. */

@keyframes shot-card-in {{
  from {{ opacity: 0; }}
  to   {{ opacity: 1; }}
}}
@keyframes shot-dim-in {{
  from {{ background-color: alpha(#000000, 0); }}
  to   {{ background-color: alpha(#000000, {DIM}); }}
}}
@keyframes shot-fade-in {{
  from {{ opacity: 0; }}
  to   {{ opacity: 1; }}
}}
window.shot-editor.dimming {{ animation: shot-dim-in {DIM_MS}ms ease-out; }}
window.shot-editor.opening .card {{ animation: shot-card-in {CARD_MS}ms ease-out; }}
.pill.opening {{ animation: shot-fade-in {PILL_MS}ms ease-out; }}
.shot-hint.opening {{ animation: shot-fade-in {HINT_MS}ms ease-out; }}
"""


_provider: Gtk.CssProvider | None = None
_monitors: list = []


def apply(palette: Palette | None = None) -> None:
    global _provider
    sheet = css(palette or read())
    if _provider is None:
        _provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), _provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _provider.load_from_string(sheet)


def watch() -> None:
    """Follow the wallpaper, like the clipboard does."""
    if _monitors:
        return
    for name in ("noctalia.lua", "noctalia.conf"):
        try:
            monitor = Gio.File.new_for_path(str(WHERE / name)).monitor_file(
                Gio.FileMonitorFlags.NONE, None)
        except Exception:  # pragma: no cover - depends on the machine
            continue
        monitor.connect("changed", lambda *_: apply())
        _monitors.append(monitor)
