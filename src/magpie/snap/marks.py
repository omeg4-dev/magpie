"""The marks as textures: what cairo paints, on whole device pixels, only where there is paint, and only what changed.

A mark's textures are filled by `Renderer.paint_item`, the code that also writes the file, straight into a QImage (its premultiplied
ARGB32 is cairo's). Where a long arrow or a ring leaves its box empty, nothing is painted or uploaded; a pen stroke repaints only
the squares it grew into; the inside of a solid bar is a rectangle of the scene graph.

Positions are native pixels from the picture's corner as it is shown at `k` (native pixels per picture pixel).
"""

from __future__ import annotations

import math
import threading

import cairo
from PySide6 import QtCore, QtGui

from ..shot.model import Arrow, Ellipse, Highlighter, Line, Pen, Rect, Redact, extent
from ..shot.render import Renderer, _effect, from_pil, painted

__all__ = ["Model", "Stamp", "Painter", "Painting", "occupied"]

#: Strokes are cut into squares of this size; a small box stays whole.
TILE = 256
#: Arrows, rings and lines are looked at more closely, in cells of this size.
CELL = 128
#: The sheet that marks are painted on grows in steps of this size.
SHEET = 512
#: Marks bigger than this (native pixels) are only painted where they can be seen.
CLIP_ABOVE = 6_000_000


def occupied(item, k: float, x0: int, y0: int, w: int, h: int) -> list[tuple[int, int, int, int]]:
    """Which parts of an arrow's or ring's box have paint on them, as runs of cells side by side.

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
        points = [(x * f - ox, y * f - oy) for x, y in loop]
        for i in range(0, len(points) - 1, 2):       # two edges at a time: what matters is the box round them
            xs, ys = zip(*points[i:i + 3])
            c0, c1 = max(0, int(min(xs) - reach)), min(cols, int(max(xs) + reach) + 1)
            if c1 > c0:
                marks = b"\1" * (c1 - c0)
                for r in range(max(0, int(min(ys) - reach)), min(rows, int(max(ys) + reach) + 1)):
                    full[r][c0:c1] = marks
        if solid:
            for (ax, ay), (x, y) in zip(points, points[1:]):
                a, b = math.floor(ay + 0.5), math.floor(y + 0.5)
                if a != b:                            # rows whose middle line this edge crosses
                    for r in range(max(0, min(a, b)), min(rows, max(a, b))):
                        crossings[r].append(ax + (r + 0.5 - ay) * (x - ax) / (y - ay))
    for r, row in enumerate(full):
        at = sorted(crossings[r])
        for a, b in zip(at[::2], at[1::2]):
            for c in range(max(0, int(a)), min(cols, int(b) + 1)):
                row[c] = 1
    return _runs(full, x0, y0, w, h, CELL)


def _runs(full, x0: int, y0: int, w: int, h: int, side: int) -> list[tuple[int, int, int, int]]:
    out = []
    for r, row in enumerate(full):
        c = 0
        while c < len(row):
            if not row[c]:
                c += 1
                continue
            start = c
            while c < len(row) and row[c]:
                c += 1
            out.append((x0 + start * side, y0 + r * side, min(w, c * side) - start * side, min(h, (r + 1) * side) - r * side))
    return out


def _line_parts(item, k: float, x0: int, y0: int, w: int, h: int) -> list[tuple[int, int, int, int]]:
    cols, rows = -(-w // CELL), -(-h // CELL)
    full = [bytearray(cols) for _ in range(rows)]
    (ax, ay), (bx, by) = item.p0, item.p1
    reach = item.width * k / 2 + 2
    steps = max(1, int(math.hypot(bx - ax, by - ay) * k / (CELL / 2)) + 1)
    for n in range(steps + 1):
        x, y = (ax + (bx - ax) * n / steps) * k - x0, (ay + (by - ay) * n / steps) * k - y0
        for r in range(max(0, int((y - reach - CELL / 4) // CELL)), min(rows, int((y + reach + CELL / 4) // CELL) + 1)):
            for c in range(max(0, int((x - reach - CELL / 4) // CELL)), min(cols, int((x + reach + CELL / 4) // CELL) + 1)):
                full[r][c] = 1
    return _runs(full, x0, y0, w, h, CELL)


class Painting(Renderer):
    """The renderer, with each mark starting on a clean path: cairo keeps the current point across `restore`, so the halo of a text
    painted after a numbered badge would otherwise start at the badge (in the saved file; the view paints marks one by one).

    The effects worker, the thread that draws and the saving thread share one of these. The lock covers only what they really
    share, the one converted original and the cache; a blur itself is computed outside it, so nobody waits for another's."""

    def __init__(self, base: cairo.ImageSurface) -> None:
        super().__init__(base)
        self._lock = threading.Lock()

    def _source(self):
        if self._pil is None:
            with self._lock:
                return super()._source()
        return self._pil

    def make_effect(self, item):
        key = self._region(item)
        if key is None:
            return None
        with self._lock:
            surface = self._effects.get(key)
        if surface is None:
            made = from_pil(_effect(self._source(), item.kind, item.strength, key[1:5]))
            with self._lock:
                if len(self._effects) > 64:
                    self._effects.pop(next(iter(self._effects)))
                surface = self._effects.setdefault(key, made)
        return surface

    def paint_item(self, ctx, item) -> None:
        ctx.new_path()
        super().paint_item(ctx, item)

    def cropped(self, x: int, y: int, w: int, h: int) -> "Painting":
        return Painting(super().cropped(x, y, w, h).base)


