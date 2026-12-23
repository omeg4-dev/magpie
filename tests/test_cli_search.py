"""The command line finds what the window finds."""

import pytest

from magpie.store import Store
from magpie.window.shelf import Shelf

QUERIES = ["beta alpha", '"alpha beta"', "https://example.org/a?b=c", "/srv/nests/list.txt", "alp", "- alpha", "100%", "a\"b", "", "  "]


def put(store, text, **more):
    return store.add(text.encode(), "text/plain;charset=utf-8", **more).id


@pytest.mark.parametrize("query", QUERIES)
def test_same_result(tmp_path, query):
    store = Store(tmp_path)
    for text in ("alpha beta", "beta and then alpha", "see https://example.org/a?b=c", "/srv/nests/list.txt", "a\"b", "100% wool"):
        put(store, text)
    shelf = Shelf(store)
    shelf.set_query(query)
    if query.strip():
        assert {e.id for e in store.search(query)} == {i.id for i in shelf.items}
    else:
        assert len(shelf.items) == 6


def test_words_in_any_order_and_quotes_in_order(tmp_path):
    store = Store(tmp_path)
    put(store, "alpha beta")
    put(store, "beta alpha")
    assert len(store.search("beta alpha")) == 2
    assert [e.text for e in store.search('"alpha beta"')] == ["alpha beta"]
