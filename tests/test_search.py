"""Tests for search query parsing, FTS5 formatting, highlighting and snippets."""

from __future__ import annotations

import sqlite3
import time

import pytest

from magpie.search import fts, marks, snippet, terms


def _fts_table(texts: list[str]) -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute('CREATE VIRTUAL TABLE entry_fts USING fts5(text, tokenize = "unicode61 remove_diacritics 2")')
    for rowid, text in enumerate(texts, 1):
        db.execute("INSERT INTO entry_fts(rowid, text) VALUES (?, ?)", (rowid, text))
    return db


def test_terms_splits_on_whitespace_and_keeps_order():
    assert terms("  sparrow\twren\nfinch  ") == ["sparrow", "wren", "finch"]


def test_terms_keeps_quoted_phrases_and_handles_unclosed_quote():
    assert terms('rsync -av "my dir" "silver spoon') == ["rsync", "-av", "my dir", "silver spoon"]


def test_terms_treats_mid_word_quote_as_ordinary():
    assert terms('cedar 5"x 3"x4"') == ["cedar", '5"x', '3"x4"']


def test_terms_drops_punctuation_only_and_deduplicates():
    assert terms('wren - && | "" "  " 🐦 wren "wren" finch') == ["wren", "finch"]


def test_terms_returns_empty_for_blank_or_symbols():
    assert terms("") == []
    assert terms("   \t\n  ") == []
    assert terms("- && | :::") == []


def test_fts_quotes_terms_escapes_inner_quotes_and_handles_empty():
    assert fts('beta 5"x "silver spoon"') == '"beta"* "5""x"* "silver spoon"*'
    assert fts("NOT alpha AND beta") == '"NOT"* "alpha"* "AND"* "beta"*'
    assert fts("- && |") == ""


def test_marks_prefix_and_multi_word_order():
    assert marks("silver spoons in a nest", "spoo") == [(7, 11)]
    assert marks("alpha beta gamma", "beta alp") == [(0, 3), (6, 10)]
    assert marks("alpha gamma", "beta alp") == []


def test_marks_phrase_matches_only_adjacent_tokens():
    assert marks("a silver spoonful here", '"silver spoon"') == [(2, 14)]
    assert marks("a silver and spoonful here", '"silver spoon"') == []


def test_marks_url_prefix_and_overlap_merging():
    text = "visit https://example.org/bird?species=wren today"
    assert marks(text, "https://example.org/bi") == [(6, 28)]
    assert marks("foobar", "foo foob") == [(0, 4)]
    assert marks("a a a", '"a a"') == [(0, 5)]


def test_marks_maps_back_through_length_changing_folds():
    text = "Straße ﬁle cafe\u0301 nest"
    # "Straße " is 7 chars; "ﬁle " is 4 chars; "cafe\u0301 " is 6 chars
    assert marks(text, "nest") == [(17, 21)]
    assert marks(text, "strasse") == [(0, 6)]
    assert marks(text, "stras") == [(0, 5)]
    assert marks(text, "file") == [(7, 10)]
    assert marks(text, "fi") == [(7, 8)]
    assert marks(text, "cafe") == [(11, 16)]
    assert marks("e\u0301clair", "e") == [(0, 2)]


def test_marks_underscore_is_separator():
    assert marks("bird_nest_count", "bird_ne") == [(0, 7)]
    assert marks("bird_nest_count", "nest") == [(5, 9)]
    assert marks("bird_nest_count", "birdnest") == []


def test_marks_20k_chars_three_terms_is_fast():
    ascii_text = ("sparrow robin wren finch starling " * 600)[:20_000]
    start = time.perf_counter()
    hits = marks(ascii_text, "spar rob wr")
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert hits
    assert elapsed_ms < 60.0

    unicode_text = ("äöü café naïve Straße wren " * 800)[:20_000]
    start = time.perf_counter()
    uhits = marks(unicode_text, "cafe naive wr")
    u_elapsed_ms = (time.perf_counter() - start) * 1000
    assert uhits
    assert u_elapsed_ms < 60.0


def test_snippet_collapses_whitespace_and_returns_short_text_intact():
    text = "  sparrow\n\tbuilt   a   nest  "
    line, hits = snippet(text, "nest", width=120)
    assert line == "sparrow built a nest"
    assert hits == [(16, 20)]
    assert line[hits[0][0] : hits[0][1]] == "nest"


