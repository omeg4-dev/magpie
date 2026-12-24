"""What QML sees as `ui`: the entries, where each of them lies, and what can be done with them.

Positions are computed here once per list, in whole device pixels, and handed over in one piece; QML only adds the
scroll offset. What copies, opens or closes goes out through `hands`, so the window runs on any store without a desktop.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path

from PySide6 import QtCore, QtGui
from PySide6.QtCore import Property, Signal, Slot

from .. import kinds, search, wall
from ..palette import DEFAULTS, Palette
from ..sizes import Sizes
from . import frame, paint, words
from .look import roles
from .pictures import Pictures
from .shelf import MODES, Change, Shelf

SANS, MONO = "IBM Plex Sans", "FiraCode Nerd Font Mono"


class Hands:
    """The actions that reach outside. This one does nothing."""

    def copy(self, item) -> None: ...
    def copy_path(self, item) -> None: ...
    def go_to(self, target: str) -> None: ...
    def pop_out(self, item) -> None: ...
    def drag(self, item, key: str) -> None: ...
    def drag_left(self) -> None: ...
    def leave(self) -> None: ...


def _value(name: str, kind, signal):
    return Property(kind, lambda self: getattr(self, "_" + name), notify=signal)


class Bridge(QtCore.QObject):
    themeChanged = Signal()
    frameChanged = Signal()
    shownChanged = Signal()
    modeChanged = Signal()
    queryChanged = Signal()
    layoutChanged = Signal()
    atChanged = Signal()
    chosenChanged = Signal()
    revChanged = Signal()
    bigChanged = Signal()
    toastChanged = Signal()
    ready = Signal(str, str)
    gone = Signal(str)
    _coloured = Signal(int, object)
    _measured = Signal()

    def __init__(self, store, hands: Hands | None = None, sizes: Sizes | None = None, pictures: Pictures | None = None) -> None:
        super().__init__()
        self.hands = hands or Hands()
        self.shelf, self.store = Shelf(store), store
        self.sizes, self.pictures = sizes or Sizes(), pictures or Pictures()
        self.pictures.ready.connect(self.ready)
        self.pictures.gone.connect(self.gone, QtCore.Qt.ConnectionType.QueuedConnection)
        self._coloured.connect(self._take_colours, QtCore.Qt.ConnectionType.QueuedConnection)
        self._measured.connect(self._sized, QtCore.Qt.ConnectionType.QueuedConnection)
        self._theme = roles(DEFAULTS)
        self._sans, self._weight = fonts()
        self._dpr, self._rev, self._toast = 1.0, 0, ""
        self._small, self._large = frame.SMALL, frame.LARGE
        self._shown, self._settled, self._motion, self._big = True, True, True, False
        self._layout, self._chosen, self._runs = "{}", {}, ()
        self._text, self._marks = "", []
        self._rows: OrderedDict = OrderedDict()
        self._measuring = False
        self.lay: wall.Layout | None = None
        self._lays: dict[str, tuple] = {}            # each tab's last layout, with what it was made from
        self._layout_key, self._data, self._look = 0, 0, 0
        self._stamps: dict[tuple, int] = {}
        self._layouts = self._counter = 0
        self.relay()
        self._choose()

    # -- what QML reads ------------------------------------------------------------------------------

    theme = _value("theme", "QVariantMap", themeChanged)
    dpr = _value("dpr", float, frameChanged)
    sans = _value("sans", str, frameChanged)
    weight = _value("weight", int, frameChanged)
    frame = Property("QVariantMap", lambda self: {**frame.numbers(), "smallW": self._small[0], "smallH": self._small[1], "largeW": self._large[0],
                                                  "largeH": self._large[1]}, notify=frameChanged)
    shown = _value("shown", bool, shownChanged)
    settled = _value("settled", bool, shownChanged)
    motion = _value("motion", bool, shownChanged)
    mode = Property(str, lambda self: self.shelf.mode, notify=modeChanged)
    kind = Property(str, lambda self: frame.LAYERS[self.shelf.mode], notify=modeChanged)
    query = Property(str, lambda self: self.shelf.query, notify=queryChanged)
    layout = _value("layout", str, layoutChanged)
    layoutKey = _value("layout_key", int, layoutChanged)      # the same number, the same layout: a tab that has it is done
    total = Property(int, lambda self: len(self.shelf.items), notify=layoutChanged)
    only = Property(str, lambda self: words.month_name(self.shelf.only) if self.shelf.only else "", notify=layoutChanged)
    at = Property(int, lambda self: self.shelf.at, notify=atChanged)
    chosen = _value("chosen", "QVariantMap", chosenChanged)
    rev = _value("rev", int, revChanged)
    big = _value("big", bool, bigChanged)
    toast = _value("toast", str, toastChanged)

    # -- layout --------------------------------------------------------------------------------------

    def _device(self, value: float) -> int:
        return round(value * self._dpr)

    @Slot()
    def relay(self, change: Change | None = None) -> None:
        """Work out where everything lies. `change` says how the last list became this one, so that it can be shown."""
        kind, d = frame.LAYERS[self.shelf.mode], self._device
        made = (self.shelf.items, self._dpr, self._small, self._large)
        had = self._lays.get(self.shelf.mode)
        if change is None and had and had[0][0] is made[0] and had[0][1:] == made[1:]:
            _, self.lay, self._layout, self._layout_key = had
            self.layoutChanged.emit()
            return
        months = self.shelf.months()
        width = d(frame.inner(kind, self._large if kind != "list" else self._small))
        if kind == "list":
            lay = wall.even(len(months), width, d(frame.ROW), 0, months=months)
        elif kind == "cards":
            lay = wall.even(len(months), width, d(frame.CARD), d(frame.GAP), d(frame.CARD_LEAST), months, d(frame.HEAD))
        else:
            known = self.sizes.known(i.sha256 for i in self.shelf.items)
            lay = wall.justify([known.get(i.sha256, (0, 0)) for i in self.shelf.items], width, d(frame.TILE), d(frame.WALL_GAP), months, d(frame.HEAD))
        self.lay = lay
        change = change or Change("fresh")
        self._layout = json.dumps({
            "kind": kind, "height": lay.height, "boxes": [v for box in lay.boxes for v in box], "how": change.how, "cut": change.cut, "by": change.by,
            "heads": [{"y": h.y, "first": h.first, "name": words.month_name(h.key), "year": h.key[0], "month": h.key[1], "count": words.count(h.count)}
                      for h in lay.heads]}, separators=(",", ":"))
        self._layout_key = self._layouts = self._layouts + 1
        self._lays[self.shelf.mode] = (made, lay, self._layout, self._layout_key)
        self.layoutChanged.emit()
        self._measure()

    def _measure(self) -> None:
        """Pictures nobody has measured yet. The wall is laid out again when all of them are known."""
        missing = [i for i in self.shelf.items if i.kind == "image" and self.sizes.get(i.sha256) is None]
        if missing and not self._measuring:
            self._measuring = True

            def work():
                self.sizes.measure([(i.sha256, self.store.file_of(i)) for i in missing])
                self._measured.emit()

            self.pictures.pool.submit(work)
        elif not missing:
            self._measuring = False

    @Slot()
    def _sized(self) -> None:
        self._measuring = False
        self._rows.clear()
        self._lays.clear()
        self._data += 1
        self.relay(Change("moved", 0, 0))            # the place in the list stays
        self._bump()
        self._choose()

    def _changed(self, change: Change) -> None:
        if change.how != "same":
            self._data += 1
        if change.how == "marks":
            self._bump()
        elif change.how != "same":
            self.relay(change)
            self._bump()
        self.atChanged.emit()
        self._choose()

    def _bump(self) -> None:
        """A number for what the cells show. The same content has the same number, however often it comes back."""
        key = (self.shelf.mode, self.shelf.query, self.shelf.only, self._data, self._look)
        if key not in self._stamps:
            if len(self._stamps) > 400:
                self._stamps.clear()
            self._counter = self._counter + 1
            self._stamps[key] = self._counter
        self._rev = self._stamps[key]
        self.revChanged.emit()

    @Slot(int, result=int)
    def nowAt(self, before: int) -> int:
        return self.shelf.now_at(before)

    # -- one row, card or tile --------------------------------------------------------------------------

    @Slot(int, result="QVariantMap")
    def row(self, at: int) -> dict:
        if not 0 <= at < len(self.shelf.items):
            return {}
        item, kind = self.shelf.items[at], frame.LAYERS[self.shelf.mode]
        key = (item, kind)
        found = self._rows.get(key)
        if found is None:
            found = self._rows[key] = self._row(at, item, kind)
            if len(self._rows) > 600:
                self._rows.popitem(last=False)
        return {**found, "time": words.when(item.last_seen_ms if item.path is None else item.first_seen_ms, approx=bool(item.time_approx))}

    def _row(self, at: int, item, kind: str) -> dict:
        row = {"id": item.id, "kind": item.kind, "starred": bool(item.starred), "icon": "text", "title": "", "sub": "", "mono": False, "html": False,
               "subMono": False, "body": ""}
        if kind == "wall":
            return row
        text = self.shelf.text(at)
        if item.kind == "image":
            size = self.sizes.get(item.sha256) or (0, 0)
            row.update(icon="picture", title=Path(item.path).name if item.path else "Picture", sub=f"{size[0]} × {size[1]}" if size[0] else "")
            if self.shelf.query and text:
                row.update(sub=self._found(text, 48), subHtml=True)
            return row
        if item.kind == "files":
            names = [Path(line).name for line in text.split() if line.strip()]
            row.update(icon="file", title=", ".join(names) or "No files", sub=f"{len(names)} file" + "s" * (len(names) != 1))
            return row
        if item.kind == "binary":
            row.update(icon="file", title=item.mime.split(";")[0])
            return row
        look = kinds.look(text)
        row["kind"] = look.kind
        if look.kind == "link":
            rest = text.strip().partition("://")[2] or text.strip()
            row.update(icon="link", title=look.title, sub=rest.partition("/")[2] and "/" + rest.partition("/")[2] or text.strip(), subMono=True, body=text.strip())
        elif look.kind == "path":
            row.update(icon="file", title=look.title, sub=str(Path(text.strip()).parent), mono=True, subMono=True, body=text.strip())
        elif look.kind == "code":
            lines = [line.rstrip() for line in text.splitlines() if line.strip()] or [""]
            row.update(icon="code", title=lines[0].strip(), sub="  ".join(line.strip() for line in lines[1:4]), mono=True, subMono=True)
            row["short"] = len(lines) < 3
            row["body"] = self._coloured_html(text[:700], look.language, row["short"]) if kind == "cards" else ""
        else:
            row.update(title=" ".join(text[:400].split()) or "Blank", body=text[:420].strip() if kind == "cards" else "")
        if self.shelf.query and kind == "list":
            spot, marks = search.snippet(text, self.shelf.query, 96 if look.kind == "sentence" else 52)
            shown = words.marked(spot, marks, self._theme["mark"], self._theme["onMark"])
            if look.kind == "sentence":
                row.update(title=shown, html=True)
            elif marks and not search.marks(row["title"], self.shelf.query, every=False):
                row.update(sub=shown, subHtml=True)
            else:
                row.update(title=words.marked(row["title"][:52], search.marks(row["title"][:52], self.shelf.query, every=False), self._theme["mark"], self._theme["onMark"]),
                           html=True)
        elif self.shelf.query and kind == "cards" and look.kind != "code":
            shown = row["body"][:420]
            row.update(body=words.marked(shown, search.marks(shown, self.shelf.query, every=False), self._theme["mark"], self._theme["onMark"]).replace("\n", "<br>"), html=True)
        return row

    def _found(self, text: str, width: int) -> str:
        spot, marks = search.snippet(text, self.shelf.query, width)
        return words.marked(spot, marks, self._theme["mark"], self._theme["onMark"])

    def _coloured_html(self, text: str, language: str, wrap: bool) -> str:
        marks = search.marks(text, self.shelf.query, every=False) if self.shelf.query else []
        return f'<pre style="white-space:{"pre-wrap" if wrap else "pre"}">' + paint.html(text, 0, len(text), paint.runs(text, language), marks, self._theme) + "</pre>"

    @Slot(str, int, int, int, int, bool, result=str)
    def picture(self, place: str, at: int, w: int, h: int, radius: int, whole: bool) -> str:
        """Ask for an entry's picture in a box of device pixels. `whole` boxes have the picture's own shape already."""
        if not 0 <= at < len(self.shelf.items) or w < 1 or h < 1:
            return ""
        item = self.shelf.items[at]
        if item.kind != "image":
            return ""
        size = self.sizes.get(item.sha256) or (0, 0)
        inside = (0, 0, w, h) if whole or not size[0] else wall.fit(size, w, h)
        return self.pictures.want(place, item.sha256, self.store.file_of(item), item.mime, (w, h), inside, radius)

    @Slot(str, result=str)
    def url(self, key: str) -> str:
        return self.pictures.url(key)

    @Slot(str, result=bool)
    def broken(self, key: str) -> bool:
        return key in self.pictures.broken

    @Slot(int, int, int, result="QVariantList")
    def fit(self, at: int, w: int, h: int) -> list[int]:
        """Where the picture lies in a room of w × h device pixels: whole, in the middle, never larger than it is."""
        item = self.shelf.items[at] if 0 <= at < len(self.shelf.items) else None
        size = (self.sizes.get(item.sha256) if item else None) or (0, 0)
        return list(wall.fit(size, w, h))

    # -- the selected one ---------------------------------------------------------------------------------

    def _choose(self) -> None:
        item = self.shelf.selected
        self._text, self._marks, self._runs = "", [], ()
        if item is None:
            self._chosen = {}
        else:
            entry = self.store.get(item.id)
            size = self.sizes.get(item.sha256)
            look = kinds.look(entry.text) if entry.kind == "text" else None
            if entry.kind in ("text", "files"):
                self._text = entry.text
                self._marks = search.marks(entry.text[:200_000], self.shelf.query, every=False) if self.shelf.query else []
            said = words.details(entry, look, size)
            self._chosen = {
                "id": entry.id, "kind": look.kind if look else entry.kind, "starred": entry.starred, "image": entry.is_image, **said,
                "w": size[0] if size else 0, "h": size[1] if size else 0, "site": look.title if look and look.kind == "link" else "",
                "target": look.target if look else entry.path or "", "hasFile": bool(entry.path), "mono": bool(look and look.kind in ("code", "path", "link")),
                "read": self._found(entry.text, 110) if entry.is_image and self.shelf.query and entry.text else "",
                "pieces": len(words.pieces(self._text)) if self._text else 0}
            self._parts = words.pieces(self._text)
            if look and look.kind == "code" and look.language:
                text, language = self._text, look.language
                self.pictures.pool.submit(lambda: self._coloured.emit(entry.id, paint.runs(text[:paint.LIMIT], language)))
        self.chosenChanged.emit()

    @Slot(int, object)
    def _take_colours(self, entry_id: int, found) -> None:
        if self._chosen.get("id") == entry_id and found:
            self._runs = found
            self._chosen = {**self._chosen, "coloured": True}
            self.chosenChanged.emit()

    @Slot(int, result="QVariantMap")
    def piece(self, number: int) -> dict:
        """One stretch of the selected text, as it is or as HTML when something in it has a colour."""
        if not self._text or number >= len(self._parts):
            return {"text": "", "html": False}
        a, b = self._parts[number]
        end = b - 1 if b > a and self._text[b - 1] == "\n" and b < len(self._text) else b
        marks = [m for m in self._marks if m[0] < end and m[1] > a]
        found = [r for r in self._runs if r[0] < end and r[1] > a]
        if not marks and not found:
            return {"text": self._text[a:end], "html": False}
        return {"text": f'<div style="white-space:pre-wrap;line-height:{125 if self._chosen["mono"] else 130}%">{paint.html(self._text, a, end, found, marks, self._theme)}</div>', "html": True}

    # -- what can be done ----------------------------------------------------------------------------------

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode == self.shelf.mode or mode not in MODES:
            return
        self.shelf.set_mode(mode)
        self._new_list(self.modeChanged)

    @Slot(int)
    def turn(self, by: int) -> None:
        self.setMode(MODES[(MODES.index(self.shelf.mode) + by) % len(MODES)])

    @Slot(str)
    def setQuery(self, query: str) -> None:
        if query != self.shelf.query:
            self._rows.clear()
            self.shelf.set_query(query)
            self._new_list(self.queryChanged)

    def _new_list(self, signal=None) -> None:
        self.setBig(False)
        if signal is not None:
            signal.emit()
        self.relay()
        self._bump()
        self.atChanged.emit()
        self._choose()

    @Slot(int, int)
    def showMonth(self, year: int, month: int) -> None:
        """Only this month; asked again, everything."""
        self.shelf.set_only(None if self.shelf.only == (year, month) else (year, month))
        self._new_list()

    @Slot(int)
    def select(self, at: int) -> None:
        if at != self.shelf.at and self.shelf.items:
            self.shelf.select(at)
            self.atChanged.emit()
            self._choose()

    @Slot(int, int)
    def move(self, dx: int, dy: int) -> None:
        if self.lay and self.shelf.items:
            self.select(self.lay.beside(max(self.shelf.at, 0), dx, dy))

    @Slot(bool)
    def setBig(self, on: bool) -> None:
        on = on and self.shelf.selected is not None
        if on != self._big:
            self._big = on
            self.bigChanged.emit()

    @Slot(int)
    def star(self, at: int) -> None:
        self._changed(self.shelf.star(self.shelf.at if at < 0 else at))

    @Slot()
    def remove(self) -> None:
        if self.shelf.selected is None:
            return
        change = self.shelf.delete()
        if not self.shelf.items:
            self.setBig(False)
        self._changed(change)
        self.say("Deleted")

    @Slot()
    def undo(self) -> None:
        self._changed(self.shelf.undo())
        self.say("")

    @Slot(str)
    def say(self, text: str) -> None:
        self._toast = text
        self.toastChanged.emit()

    @Slot(str)
    def do(self, action: str) -> None:
        """copy, path, open, folder, pop, leave: whatever leaves this window."""
        item = self.shelf.selected
        if action == "leave":
            self.hands.leave()
        elif item is None:
            return
        elif action == "copy":
            self.hands.copy(item)
        elif action == "path" and item.path:
            self.hands.copy_path(item)
        elif action == "open" and self._chosen.get("target"):
            self.hands.go_to(self._chosen["target"])
        elif action == "folder" and item.path:
            self.hands.go_to(str(Path(item.path).parent))
        elif action == "pop" and item.kind == "image":
            self.hands.pop_out(item)

    @Slot(int, str)
    def drag(self, at: int, key: str) -> None:
        if 0 <= at < len(self.shelf.items):
            self.hands.drag(self.shelf.items[at], key)

    @Slot()
    def dragLeft(self) -> None:
        self.hands.drag_left()

    # -- from the process ----------------------------------------------------------------------------------

    def refresh(self) -> None:
        self._changed(self.shelf.refresh())

    def dress(self, palette: Palette) -> None:
        new = roles(palette)
        if new != self._theme:
            self._theme = new
            self._look += 1
            self._rows.clear()
            self.themeChanged.emit()
            self._bump()
            self._choose()

    def fit_to(self, screen: tuple[int, int], dpr: float) -> None:
        small, large = frame.fitting(screen)
        if (small, large, dpr) != (self._small, self._large, self._dpr):
            self._small, self._large, self._dpr = small, large, dpr
            self.frameChanged.emit()
            self.relay()

    def put(self, **state) -> None:
        for name, value in state.items():
            setattr(self, "_" + name, value)
        self.shownChanged.emit()


def fonts() -> tuple[str, int]:
    """The family and weight sentences are set in.

    A family installed as web fonts too comes in pieces, and Qt may take the piece with only the Cyrillic letters. So each
    candidate has to prove itself. Shell prompts are full of glyphs that only a Nerd Font has, hence the substitutes.
    """
    for family in (SANS, "Inter Variable", "Inter", "Noto Sans"):
        QtGui.QFont.insertSubstitutions(family, ["Inter Variable", MONO])
    for family, weight in ((SANS, 450), (SANS, 400), ("Inter Variable", 400), ("Inter", 400), ("Noto Sans", 400)):
        font = QtGui.QFont(family)
        font.setWeight(QtGui.QFont.Weight(weight))
        raw = QtGui.QRawFont.fromFont(font)
        if raw.familyName().startswith(family) and all(raw.supportsCharacter(ord(c)) for c in "aZ9äß×…“"):
            return family, weight
    return "sans-serif", 400
