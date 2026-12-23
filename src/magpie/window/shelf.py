"""What the window is looking at: which entries, in which month, and which one is selected.

This is `Browse` for a window that can hold everything. Reading every entry without its text takes eight milliseconds for
four thousand of them, so there are no pages, and the end of the list is the oldest thing ever copied. The texts are asked
for when a row is about to be drawn.

`refresh` says what became of the list, because the window moves: one row gone or a few new ones on top can be shown as
exactly that. Everything else is a new list.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import NamedTuple

from ..store import Store

__all__ = ["Shelf", "Item", "Change", "MODES"]

FILTERS = {"clipboard": {"source": "clipboard"}, "grid": {"source": "clipboard"}, "starred": {"starred": True}, "screenshots": {"source": "screenshot"}}
MODES = ("clipboard", "grid", "starred", "screenshots")
CHUNK = 32


class Item(NamedTuple):
    id: int
    sha256: str
    kind: str
    mime: str
    source: str
    path: str | None
    bytes: int
    first_seen_ms: int
    last_seen_ms: int
    times_seen: int
    starred: int
    time_approx: int


@dataclass(frozen=True)
class Change:
    how: str                    # "same" | "marks" (a star) | "moved" (`by` rows more or fewer at `cut`) | "fresh"
    cut: int = 0
    by: int = 0


@lru_cache(maxsize=None)
def _month(hour: int) -> tuple[int, int]:
    return time.localtime(hour * 3600)[:2]


def month_of(ms: int) -> tuple[int, int]:
    """The month on the calendar at home. The store's own `months` counts in UTC, which puts new year's eve in January."""
    return _month(ms // 3_600_000)


class Shelf:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.mode, self.query = "clipboard", ""
        self.only: tuple[int, int] | None = None
        self.items: list[Item] = []
        self.at = -1
        self.undoable: tuple[int, int] | None = None        # (entry, where it was)
        self._seen = -1
        self._texts: dict[int, str] = {}
        self._before: list[int] = []
        self._whole: dict[str, tuple[int, list[Item]]] = {}  # every tab as it was last read, as long as nobody writes
        self.refresh(force=True)

    # -- the list ------------------------------------------------------------------------------------

    def refresh(self, force: bool = False) -> Change:
        """Look again, if anybody wrote to the store. The selection stays on its entry."""
        version = self.store.version()
        if not force and version == self._seen:
            return Change("same")
        self._seen = version
        self._whole.clear()                                 # the version does not count what this process writes itself
        was = self.selected
        change = self._take(self._read())
        if was is not None and (self.selected is None or self.selected.id != was.id):
            at = self.where(was.id)
            self.at = at if at >= 0 else min(max(self.at, 0), len(self.items) - 1)
        if self.at < 0 and self.items:
            self.at = 0
        return change

    def _read(self) -> list[Item]:
        version, items = self._whole.get(self.mode, (-1, []))
        if self.query or version != self._seen:
            items = list(map(Item._make, self.store.index(query=self.query, **FILTERS[self.mode])))
            if not self.query:
                self._whole[self.mode] = (self._seen, items)
        return items if self.only is None else [i for i in items if month_of(i.last_seen_ms) == self.only]

    def _take(self, new: list[Item]) -> Change:
        old, self.items = self.items, new
        self._before = [i.id for i in old]
        ids = [i.id for i in new]
        if ids == self._before:
            return Change("same" if old == new else "marks")
        few, cut = min(len(old), len(new)), 0
        while cut < few and ids[cut] == self._before[cut]:
            cut += 1
        tail = 0
        while tail < few - cut and ids[-1 - tail] == self._before[-1 - tail]:
            tail += 1
        return Change("moved", cut, len(new) - len(old)) if cut + tail == few else Change("fresh")

    def where(self, entry_id: int) -> int:
        return next((n for n, i in enumerate(self.items) if i.id == entry_id), -1)

    def now_at(self, before: int) -> int:
        """Where the entry is that was at this place before the last change; -1 if it is gone."""
        return self.where(self._before[before]) if 0 <= before < len(self._before) else -1

    def months(self) -> list[tuple[int, int]]:
        return [month_of(i.last_seen_ms) for i in self.items]

    def text(self, at: int) -> str:
        """The beginning of an entry's text. Read for a stretch of rows at once: whoever draws one draws the next."""
        entry = self.items[at]
        if entry.id not in self._texts:
            start = at // CHUNK * CHUNK
            if len(self._texts) > 4000:
                self._texts.clear()
            self._texts.update(self.store.texts([i.id for i in self.items[start:start + CHUNK]]))
        return self._texts.get(entry.id, "")

    # -- what it shows -------------------------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        if mode not in FILTERS:
            raise ValueError(f"no such mode: {mode}")
        self.mode, self.only = mode, None
        self._anew()

    def set_query(self, query: str) -> None:
        """Typing is a question about everything, so it leaves the chosen month behind."""
        self.query, self.only = query, None
        self._anew()

    def set_only(self, month: tuple[int, int] | None) -> None:
        was = self.selected
        self.only = month
        self._anew()
        at = self.where(was.id) if was else -1
        if at >= 0:
            self.at = at

    def _anew(self) -> None:
        self._seen = self.store.version()
        self._take(self._read())
        self.at = 0 if self.items else -1

    # -- the selection -------------------------------------------------------------------------------

    @property
    def selected(self) -> Item | None:
        return self.items[self.at] if 0 <= self.at < len(self.items) else None

    def select(self, at: int) -> None:
        if self.items:
            self.at = max(0, min(len(self.items) - 1, at))

    # -- keeping and losing ----------------------------------------------------------------------------

    def star(self, at: int) -> Change:
        if not 0 <= at < len(self.items):
            return Change("same")
        self.store.star(self.items[at].id, not self.items[at].starred)
        return self.refresh(force=True)

    def delete(self) -> Change:
        """Hide the selected one; the one that takes its place is selected next."""
        entry, at = self.selected, self.at
        if entry is None:
            return Change("same")
        self.store.delete(entry.id)
        self._whole.clear()
        self.undoable = (entry.id, at)
        change = self._take(self._read())
        self.at = min(at, len(self.items) - 1)
        return change

    def undo(self) -> Change:
        if self.undoable is None:
            return Change("same")
        entry, _ = self.undoable
        self.undoable = None
        self.store.restore(entry)
        self._whole.clear()
        change = self._take(self._read())
        at = self.where(entry)
        self.at = at if at >= 0 else min(max(self.at, 0), len(self.items) - 1)
        return change
