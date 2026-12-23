"""Colours for code: Pygments' tokens in the wallpaper's colours. Slow enough to belong on a worker for anything long."""

from __future__ import annotations

from functools import lru_cache
from html import escape

__all__ = ["runs", "html", "learn", "LIMIT"]

#: More than this is not coloured. Nobody reads the end of a pasted log for its syntax.
LIMIT = 12_000

ROLES = (("Token.Comment", "comment"), ("Token.Literal.String", "string"), ("Token.Literal.Number", "number"), ("Token.Keyword", "keyword"),
         ("Token.Operator.Word", "keyword"), ("Token.Name.Function", "name"), ("Token.Name.Class", "name"), ("Token.Name.Builtin", "name"),
         ("Token.Name.Decorator", "name"), ("Token.Name.Attribute", "name"), ("Token.Name.Tag", "tag"), ("Token.Name.Variable", "number"),
         ("Token.Generic.Inserted", "string"), ("Token.Generic.Deleted", "tag"), ("Token.Generic.Heading", "name"), ("Token.Generic.Subheading", "name"))


@lru_cache(maxsize=None)
def _role(kind) -> str:
    name = str(kind)
    return next((role for start, role in ROLES if name.startswith(start)), "")


@lru_cache(maxsize=None)
def _lexer(language: str):
    from pygments.lexers import get_lexer_by_name
    from pygments.util import ClassNotFound

    try:
        return get_lexer_by_name(language, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return None


def learn() -> None:
    """The first use of a language costs 20 ms. Pay for the usual ones on a worker, before anybody waits."""
    for language in ("python", "bash", "json", "javascript", "html", "css", "sql", "diff", "yaml", "toml", "ini", "xml", "c", "java", "rust", "go", "lua", "typescript"):
        _lexer(language)


@lru_cache(maxsize=256)
def runs(text: str, language: str) -> tuple[tuple[int, int, str], ...]:
    """(from, to, role) for everything that has a colour. Empty when nothing is known about the language."""
    lexer = _lexer(language) if language else None
    if lexer is None:
        return ()
    out, at = [], 0
    for kind, part in lexer.get_tokens(text[:LIMIT]):
        role, end = _role(kind), at + len(part)
        if role and part.strip():
            if out and out[-1][2] == role and out[-1][1] == at:
                out[-1] = (out[-1][0], end, role)
            else:
                out.append((at, end, role))
        at = end
    return tuple(out)


def html(text: str, start: int, end: int, found, marks, colours: dict) -> str:
    """One stretch of a text as HTML, coloured by `found` and with what was searched for on a ground of its own."""
    cuts = {start, end}
    for a, b, *_ in (*found, *marks):
        if a < end and b > start:
            cuts.update((max(a, start), min(b, end)))
    points, out, r, m = sorted(cuts), [], 0, 0
    for a, b in zip(points, points[1:]):
        while r < len(found) and found[r][1] <= a:
            r += 1
        while m < len(marks) and marks[m][1] <= a:
            m += 1
        style = ""
        if m < len(marks) and marks[m][0] <= a:
            style = f"background-color:{colours['mark']};color:{colours['onMark']}"
        elif r < len(found) and found[r][0] <= a:
            style = f"color:{colours['code_' + found[r][2]]}"
        part = escape(text[a:b])
        out.append(f'<span style="{style}">{part}</span>' if style else part)
    return "".join(out)
