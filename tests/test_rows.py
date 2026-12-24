"""What a row of the list says about an entry."""

import re

import pytest

pytest.importorskip("PySide6")

from PySide6 import QtGui  # noqa: E402

from magpie.store import Store  # noqa: E402

VIDEO = "https://www.birdwatch.example/watch?v=silver-spoon&t=90s"


@pytest.fixture
def ui(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    from magpie.window.bridge import Bridge

    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["magpie"])
    store = Store(tmp_path / "store")
    store.add(VIDEO.encode(), "text/plain;charset=utf-8")
    bridge = Bridge(store)
    bridge.setMode("clipboard")
    bridge.refresh()
    yield bridge
    del app


def test_a_link_is_shown_in_one_piece(ui):
    row = ui.row(0)
    assert row["kind"] == "link"
    assert row["title"] == VIDEO
    assert row["sub"] == ""


def test_and_in_one_piece_when_searched_for(ui):
    ui.setQuery("silver")
    row = ui.row(0)
    assert row["html"] and row["sub"] == ""
    plain = re.sub(r"<[^>]+>", "", row["title"]).replace("&amp;", "&")
    assert plain == VIDEO and "background-color" in row["title"]


def test_a_card_still_names_the_site_above_the_link(ui):
    ui.setMode("grid")
    row = ui.row(0)
    assert (row["title"], row["body"]) == ("birdwatch.example", VIDEO)


def test_a_long_link_found_by_its_end_shows_that_end_on_two_lines(ui):
    long = "https://maps.example.com/" + "/".join(f"way{n}" for n in range(40)) + "/kingfisher?from=balcony"
    Store(ui.store.root).add(long.encode(), "text/plain;charset=utf-8")            # like the watcher: another connection
    ui.refresh()
    assert ui.row(0)["title"] == long
    ui.setQuery("kingfisher")
    plain = re.sub(r"<[^>]+>", "", ui.row(0)["title"])
    assert "kingfisher" in plain and len(plain) <= 72
