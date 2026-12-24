"""Pictures, made on worker threads at exactly the size they are shown at.

A tile asks for a picture at so many device pixels and gets a bitmap of that size, corners rounded already, so the
renderer never scales anything. What is missing shows its neutral tile in the final shape, and nothing moves on arrival.

Behind that is one smaller copy of every picture on disk, in ~/.cache/magpie/window. Its name is the picture's own hash,
so it is never stale, and any size of tile is made from it. A tile larger than the copy is made from the original.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from PySide6 import QtCore, QtGui, QtQuick, QtSvg

__all__ = ["Pictures", "Provider"]

STORED = (1400, 360)            # the copy on disk is at most this large
DISK = 280_000_000
MEMORY = 56_000_000
ICONS = Path(__file__).with_name("qml") / "icons"
NAMES = frozenset(p.stem for p in ICONS.glob("*.svg"))
LARGEST = 100_000_000           # pixels. A copied picture can come from any website, and a tiny file can unpack to gigabytes
Image.MAX_IMAGE_PIXELS = LARGEST


def folder() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "magpie" / "window"


class Provider(QtQuick.QQuickImageProvider):
    """`image://magpie/…`: finished bitmaps, and the few things that are drawn once: icons and the card's shadow."""

    def __init__(self) -> None:
        super().__init__(QtQuick.QQuickImageProvider.ImageType.Image)
        self.kept: OrderedDict[str, QtGui.QImage] = OrderedDict()
        self.lock = threading.Lock()
        self.weight = 0
        self.pinned: dict[str, QtGui.QImage] = {}   # those in windows of their own
        self.missed = lambda key: None

    def requestImage(self, name, _size, _wanted):
        what, _, rest = name.partition("/")
        if what == "icon":
            return icon(*rest.split("/"))
        if what == "shadow":
            return shadow(*map(int, rest.split("/")))
        with self.lock:
            image = self.pinned.get(rest) or self.kept.get(rest)
        if image is None:
            # Qt asks again when a window comes to a monitor of another scale, and by then it may have been let go.
            self.missed(rest)
            image = QtGui.QImage(1, 1, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(0)
        return image

    def has(self, key: str) -> bool:
        with self.lock:
            if key not in self.kept:
                return False
            self.kept.move_to_end(key)
            return True

    def keep(self, key: str, image: QtGui.QImage) -> None:
        with self.lock:
            self.weight += image.sizeInBytes() - (self.kept[key].sizeInBytes() if key in self.kept else 0)
            self.kept[key] = image
            while self.weight > MEMORY and len(self.kept) > 1:
                self.weight -= self.kept.popitem(last=False)[1].sizeInBytes()

    def trim(self, limit: int) -> None:
        with self.lock:
            while self.weight > limit and self.kept:
                self.weight -= self.kept.popitem(last=False)[1].sizeInBytes()


def icon(name: str, colour: str, side: str) -> QtGui.QImage:
    image = QtGui.QImage(int(side), int(side), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    if name not in NAMES:
        return image
    drawing = (ICONS / f"{name}.svg").read_text().replace("currentColor", f"#{colour}")
    painter = QtGui.QPainter(image)
    QtSvg.QSvgRenderer(QtCore.QByteArray(drawing.encode())).render(painter)
    painter.end()
    return image


@lru_cache(maxsize=4)
def _shadow(radius: int, spread: int) -> Image.Image:
    corner = spread * 2 + radius
    side = 2 * corner + 2
    im = Image.new("L", (side, side), 0)
    ImageDraw.Draw(im).rounded_rectangle((spread, spread, side - spread - 1, side - spread - 1), radius, fill=110)
    im = im.filter(ImageFilter.GaussianBlur(spread / 2.6))
    black = Image.new("L", im.size, 0)
    return Image.merge("RGBA", (black, black, black, im))


def shadow(radius: int, spread: int, column: int, row: int) -> QtGui.QImage:
    """One of the pieces of a rounded card's shadow: a corner, or one line of a side, to be stretched between two corners."""
    c = spread * 2 + radius
    cut = [(0, c), (c, c + 1), (c + 2, 2 * c + 2)]
    (left, right), (top, bottom) = cut[column], cut[row]
    return _qimage(_shadow(radius, spread).crop((left, top, right, bottom)))


def _qimage(im: Image.Image) -> QtGui.QImage:
    """Premultiplied, which is what the renderer wants to have."""
    r, g, b, a = im.convert("RGBA").split()
    if a.getextrema() != (255, 255):
        r, g, b = (ImageChops.multiply(c, a) for c in (r, g, b))
    data = Image.merge("RGBA", (b, g, r, a)).tobytes()
    return QtGui.QImage(data, im.width, im.height, im.width * 4, QtGui.QImage.Format.Format_ARGB32_Premultiplied).copy()


_masks: dict[tuple[int, int, int], Image.Image] = {}


def _rounded(w: int, h: int, r: int) -> Image.Image:
    found = _masks.get((w, h, r))
    if found is None:
        big = Image.new("L", (r * 8, r * 8))
        ImageDraw.Draw(big).ellipse((0, 0, r * 8 - 1, r * 8 - 1), fill=255)
        dot, found = big.resize((r * 2, r * 2), Image.Resampling.LANCZOS), Image.new("L", (w, h), 255)
        for x, y, box in ((0, 0, (0, 0, r, r)), (w - r, 0, (r, 0, 2 * r, r)), (0, h - r, (0, r, r, 2 * r)), (w - r, h - r, (r, r, 2 * r, 2 * r))):
            found.paste(dot.crop(box), (x, y))
        if len(_masks) > 400:
            _masks.clear()
        _masks[w, h, r] = found
    return found


def _open(path: Path, mime: str, room: tuple[int, int]) -> Image.Image:
    if "svg" in mime:
        drawing = QtSvg.QSvgRenderer(str(path))
        size = drawing.defaultSize().scaled(*room, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        if not drawing.isValid() or size.isEmpty():
            raise OSError("not a drawing")
        image = QtGui.QImage(size, QtGui.QImage.Format.Format_RGBA8888)
        image.fill(0)
        painter = QtGui.QPainter(image)
        drawing.render(painter)
        painter.end()
        return Image.frombytes("RGBA", (image.width(), image.height()), bytes(image.constBits()), "raw", "RGBA", image.bytesPerLine())
    im = Image.open(path)
    if im.width * im.height > LARGEST:
        raise OSError("too large to show")
    im.load()
    if im.getexif().get(0x0112, 1) != 1:
        im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        im = im.convert("RGBA")
        return im if im.getchannel("A").getextrema()[0] < 255 else im.convert("RGB")
    return im.convert("RGB")


class Pictures(QtCore.QObject):
    ready = QtCore.Signal(str, str)                 # key, url ("" when the picture cannot be read)
    gone = QtCore.Signal(str)                       # key: it was shown, but is not in memory any more
    _made = QtCore.Signal(str, object)

    def __init__(self, root: Path | None = None, workers: int = 6) -> None:
        super().__init__()
        self.root = root or folder()
        self.provider = Provider()
        self.provider.missed = self.gone.emit
        self.pool = ThreadPoolExecutor(workers, "pictures")
        self.wanted: dict[str, str] = {}            # which picture each place on the screen waits for
        self.broken: set[str] = set()
        self._made.connect(self._arrived, QtCore.Qt.ConnectionType.QueuedConnection)

    def url(self, key: str) -> str:
        return f"image://magpie/made/{key}" if self.provider.has(key) else ""

    def want(self, place: str, sha: str, path: Path, mime: str, box: tuple[int, int], inside: tuple[int, int, int, int], radius: int) -> str:
        """The key of this picture at this size. `ready` says when it is there, unless the place wants another by then."""
        key = f"{sha}-{box[0]}x{box[1]}-{radius}"
        self.wanted[place] = key
        if key not in self.broken and not self.provider.has(key):
            self.pool.submit(self._work, place, key, sha, path, mime, box, inside, radius)
        return key

    def _work(self, place, key, sha, path, mime, box, inside, radius) -> None:
        if self.wanted.get(place) != key or self.provider.has(key):
            return
        try:
            image = _qimage(self.make(sha, path, mime, box, inside, radius))
        except Exception:  # noqa: BLE001 - a picture that cannot be read is shown as one
            image = None
        self._made.emit(key, image)

    def make(self, sha: str, path: Path, mime: str, box, inside, radius: int) -> Image.Image:
        x, y, w, h = inside
        im = self.stored(sha, path, mime, w, h)
        if im.size != (w, h):
            im = im.resize((w, h), Image.Resampling.LANCZOS)
        if (x, y, w, h) != (0, 0, *box):
            tile = Image.new("RGBA", box, (0, 0, 0, 0))
            tile.paste(im, (x, y))
            im = tile
        if radius and min(box) >= 2 * radius:
            im = im.convert("RGBA")
            im.putalpha(ImageChops.multiply(im.getchannel("A"), _rounded(*box, radius)))
        return im

    def stored(self, sha: str, path: Path, mime: str, w: int, h: int) -> Image.Image:
        """The copy on disk if it is large enough for this, else the original."""
        copy = self.root / sha[:2] / f"{sha}.jpg"
        if w <= STORED[0] and h <= STORED[1]:
            for found in (copy, copy.with_suffix(".png")):
                try:
                    im = Image.open(found)
                    im.load()
                    if im.width >= w and im.height >= h:
                        return im
                    break
                except OSError:
                    continue
        im = _open(path, mime, (max(w, STORED[0]), max(h, STORED[1])))
        if not copy.exists() and not copy.with_suffix(".png").exists():
            self._store(im, copy)
        return im

    @staticmethod
    def _store(im: Image.Image, copy: Path) -> None:
        small = im.copy()
        small.thumbnail(STORED, Image.Resampling.LANCZOS)
        clear = small.mode == "RGBA"
        target = copy.with_suffix(".png") if clear else copy
        part = target.with_suffix(f".{threading.get_ident()}")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            small.save(part, "PNG") if clear else small.save(part, "JPEG", quality=87, subsampling=0)
            part.replace(target)
        except OSError:
            part.unlink(missing_ok=True)             # a full disk costs time, not pictures

    def _arrived(self, key: str, image: QtGui.QImage | None) -> None:
        if image is None:
            self.broken.add(key)
        else:
            self.provider.keep(key, image)
        self.ready.emit(key, self.url(key))

    @staticmethod
    def whole(item, path: Path) -> QtGui.QImage | None:
        try:
            return _qimage(_open(path, item.mime, (1600, 1000)))
        except Exception:  # noqa: BLE001
            return None

    def tidy(self, limit: int = DISK) -> int:
        """Remove the copies not used for the longest time, until the rest fits. Returns the bytes that stay."""
        files = []
        for f in self.root.glob("*/*"):
            try:
                s = f.stat()
            except OSError:
                continue
            files.append((max(s.st_atime, s.st_mtime), s.st_size, f))
        total = sum(size for _, size, _ in files)
        for _, size, f in sorted(files):
            if total <= limit:
                break
            f.unlink(missing_ok=True)
            total -= size
        return total
