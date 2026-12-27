"""The emoji picker's brain: what is on the grid, the thumbnails, and what a chosen one becomes.

Nothing here is drawn on the GUI thread. Thumbnails come from `shot.thumbs.Thumbs`, the sticker that is placed from a worker, the AI
upscale from a thread of its own; the results come back through queued signals.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image
from PySide6 import QtCore, QtGui
from PySide6.QtCore import Property, Signal, Slot

from ..shot import emoji, prefs
from ..shot.thumbs import Thumbs

__all__ = ["Emojis", "GROUPS", "THUMB"]

THUMB = 56
PLACED = 512                                     # fonts carry ~100-160 px bitmaps; anything bigger is scaled once, here
PREFETCH = 150                                   # of every group, so that its first screen is instant
RECENT = "recent"

#: One representative per group, for the strip under the search box.
GROUPS = {
    "Smileys & Emotion": "😀", "People & Body": "👋", "Animals & Nature": "🐻", "Food & Drink": "🍔", "Travel & Places": "🚗",
    "Activities": "⚽", "Objects": "💡", "Symbols": "❤️", "Flags": "🏁",
}
ICONS = {RECENT: "🕘", **GROUPS}


#: FreeType objects are shared between the workers (thumbnails, placing, sharpening). Only reading a glyph from the font is
#: locked: scaling it, and above all the slow upscaler, run beside each other.
FONTS = threading.Lock()


def _one_at_a_time(read):
    def native(platform, char):
        with FONTS:
            return read(platform, char)

    native.locked = True
    return native


if not getattr(emoji.native, "locked", False):   # `sticker` and `sharpen` look the name up in their module when they run
    emoji.native = _one_at_a_time(emoji.native)


def square(image: Image.Image) -> Image.Image:
    """A sharpened glyph centred on a square at its own resolution (no resample)."""
    if image.width == image.height:
        return image
    side = max(image.size)
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return out


def qimage(image: Image.Image) -> QtGui.QImage:
    return QtGui.QImage(image.tobytes(), image.width, image.height, image.width * 4, QtGui.QImage.Format.Format_RGBA8888).copy()


class Emojis(QtCore.QObject):
    changed = Signal()                           # what the grid shows
    stamped = Signal()                           # thumbnails arrived
    platformChanged = Signal()
    sharpeningChanged = Signal()
    opened = Signal()
    closed = Signal()
    placed = Signal(object, str, str)            # surface, char, platform id: put it on the picture
    sharpened = Signal(object, str, str)         # a better surface for one placed before
    held = Signal(bool)                          # saving has to wait
    _drawn = Signal(str, object)
    _made = Signal(int, object, str, str, bool)
    _sharp = Signal(int, str, str, object)

    def __init__(self, provider, state: Path | None = None) -> None:
        super().__init__()
        self.provider, self._state = provider, state
        self.platforms = emoji.available_platforms()
        self.recents = emoji.Recents((state or prefs.folder()) / "emoji-recents.json")
        wanted = prefs.get("platform", root=state)
        self.platform = next((p for p in self.platforms if p.id == wanted), self.platforms[0] if self.platforms else None)
        self.group, self.query = "Smileys & Emotion", ""
        self._chars: list[str] = []
        self._stamp, self.is_open, self._turn, self._pending = 0, False, 0, 0
        self._queues: dict[str, Thumbs] = {}
        self._urls: dict[tuple[str, str], str] = {}
        self._asked: list[str] = []
        self._sharpening: set[tuple[str, str]] = set()
        self._holding = False
        self._resting, self._era = True, 0       # thumbnails ahead of time are drawn only while nothing is on the screen
        self._worker = ThreadPoolExecutor(1, "emoji-place")
        queued = QtCore.Qt.ConnectionType.QueuedConnection
        self._drawn.connect(self._arrived, queued)
        self._made.connect(self._place, queued)
        self._sharp.connect(self._sharpen_done, queued)

    # -- what QML reads --------------------------------------------------------------------------------------------------

    chars = Property("QStringList", lambda s: s._chars, notify=changed)
    groupName = Property(str, lambda s: "" if s.query else s.group, notify=changed)
    stamp = Property(int, lambda s: s._stamp, notify=stamped)
    platformId = Property(str, lambda s: s.platform.id if s.platform else "", notify=platformChanged)
    platformList = Property("QVariantList", lambda s: [{"id": p.id, "label": p.label.split(" ")[0]} for p in s.platforms], constant=True)
    groupList = Property("QVariantList", lambda s: [{"name": n, "char": c, "tip": "Recent" if n == RECENT else n} for n, c in ICONS.items()], constant=True)
    sharpening = Property(bool, lambda s: bool(s._sharpening), notify=sharpeningChanged)

    @Slot(str, result=str)
    def nameOf(self, char: str) -> str:
        return emoji.name_of(char)

    @Slot(str, result=str)
    def thumb(self, char: str) -> str:
        """The picture of this one, or "" and it will be drawn."""
        if self.platform is None:
            return ""
        url = self._urls.get((self.platform.id, char))
        if url:
            return url
        if not self._asked:
            QtCore.QTimer.singleShot(0, self._flush)
        self._asked.append(char)
        return ""

    # -- state -----------------------------------------------------------------------------------------------------------

    def open(self) -> None:
        self.query = ""
        self.group = RECENT if self.recents.items() else "Smileys & Emotion"
        self.is_open = True
        self._refill()
        self.opened.emit()

    def close(self) -> None:
        if self.is_open:
            self.is_open = False
            self.closed.emit()

    @Slot(str)
    def search(self, text: str) -> None:
        if text.strip() != self.query:
            self.query = text.strip()
            self._refill()

    @Slot(str)
    def pickGroup(self, name: str) -> None:
        self.group, self.query = name, ""
        self._refill()

    @Slot(str)
    def pickPlatform(self, platform_id: str) -> None:
        found = next((p for p in self.platforms if p.id == platform_id), None)
        if found is None or found == self.platform:
            return
        self._queue().forget_queue()
        self.platform = found
        prefs.put(self._state, platform=found.id)
        self.platformChanged.emit()
        self._stamp += 1
        self.stamped.emit()
        self.prefetch()

    def _refill(self) -> None:
        if self.query:
            chars = [e.char for e in emoji.search(self.query, limit=180)]
        elif self.group == RECENT:
            chars = self.recents.items()
        else:
            chars = list(emoji.chars_in(self.group))
        self._chars = chars
        self.changed.emit()

    # -- thumbnails ------------------------------------------------------------------------------------------------------

    def _queue(self) -> Thumbs:
        platform = self.platform
        found = self._queues.get(platform.id)
        if found is None:
            def draw(char: str, platform=platform):
                try:
                    return qimage(emoji.sticker(platform, char, THUMB))
                except OSError:
                    return None

            found = self._queues[platform.id] = Thumbs(draw, lambda chars, pid=platform.id: self._drawn.emit(pid, chars))
        return found

    def _flush(self) -> None:
        asked, self._asked = self._asked, []
        if asked and self.platform is not None:
            queue = self._queue()
            done = [c for c in asked if queue.get(c) is not None]
            if done:                             # drawn before, its url only went with another platform's
                self._arrived(self.platform.id, done)
            queue.want(asked)

    def _arrived(self, platform_id: str, chars: list[str]) -> None:
        queue = self._queues.get(platform_id)
        for char in chars:
            image = queue.get(char) if queue else None
            if image is not None and (platform_id, char) not in self._urls:
                code = "-".join(f"{ord(c):x}" for c in char)
                self._urls[platform_id, char] = self.provider.put(f"emoji/{platform_id}/{code}", image)
        if self.is_open and self.platform and platform_id == self.platform.id:
            self._stamp += 1
            self.stamped.emit()

    def prefetch(self) -> None:
        """The first screen of every group and the recent ones, while nothing else is going on."""
        if self.platform is None or not self._resting:
            return
        queue, era = self._queue(), self._era

        def gather() -> None:
            wanted = self.recents.items() + list(ICONS.values())
            for group in GROUPS:
                wanted.extend(emoji.chars_in(group)[:PREFETCH])
            if era == self._era:
                queue.prefetch(wanted)
                if era != self._era:             # a screenshot began in between
                    queue.forget_queue()

        threading.Thread(target=gather, name="emoji-prefetch", daemon=True).start()

    def rest(self, on: bool) -> None:
        """A screenshot begins (False) or nothing is on the screen any more (True)."""
        self._resting = on
        self._era += 1
        if on:
            self.prefetch()
        else:
            for queue in self._queues.values():  # what the picker asks for itself is asked anew when it opens
                queue.forget_queue()
            self._asked = []

    # -- choosing --------------------------------------------------------------------------------------------------------

    @Slot(int)
    def choose(self, index: int) -> None:
        if not 0 <= index < len(self._chars) or self.platform is None:
            return
        char, platform, turn = self._chars[index], self.platform, self._turn
        self.close()
        try:
            self.recents.add(char)
        except OSError:
            pass
        self._pending += 1
        self._hold()

        def make() -> None:
            surface, soft = None, False
            try:
                from ..shot.render import from_pil

                sharp = emoji.cached_sharp(platform, char)
                if sharp is not None:
                    surface = from_pil(square(sharp))
                else:
                    surface = from_pil(emoji.sticker(platform, char, PLACED))
                    soft = emoji.upscale_available()
            finally:
                self._made.emit(turn, surface, char, platform.id, soft)

        self._worker.submit(make)

    def _place(self, turn: int, surface, char: str, platform_id: str, soft: bool) -> None:
        if turn != self._turn:
            return
        self._pending -= 1
        if surface is None:
            self._hold()
            return
        key = (platform_id, char)
        start = soft and key not in self._sharpening
        if start:
            self._sharpening.add(key)
            self.sharpeningChanged.emit()
        self._hold()                             # before it is placed: the board sees it pending
        self.placed.emit(surface, char, platform_id)
        if start:
            platform = next(p for p in self.platforms if p.id == platform_id)

            def sharpen() -> None:
                better = None
                try:
                    from ..shot.render import from_pil

                    image = emoji.sharpen(platform, char)
                    if image is not None:
                        better = from_pil(square(image))
                except Exception:  # noqa: BLE001 - a nicety; the soft one stays
                    better = None
                finally:
                    self._sharp.emit(turn, platform_id, char, better)

            threading.Thread(target=sharpen, name="emoji-sharpen", daemon=True).start()

    def _sharpen_done(self, turn: int, platform_id: str, char: str, surface) -> None:
        if turn != self._turn:
            return
        self._sharpening.discard((platform_id, char))
        self.sharpeningChanged.emit()
        if surface is not None:
            self.sharpened.emit(surface, char, platform_id)
        self._hold()

    def _hold(self) -> None:
        hold = bool(self._pending or self._sharpening)
        if hold != self._holding:
            self._holding = hold
            self.held.emit(hold)

    def forget(self) -> None:
        """The screenshot is over: whatever is still on its way belongs to nobody."""
        self._turn += 1
        self.close()
        self._pending, self._holding = 0, False  # silently: the board forgets its own wait, and must not save now
        if self._sharpening:
            self._sharpening.clear()
            self.sharpeningChanged.emit()
