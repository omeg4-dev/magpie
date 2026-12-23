"""What the window keeps in mind: the tab, the search, the selection, the last deletion."""

from __future__ import annotations

import random

import pytest

from magpie.palette import DEFAULTS, Palette
from magpie.store import Store
from magpie.window.look import contrast, roles
from magpie.window.shelf import Shelf


def put(store, text, **more):
    return store.add(text.encode(), "text/plain;charset=utf-8", **more).id


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    for n in range(6):
        put(s, f"entry number {n}", at_ms=1_700_000_000_000 + n * 1000)
    return s


def names(shelf):
    return [shelf.text(n)[-1] for n in range(len(shelf.items))]


def test_the_newest_is_first_and_selected(store):
    shelf = Shelf(store)
    assert names(shelf) == list("543210") and shelf.at == 0


def test_a_copy_from_elsewhere_leaves_the_selection_on_its_entry(store):
    shelf = Shelf(store)
    shelf.select(2)
    chosen = shelf.selected.id
    put(Store(store.root), "from another process")
    change = shelf.refresh()
    assert (change.how, change.cut, change.by) == ("moved", 0, 1)
    assert shelf.selected.id == chosen and shelf.at == 3
    assert shelf.now_at(2) == 3


def test_nothing_new_is_nothing_to_do(store):
    assert Shelf(store).refresh().how == "same"


def test_delete_selects_the_next_and_undo_brings_it_back(store):
    shelf = Shelf(store)
    shelf.select(2)
    gone = shelf.selected.id
    shelf.delete()
    assert names(shelf) == list("54210") and shelf.at == 2
    shelf.undo()
    assert names(shelf) == list("543210") and shelf.selected.id == gone
    assert shelf.undo().how == "same"


def test_deleting_the_last_one_selects_the_one_before(store):
    shelf = Shelf(store)
    shelf.select(5)
    shelf.delete()
    assert shelf.at == 4


def test_a_tab_that_was_kept_knows_what_was_deleted_and_starred_elsewhere(store):
    """Tabs are kept once they were read. What another tab changes has to reach them."""
    shelf = Shelf(store)
    shelf.set_mode("starred")
    assert shelf.items == []
    shelf.set_mode("grid")
    shelf.star(1)
    shelf.set_mode("starred")
    assert names(shelf) == ["4"]
    shelf.set_mode("clipboard")
    shelf.delete()
    shelf.set_mode("grid")
    assert names(shelf) == list("43210")
    put(Store(store.root), "entry number 9")
    shelf.set_mode("clipboard")
    assert names(shelf)[0] == "9"


def test_search_and_tabs_do_not_mix(store):
    shelf = Shelf(store)
    shelf.set_query("number 3")
    assert names(shelf) == ["3"]
    shelf.set_mode("grid")
    assert names(shelf) == ["3"]
    shelf.set_query("")
    assert len(shelf.items) == 6


def test_one_month_and_back(tmp_path):
    store = Store(tmp_path)
    for n, day in enumerate((1_700_000_000_000, 1_700_100_000_000, 1_690_000_000_000)):
        put(store, f"entry {n}", at_ms=day)
    shelf = Shelf(store)
    shelf.select(2)
    shelf.set_only((2023, 7))
    assert names(shelf) == ["2"]
    shelf.set_only(None)
    assert len(shelf.items) == 3 and shelf.at == 2


def test_text_can_be_read_in_any_palette():
    rng = random.Random(7)

    def some():
        return "#%06x" % rng.randrange(1 << 24)

    fields = [f for f, v in vars(DEFAULTS).items() if isinstance(v, str) and v.startswith("#")]
    palettes = [DEFAULTS] + [Palette(**{**vars(DEFAULTS), **{f: some() for f in fields}}) for _ in range(200)]
    pairs = [("text", "ink"), ("text", "pane"), ("text", "tile"), ("text", "chosen"), ("soft", "ink"), ("soft", "pane"), ("soft", "tile"), ("onAccent", "accent"),
             ("onMark", "mark")]
    for palette in palettes:
        c = roles(palette)
        for front, back in pairs:
            assert contrast(c[front], c[back]) >= 4.45, (front, back, c[front], c[back])
