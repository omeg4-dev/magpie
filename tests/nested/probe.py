"""Questions the tests ask a running window (only with MAGPIE_TEST=1): what it shows and where on the desktop that is."""

from __future__ import annotations

from PySide6 import QtCore


def _desktop(w, item, x=0.5, y=0.5) -> list[float]:
    p, corner = item.mapToScene(QtCore.QPointF(item.width() * x, item.height() * y)), w.screen.geometry().topLeft()
    return [corner.x() + w.win.property("leftGap") + p.x(), corner.y() + w.win.property("topGap") + p.y()]


def _all(item):
    if not item.isVisible() or item.opacity() == 0:
        return
    yield item
    for child in item.childItems():
        yield from _all(child)


def find(w, name: str) -> list[float] | None:
    """The middle of the button with this tooltip, or of the text that says this."""
    for item in _all(w.panel):
        if name in (item.property("hint"), item.property("text")):
            return _desktop(w, item)
    return None


def tile(w, at: int) -> list[float]:
    sheet, dpr = w.panel.property("sheet"), w.ui._dpr
    x, y, width, height = (v / dpr for v in w.ui.lay.boxes[at])
    p, corner = sheet.mapToScene(QtCore.QPointF(sheet.property("bleed") + x + width / 2, y + height / 2 - sheet.property("shownY"))), w.screen.geometry().topLeft()
    return [corner.x() + w.win.property("leftGap") + p.x(), corner.y() + w.win.property("topGap") + p.y()]


def state(w) -> dict:
    s = w.ui.shelf
    return {"open": w.is_open, "up": w.up, "mode": s.mode, "query": s.query, "at": s.at, "total": len(s.items), "big": w.ui._big, "toast": w.ui._toast,
            "only": s.only, "screen": w.screen.name(), "motion": w.ui._motion, "size": w.panel.property("size"), "text": s.text(s.at)[:80] if s.items else "",
            "id": s.selected.id if s.selected else None, "starred": bool(s.selected and s.selected.starred), "theme": w.ui._theme["ink"], "pops": len(w.pops),
            "settled": w.ui._settled, "y": w.panel.property("sheet").property("contentY"), "frames": w.frames}