def test_snippet_nothing_matched_shows_beginning_and_snaps_word_border():
    text = "one two three four five six seven eight nine ten eleven"
    line, hits = snippet(text, "kingfisher", width=25)
    assert hits == []
    assert len(line) <= 25
    assert line == "one two three four five…"


def test_snippet_centers_around_first_match_with_word_snap_and_shifted_marks():
    prefix = "oak pine birch maple cedar willow " * 3
    suffix = " river creek brook stream pond lake" * 3
    text = f"{prefix}sparrow nest{suffix}"
    line, hits = snippet(text, "nest", width=40)
    assert len(line) <= 40
    assert line.startswith("…") and line.endswith("…")
    assert len(hits) == 1
    s, e = hits[0]
    assert line[s:e] == "nest"


def test_snippet_near_start_or_end_omits_uncut_ellipsis():
    tail = " branch twig leaf moss feather" * 6
    start_line, start_hits = snippet(f"sparrow nest{tail}", "sparrow", width=35)
    assert not start_line.startswith("…")
    assert start_line.endswith("…")
    assert start_line[start_hits[0][0] : start_hits[0][1]] == "sparrow"

    head = "oak pine birch maple cedar willow " * 5
    end_line, end_hits = snippet(f"{head}kingfisher", "kingfisher", width=35)
    assert end_line.startswith("…")
    assert not end_line.endswith("…")
    assert len(end_line) <= 35
    assert end_line[end_hits[0][0] : end_hits[0][1]] == "kingfisher"


def test_snippet_keeps_multiple_marks_in_window_and_handles_long_unbroken_word():
    line, hits = snippet("a" * 50, "nomatch", width=15)
    assert line == "a" * 14 + "…"
    assert hits == []

    text = "robin " + "x " * 30 + "wren and wren" + " y" * 30
    out, out_hits = snippet(text, "wren", width=30)
    assert len(out) <= 30
    assert [out[s:e] for s, e in out_hits] == ["wren", "wren"]


@pytest.mark.parametrize(
    ("query", "text", "expected"),
    [
        ("ubung", "Tägliche Übung am Morgen", True),
        ("Übung", "taegliche ubung am morgen", True),
        ("cafe", "visit café example.org", True),
        ("naive", "naïve bird nest", True),
        ("eclair", "baked e\u0301clair today", True),
        ("nests/wr", "/home/robin/nests/wren.py", True),
        ("/var/log/nest", "/var/log/nest.log", True),
        ("nests/owl", "/home/robin/nests/wren.py", False),
        ("https://example.org/bi", "see https://example.org/bird?species=wren&count=2", True),
        ("example.org/bird?species=wr", "https://example.org/bird?species=wren&count=2", True),
        ("count=2&page=1", "https://example.org/bird?species=wren&count=2", False),
        ('rsync -av "my dir"', 'rsync -av --delete "/tmp/my dir/nest" /backup', True),
        ('rsync -av "my dir"', "rsync -av /tmp/my/other dir /backup", False),
        ("sparrow", "🐦sparrow 🪹", True),
        ("nest 🐦", "🪹 bird nest", True),
        ("808", "listening on port 8080", True),
        ("2026-12", "log_2026-12-23.txt", True),
        ("v1.2", "release v1.3.0", False),
        ("nest", "bird_nest_count", True),
        ("bird_ne", "bird_nest_count", True),
        ("bird nest", "bird_nest_count", True),
        ("bird_nest", "bird nest count", True),
        ("birdnest", "bird_nest_count", False),
        ('5"x', 'cut 5"x8" cedar board', True),
        ('"silver spoon', "a silver spoonful of seeds", True),
        ('"silver spoon', "a spoon of silver", False),
        ("alpha - && | beta", "beta before alpha", True),
        ("alpha missing", "only alpha here", False),
    ],
)
def test_fts_and_marks_agree_against_sqlite_fts5(query: str, text: str, expected: bool):
    fts_expr = fts(query)
    assert fts_expr != ""
    db = _fts_table([text])
    matched = bool(db.execute("SELECT rowid FROM entry_fts WHERE entry_fts MATCH ?", (fts_expr,)).fetchall())
    has_marks = bool(marks(text, query))
    assert matched is expected
    assert has_marks is expected
