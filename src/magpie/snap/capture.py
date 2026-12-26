"""STUB (owner: Capture): grim, one monitor after the other."""
from __future__ import annotations
from dataclasses import dataclass
import cairo
from PySide6 import QtGui
from ..shot import grab
from ..window.app import hyprland


@dataclass
class Shot:
    name: str; x: int; y: int; width: int; height: int; pw: int; ph: int; scale: float; focused: bool; workspace: int; data: object; stride: int

    def image(self) -> QtGui.QImage:
        return QtGui.QImage(self.data, self.pw, self.ph, self.stride, QtGui.QImage.Format.Format_RGB32)

    def cut(self, box) -> cairo.ImageSurface:
        x, y, w, h = box
        whole = cairo.ImageSurface.create_for_data(self.data, cairo.FORMAT_RGB24, self.pw, self.ph, self.stride)
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(out)
        ctx.set_source_surface(whole, -x, -y)
        ctx.set_operator(cairo.OPERATOR_SOURCE)
        ctx.paint()
        out.flush()
        return out

    def hex(self, x: int, y: int) -> str:
        return grab.pixel_hex(self.data, self.stride, self.pw, self.ph, x, y)


class Source:
    def grab(self) -> list[Shot]:
        out = []
        for m in grab.monitors():
            im = grab.grab_monitor(m)
            data = bytearray(im.convert("RGBA").tobytes("raw", "BGRA"))
            out.append(Shot(m.name, m.x, m.y, m.width, m.height, im.width, im.height, m.scale, m.focused, m.workspace, data, im.width * 4))
        return out

    def windows(self, shots) -> list:
        return []

    def pointer(self):
        at = hyprland("cursorpos")
        return (at["x"], at["y"]) if isinstance(at, dict) else None


def compose(shots) -> cairo.ImageSurface:
    return shots[0].cut((0, 0, shots[0].pw, shots[0].ph))


def source() -> Source:
    return Source()
