"""Turning what you typed into an FTS5 query, and showing where it matched.

A clipboard is mostly URLs, paths and commands, so a typed filter like
``https://example.org/bi`` or ``rsync -av "my dir"`` is full of characters
FTS5 reads as syntax. Splitting into individually quoted terms makes every
word match in any order while keeping the last token of each term as a prefix,
so the list narrows as you type and the window can highlight where it hit.
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["terms", "fts", "marks", "snippet"]

_TOKEN_RE = re.compile(r"[^\W_]+")
_WORD_SNAP = 15


def terms(query: str) -> list[str]:
    """Cut a query into deduplicated terms in order, dropping punctuation-only tokens."""
    found: list[str] = []
    seen: set[str] = set()
    i = 0
    n = len(query)
    while i < n:
        while i < n and query[i].isspace():
            i += 1
        if i >= n:
            break
        if query[i] == '"':
            end = query.find('"', i + 1)
            if end == -1:
                raw = query[i + 1 :]
                i = n
            else:
                raw = query[i + 1 : end]
                i = end + 1
        else:
            start = i
            while i < n and not query[i].isspace():
                i += 1
            raw = query[start:i]
        if raw not in seen and any(c.isalnum() for c in raw):
            seen.add(raw)
            found.append(raw)
    return found


def fts(query: str) -> str:
    """Format a query for FTS5 MATCH with each term quoted and prefix-matched."""
    return " ".join('"' + term.replace('"', '""') + '"*' for term in terms(query))


def _fold_char(ch: str, cache: dict[str, str]) -> str:
    if ord(ch) < 128:
        return ch.lower()
    fc = cache.get(ch)
    if fc is None:
        fc = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c)).casefold()
        cache[ch] = fc
    return fc


def _fold_text(text: str) -> str:
    if text.isascii():
        return text.lower()
    cache: dict[str, str] = {}
    return "".join(_fold_char(ch, cache) for ch in text)


def _fold_with_map(text: str) -> tuple[str, list[int] | None, list[int] | None]:
    if text.isascii():
        return text.lower(), None, None
    cache: dict[str, str] = {}
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    for i, ch in enumerate(text):
        fc = _fold_char(ch, cache)
        if fc:
            for c in fc:
                out.append(c)
                starts.append(i)
                ends.append(i + 1)
        elif ends and unicodedata.combining(ch):
            ends[-1] = i + 1
    return "".join(out), starts, ends


def _match_term(text_tokens: list[tuple[str, int]], q_tokens: list[str]) -> list[tuple[int, int]]:
    k = len(q_tokens)
    if k == 1:
        head = q_tokens[0]
        length = len(head)
        return [(pos, pos + length) for tok, pos in text_tokens if tok.startswith(head)]

    first = q_tokens[0]
    last = q_tokens[-1]
    last_len = len(last)
    hits: list[tuple[int, int]] = []
    for i in range(len(text_tokens) - k + 1):
        if text_tokens[i][0] != first:
            continue
        if all(text_tokens[i + j][0] == q_tokens[j] for j in range(1, k - 1)) and text_tokens[i + k - 1][0].startswith(last):
            hits.append((text_tokens[i][1], text_tokens[i + k - 1][1] + last_len))
    return hits


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    ranges.sort()
    merged: list[tuple[int, int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def marks(text: str, query: str, every: bool = True) -> list[tuple[int, int]]:
    """Return sorted, merged character ranges in ``text`` that made ``query`` match.

    With ``every`` off, a part of a text shows the words it has, although the others are somewhere else in it."""
    term_list = terms(query)
    if not term_list or not text:
        return []

    folded, starts, ends = _fold_with_map(text)
    text_tokens = [(m.group(0), m.start()) for m in _TOKEN_RE.finditer(folded)]
    if not text_tokens:
        return []

    raw: list[tuple[int, int]] = []
    for term in term_list:
        q_tokens = _TOKEN_RE.findall(_fold_text(term))
        if not q_tokens:
            return []
        hits = _match_term(text_tokens, q_tokens)
        if not hits and every:
            return []
        raw.extend(hits)

    if starts is not None and ends is not None:
        raw = [(starts[s], ends[e - 1]) for s, e in raw]
    return _merge_ranges(raw)


def _window_around(line: str, m_start: int, m_end: int, width: int) -> tuple[int, int, bool, bool]:
    n = len(line)
    m_mid = (m_start + m_end) // 2
    start = max(0, min(m_start, m_mid - width // 2))
    end = min(n, start + width)
    if end == n:
        start = max(0, min(m_start, end - width))

    has_left = start > 0
    has_right = end < n
    avail = width - has_left - has_right
    if avail <= 0:
        has_right = False
        return m_start, min(n, m_start + width - has_left), has_left, False

    if not has_left:
        end = min(n, avail)
        if end < m_end and m_start > 0 and m_end - m_start <= width - 2:
            has_left = True
            avail = width - 2
            start = max(1, min(m_start, m_mid - avail // 2))
            end = min(n, start + avail)
    elif not has_right:
        start = max(0, min(m_start, n - avail))
        end = n
    else:
        start = max(1, min(m_start, m_mid - avail // 2))
        end = start + avail
        if end < m_end and m_end - m_start <= avail:
            end = m_end
            start = max(1, end - avail)
        if end >= n:
            end = n
            has_right = False
            start = max(1, min(m_start, end - (width - 1)))

    if has_left and start > 0 and line[start - 1] != " ":
        snap = line.find(" ", start, min(m_start, start + _WORD_SNAP))
        if snap != -1:
            start = snap + 1
    if has_right and end < n and line[end] != " ":
        snap = line.rfind(" ", max(start + 1, m_end, end - _WORD_SNAP), end)
        if snap != -1:
            end = snap
    return start, end, has_left, has_right


def snippet(text: str, query: str, width: int = 120) -> tuple[str, list[tuple[int, int]]]:
    """One collapsed line of at most ``width`` chars around the first match, with marks."""
    if width <= 0:
        return "", []
    line = " ".join(text.split())
    if not line:
        return "", []

    hits = marks(line, query, every=False)
    if len(line) <= width:
        return line, hits
    if width == 1:
        return "…", []

    if not hits:
        end = width - 1
        if line[end] != " ":
            snap = line.rfind(" ", max(1, end - _WORD_SNAP), end)
            if snap != -1:
                end = snap
        return line[:end] + "…", []

    start, end, has_left, has_right = _window_around(line, hits[0][0], hits[0][1], width)
    prefix = 1 if has_left else 0
    out = ("…" if has_left else "") + line[start:end] + ("…" if has_right else "")
    shifted = [
        (max(ms, start) - start + prefix, min(me, end) - start + prefix)
        for ms, me in hits
        if me > start and ms < end
    ]
    return out, shifted
