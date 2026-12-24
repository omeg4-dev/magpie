"""Can everything be reached, and does the view hold still when something is copied? PASS or FAIL per line."""

import sys

from desk import json, keys, run
from PySide6 import QtCore, QtQml

from magpie.config import load
from magpie.store import Store

bad = []


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    if not ok:
        bad.append(name)


def seen(w):
    """The first entry of the view, and how far its top is from the view's: (id, pixels)."""
    sheet, d = w.panel.property("sheet"), w.win.devicePixelRatio()
    at = QtQml.QQmlExpression(QtQml.qmlContext(sheet), sheet, "firstAt(shownY)").evaluate()
    at = int(at[0] if isinstance(at, tuple) else at)
    return w.ui.shelf.items[at].id, round(w.ui.lay.boxes[at][1] - sheet.property("shownY") * d, 1)


def script(w):
    for mode, total in (("clipboard", 4000), ("grid", 4000), ("screenshots", 3200)):
        w.open(mode)
        yield 0.4
        keys(w, "Control+End")
        yield 0.4
        sheet, d = w.panel.property("sheet"), w.win.devicePixelRatio()
        box, y, h = w.ui.lay.boxes[total - 1], sheet.property("shownY") * d, sheet.height() * d
        check(f"{mode}: the oldest of {total}", w.ui.shelf.at == total - 1 and box[1] >= y - 1 and box[1] + box[3] <= y + h + 1)

    for mode in ("clipboard", "grid", "screenshots"):                       # the cells follow the scrolling: never too late?
        w.open(mode)
        yield 0.4
        sheet, d, pool = w.panel.property("sheet"), w.win.devicePixelRatio(), w.panel.property("sheet").property("pool")
        boxes, height, late, looks, crowd = w.ui.lay.boxes, sheet.height(), 0, 0, 0
        for step in (3, -3, 47, -47, 200, -200, 1100, -1100):
            for _ in range(60):
                sheet.setProperty("contentY", max(0, min(sheet.property("last"), sheet.property("contentY") + step)))
                yield 0.004
                top, lead = sheet.property("shownY") * d, sheet.property("lead")
                view = [n for n, (x, y, _w, h) in enumerate(boxes[:3000]) if y + h > top and y < top + height * d]
                looks, crowd = looks + 1, max(crowd, len(view))
                late += bool(view) and not (lead <= view[0] and view[-1] < lead + pool)
        check(f"{mode}: every entry in view has its cell", late == 0 and looks == 480, f"{late} of {looks} looks, at most {crowd} in view of {pool}")
        w.close()
        yield 0.3
    w.open("screenshots")
    yield 0.4

    slider, sheet = w.panel.findChild(QtCore.QObject, "slider"), w.panel.property("sheet")
    names, height, wanted = set(), slider.property("height"), {h.key for h in w.ui.lay.heads}
    ask = QtQml.QQmlExpression(QtQml.qmlContext(slider), slider, "")
    for y in range(int(height) * 2 + 1):                                    # every half pixel a hand could stop at
        ask.setExpression(f"to({y / 2}); month.year * 100 + month.month")
        said = ask.evaluate()
        names.add(int(said[0] if isinstance(said, tuple) else said))
    check("slider: every month can be chosen", len(names) == len(wanted) == 53, f"{len(names)} of {len(wanted)}")
    w.close()
    yield 0.8

    other = Store(load().store)                                             # like the watcher: another connection
    for mode in ("clipboard", "grid"):
        w.open(mode)
        yield 0.4
        w.ui.select(300)
        yield 0.3
        before, chosen = seen(w), w.ui.shelf.selected.id
        new = other.add(f"a new copy while {mode} is open".encode(), "text/plain;charset=utf-8").id
        yield 0.5
        got = w.ui.shelf.items[0].id
        after = seen(w)
        check(f"{mode}: a new copy arrives at the top", got == new and len(w.ui.shelf.items) == 4001)
        check(f"{mode}: the view does not move", mode == "grid" or before == after, before, after)
        if mode == "grid":                                                  # the cards move on by one place, the view stays with the entry
            at = w.ui.shelf.where(chosen)
            y, d = w.panel.property("sheet").property("shownY") * w.win.devicePixelRatio(), w.panel.property("sheet").height() * w.win.devicePixelRatio()
            check("grid: the selected card stays in view", y <= w.ui.lay.boxes[at][1] <= y + d)
        check(f"{mode}: the selection stays", w.ui.shelf.selected.id == chosen)
        other.delete(new)
        yield 0.3
        keys(w, "Control+Home")
        yield 0.3
        new = other.add(f"another one while {mode} shows the newest".encode(), "text/plain;charset=utf-8").id
        yield 0.5
        check(f"{mode}: at the top the new one is seen", w.ui.shelf.items[0].id == new and w.panel.property("sheet").property("contentY") < 1)
        other.delete(new)
        yield 0.2
        w.close()
        yield 0.3

    w.open("clipboard")
    yield 0.4
    for name, query, least in (("two words, turned round", "whistle mountain", 1), ("a quotation", '"mountain whistle"', 1), ("a link as typed", "example.org/birds/magpie?ref", 1),
                               ("a path as typed", "/srv/nests/2026", 1)):
        w.ui.setQuery("")
        w.ui.setMode("clipboard")
        w.ui.setQuery(query)
        yield 0.1
        there, line = len(w.ui.shelf.items), len(other.search(query, limit=5000, source="clipboard"))
        check(f"search: {name}", there >= least and there == line, there, line)
    sys.stdout.flush()
    assert not bad, bad


run(script)