class Stamp:
    """One mark as it is painted now: what decided its pixels, and the pieces."""

    __slots__ = ("look", "k", "box", "whole", "tiles", "rough", "count")

    def __init__(self, look, k: float, box, whole: bool, tiles: list[dict], rough: bool = False, count: int = 0) -> None:
        self.look, self.k, self.box, self.whole, self.tiles, self.rough, self.count = look, k, box, whole, tiles, rough, count


def _solid(x: int, y: int, w: int, h: int, colour) -> dict:
    r, g, b, a = colour
    return {"url": "", "colour": QtGui.QColor.fromRgbF(r, g, b, a).name(QtGui.QColor.NameFormat.HexArgb),
            "x": x, "y": y, "w": w, "h": h, "clip": False, "ix": 0, "iy": 0, "iw": w, "ih": h, "smooth": False}


def _picture(url: str, x: int, y: int, w: int, h: int) -> dict:
    return {"url": url, "colour": "", "x": x, "y": y, "w": w, "h": h, "clip": False, "ix": 0, "iy": 0, "iw": w, "ih": h, "smooth": False}


class Painter:
    """Turns items into stamps. `provider.put` takes the pictures; `renderer` is the one of the picture on show."""

    def __init__(self, provider) -> None:
        self.provider = provider
        self.renderer = None
        self._sheet: QtGui.QImage | None = None           # kept, and always left clear

    def reset(self, renderer) -> None:
        self.renderer = renderer
        self.provider.drop("mark/")
        self.provider.drop("rough/")
        self._sheet = None

    def forget(self, uid: int) -> None:
        self.provider.drop(f"mark/{uid}/")

    # -- what is painted -------------------------------------------------------

    def paint(self, item, k: float, size: tuple[int, int], seen: tuple[int, int, int, int], old: Stamp | None, look,
              live: bool = False) -> Stamp:
        """`size` is the picture as shown (native pixels), `seen` the part of it on the monitor, `old` what was there."""
        bx, by, bw, bh = painted(item)
        x0, y0 = max(0, math.floor(bx * k) - 1), max(0, math.floor(by * k) - 1)
        x1, y1 = min(size[0], math.ceil((bx + bw) * k) + 1), min(size[1], math.ceil((by + bh) * k) + 1)
        box, whole = (x0, y0, x1, y1), True
        if (x1 - x0) * (y1 - y0) > CLIP_ABOVE:
            x0, y0, x1, y1 = max(x0, seen[0]), max(y0, seen[1]), min(x1, seen[2]), min(y1, seen[3])
            box, whole = seen, False
        if x1 <= x0 or y1 <= y0:
            self.forget(item.id)
            return Stamp(look, k, box, whole, [])
        if isinstance(item, Redact):
            rx, ry, rw, rh = item.bounds()
            rect = (round(rx) * k, round(ry) * k, (round(rx) + round(rw)) * k, (round(ry) + round(rh)) * k)
            a, b, c, d = (round(v) for v in rect)
            a, b, c, d = max(0, a), max(0, b), min(size[0], c), min(size[1], d)
            return Stamp(look, k, box, True, [_solid(a, b, c - a, d - b, item.color)] if c > a and d > b else [])
        if isinstance(item, (Arrow, Ellipse)):
            parts = [(x0, y0, x1 - x0, y1 - y0)] if (x1 - x0) * (y1 - y0) <= 4 * CELL * CELL else occupied(item, k, x0, y0, x1 - x0, y1 - y0)
            return Stamp(look, k, box, whole, self._pieces(item, k, parts, live))
        if isinstance(item, Line):
            return Stamp(look, k, box, whole, self._pieces(item, k, _line_parts(item, k, x0, y0, x1 - x0, y1 - y0)))
        if isinstance(item, Rect):
            return Stamp(look, k, box, whole, self._frame(item, k, x0, y0, x1, y1))
        if isinstance(item, (Pen, Highlighter)) and live:           # at rest it is painted in one go, like any mark: as the file is
            return self._stroke(item, k, x0, y0, x1, y1, box, whole, old, look)
        return Stamp(look, k, box, whole, self._pieces(item, k, [(x0, y0, x1 - x0, y1 - y0)]))

    def _image(self, w: int, h: int) -> QtGui.QImage:
        image = QtGui.QImage(w, h, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        return image

    def _onto(self, image: QtGui.QImage) -> cairo.ImageSurface:
        return cairo.ImageSurface.create_for_data(image.bits(), cairo.FORMAT_ARGB32, image.width(), image.height(), image.bytesPerLine())

    def _direct(self, item, k: float, x: int, y: int, w: int, h: int) -> QtGui.QImage:
        image = self._image(w, h)
        surface = self._onto(image)
        ctx = cairo.Context(surface)
        ctx.translate(-x, -y)
        ctx.scale(k, k)
        self.renderer.paint_item(ctx, item)
        surface.finish()
        return image

    def _pieces(self, item, k: float, parts, live: bool = False) -> list[dict]:
        """One painting of the whole mark, kept to the parts that have paint, each handed over as its own picture."""
        self.forget(item.id)
        if not parts:
            return []
        if len(parts) == 1:
            x, y, w, h = parts[0]
            return [_picture(self.provider.put(f"mark/{item.id}/0", self._direct(item, k, x, y, w, h)), x, y, w, h)]
        left, top = min(p[0] for p in parts), min(p[1] for p in parts)
        width = max(p[0] + p[2] for p in parts) - left
        height = max(p[1] + p[3] for p in parts) - top
        sheet = self._sheet
        if sheet is None or sheet.width() < width or sheet.height() < height:
            # In steps: a mark that grows with the pointer would otherwise need a new, cleared sheet in nearly every frame.
            wide, high = max(width, sheet.width() if sheet else 1), max(height, sheet.height() if sheet else 1)
            sheet = self._sheet = self._image(-(-wide // SHEET) * SHEET, -(-high // SHEET) * SHEET)
        surface = self._onto(sheet)
        ctx = cairo.Context(surface)
        if live:                        # less to rasterise; at rest it is painted unclipped by parts, to the edge pixel like the file
            for x, y, w, h in parts:
                ctx.rectangle(x - left, y - top, w, h)
        else:
            ctx.rectangle(0, 0, width, height)
        ctx.clip()
        ctx.save()
        ctx.translate(-left, -top)
        ctx.scale(k, k)
        self.renderer.paint_item(ctx, item)
        ctx.restore()
        surface.flush()
        out = []
        for n, (x, y, w, h) in enumerate(parts):
            out.append(_picture(self.provider.put(f"mark/{item.id}/{n}", sheet.copy(x - left, y - top, w, h)), x, y, w, h))
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        ctx.paint()                                        # clipped to the parts, which is all that was painted
        surface.finish()
        return out

    def _frame(self, item: Rect, k: float, x0: int, y0: int, x1: int, y1: int) -> list[dict]:
        """A box is four strips; a filled one has a rectangle of one colour in the middle."""
        bx, by, bw, bh = item.bounds()
        deep = math.ceil((item.width * 1.2 + item.width / 2) * k) + 2          # the rounded corner and half the pen
        ix0, iy0 = math.floor(bx * k) + deep, math.floor(by * k) + deep
        ix1, iy1 = math.ceil((bx + bw) * k) - deep, math.ceil((by + bh) * k) - deep
        if ix1 - ix0 < CELL or iy1 - iy0 < CELL:
            return self._pieces(item, k, [(x0, y0, x1 - x0, y1 - y0)])
        ix0, iy0, ix1, iy1 = max(x0, ix0), max(y0, iy0), min(x1, ix1), min(y1, iy1)
        parts = [(x0, y0, x1 - x0, iy0 - y0), (x0, iy1, x1 - x0, y1 - iy1), (x0, iy0, ix0 - x0, iy1 - iy0), (ix1, iy0, x1 - ix1, iy1 - iy0)]
        out = self._pieces(item, k, [p for p in parts if p[2] > 0 and p[3] > 0])
        if item.fill and ix1 > ix0 and iy1 > iy0:
            out.append(_solid(ix0, iy0, ix1 - ix0, iy1 - iy0, item.color))
        return out

    def _stroke(self, item, k, x0, y0, x1, y1, box, whole, old: Stamp | None, look,
              live: bool = False) -> Stamp:
        """Squares on a fixed grid, so that a longer stroke only paints where it grew."""
        count = len(item.points)
        grew = (old is not None and not old.rough and old.k == k and whole and old.whole and count >= old.count > 2
                and old.look[3:] == look[3:])       # colour and width; the points come before
        kept = {(t["x"] // TILE, t["y"] // TILE): t for t in old.tiles} if grew else {}
        if not grew:
            self.forget(item.id)
        dirty = None
        if grew:
            tail = item.points[max(0, old.count - 3):]
            pad = item.reach() * k + 3
            dirty = (min(p[0] for p in tail) * k - pad, min(p[1] for p in tail) * k - pad,
                     max(p[0] for p in tail) * k + pad, max(p[1] for p in tail) * k + pad)
        out = []
        for row in range(y0 // TILE, (y1 - 1) // TILE + 1):
            for col in range(x0 // TILE, (x1 - 1) // TILE + 1):
                tx, ty = col * TILE, row * TILE
                was = kept.get((col, row))
                if dirty and (dirty[0] >= tx + TILE or dirty[2] <= tx or dirty[1] >= ty + TILE or dirty[3] <= ty):
                    if was:
                        out.append(was)
                    continue
                w, h = min(TILE, x1 - tx), min(TILE, y1 - ty)
                if w <= 0 or h <= 0:
                    continue
                image = self._direct(item, k, tx, ty, w, h)
                out.append(_picture(self.provider.put(f"mark/{item.id}/{col}-{row}", image), tx, ty, w, h))
        return Stamp(look, k, box, whole, out, count=count)

    # -- blur and pixelate while the hand moves --------------------------------------

    def preview(self, item, k: float, size, rough, look) -> Stamp:
        """The region seen through one rough copy of the whole picture. `rough` is (url, width, height, factor)."""
        url, rw, rh, factor = rough
        x, y, w, h = item.bounds()
        a, b = max(0, round(x * k)), max(0, round(y * k))
        c, d = min(size[0], round((x + w) * k)), min(size[1], round((y + h) * k))
        if c <= a or d <= b:
            return Stamp(look, k, (a, b, a, b), True, [], rough=True)
        tile = {"url": url, "colour": "", "x": a, "y": b, "w": c - a, "h": d - b, "clip": True, "ix": -a, "iy": -b,
                "iw": rw * factor * k, "ih": rh * factor * k, "smooth": item.kind == "blur"}
        return Stamp(look, k, (a, b, c, d), True, [tile], rough=True)


class Model(QtCore.QAbstractListModel):
    """One row per mark in paint order. A row that did not change keeps its delegate and its textures."""

    FIELDS = ("uid", "tiles", "stretch", "dx", "dy", "pop", "cx", "cy")

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []

    def roleNames(self):
        return {QtCore.Qt.ItemDataRole.UserRole + 1 + n: name.encode() for n, name in enumerate(self.FIELDS)}

    def rowCount(self, parent=QtCore.QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role):
        n = role - QtCore.Qt.ItemDataRole.UserRole - 1
        if not index.isValid() or not 0 <= n < len(self.FIELDS):
            return None
        return self.rows[index.row()][self.FIELDS[n]]

    def set(self, rows: list[dict]) -> None:
        root = QtCore.QModelIndex()
        wanted = {r["uid"] for r in rows}
        for i in range(len(self.rows) - 1, -1, -1):
            if self.rows[i]["uid"] not in wanted:
                self.beginRemoveRows(root, i, i)
                del self.rows[i]
                self.endRemoveRows()
        for i, row in enumerate(rows):
            at = next((j for j in range(i, len(self.rows)) if self.rows[j]["uid"] == row["uid"]), None)
            if at is None:
                self.beginInsertRows(root, i, i)
                self.rows.insert(i, dict(row))
                self.endInsertRows()
                continue
            if at != i:
                self.beginMoveRows(root, at, at, root, i)
                self.rows.insert(i, self.rows.pop(at))
                self.endMoveRows()
            changed = [QtCore.Qt.ItemDataRole.UserRole + 1 + n for n, name in enumerate(self.FIELDS) if self.rows[i][name] != row[name]]
            if changed:
                self.rows[i] = dict(row)
                self.dataChanged.emit(self.index(i), self.index(i), changed)
