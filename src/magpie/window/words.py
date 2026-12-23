"""What a row, a card and the preview say. No Qt: deciding what to say is not drawing."""

from __future__ import annotations

import time
from datetime import datetime
from html import escape
from pathlib import Path

from .. import facts

__all__ = ["when", "moment", "month_name", "marked", "details", "pieces", "count"]

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def count(number: int) -> str:
    return f"{number:,}"


def month_name(key: tuple[int, int]) -> str:
    return f"{MONTHS[key[1] - 1]} {key[0]}"


def when(ms: int, now: float | None = None, approx: bool = False) -> str:
    """"just now", "14:32", "Tue 14:32", "3 Oct 2025". A reconstructed time says so with a "~"."""
    now = time.time() if now is None else now
    then, today = datetime.fromtimestamp(ms / 1000), datetime.fromtimestamp(now)
    days = (today.date() - then.date()).days
    if 0 <= now - ms / 1000 < 60:
        said = "just now"
    elif days == 0:
        said = f"{then:%H:%M}"
    elif 0 < days < 7:
        said = f"{DAYS[then.weekday()]} {then:%H:%M}"
    else:
        said = f"{then.day} {MONTHS[then.month - 1][:3]} {then.year}"
    return f"~{said}" if approx else said


def moment(ms: int, approx: bool = False) -> str:
    """The whole of it, for the preview: "Tuesday" is no help a year later."""
    then = datetime.fromtimestamp(ms / 1000)
    said = f"{DAYS[then.weekday()]}, {then.day} {MONTHS[then.month - 1]} {then.year}, {then:%H:%M}"
    return f"{said} (reconstructed)" if approx else said


def marked(text: str, marks: list[tuple[int, int]], ground: str, ink: str) -> str:
    """HTML of the text with what was searched for on a coloured ground."""
    out, at = [], 0
    for a, b in marks:
        out += [escape(text[at:a]), f'<span style="background-color:{ground};color:{ink}">', escape(text[a:b]), "</span>"]
        at = b
    return "".join(out) + escape(text[at:])


def details(entry, look=None, size: tuple[int, int] | None = None) -> dict:
    """Title, one line of facts, one line of when; and where it lives, if it is a file."""
    line = []
    if entry.kind == "image":
        if size and size[0]:
            line.append(f"{size[0]} × {size[1]}")
        line.append(entry.mime.split("/", 1)[-1].split(";")[0].split("+")[0].upper())
    elif entry.kind == "text":
        rows, letters = len(entry.text.splitlines()) or 1, len(entry.text)
        if look is not None and look.kind == "code" and look.language:
            line.append(LANGUAGES.get(look.language, look.language.capitalize()))
        line.append(f"{count(letters)} character" + "s" * (letters != 1))
        if rows > 1:
            line.append(f"{count(rows)} lines")
    else:
        line.append(entry.mime.split(";")[0])
    if entry.kind != "text" or entry.bytes >= 10_000:
        line.append(facts.size(entry.bytes))
    # The hourly look through the screenshot folder counts as seeing a file again, so for files the number says nothing.
    if entry.times_seen > 1 and entry.source != "screenshot":
        line.append(f"copied {count(entry.times_seen)} times")
    path = Path(entry.path) if entry.path else None
    return {"line": line, "when": moment(entry.last_seen_ms if path is None else entry.first_seen_ms, entry.time_approx),
            "name": path.name if path else "", "folder": _short(path.parent) if path else ""}


LANGUAGES = {"python": "Python", "bash": "Shell", "json": "JSON", "html": "HTML", "css": "CSS", "javascript": "JavaScript", "sql": "SQL",
             "toml": "TOML", "yaml": "YAML", "ini": "Config", "diff": "Diff", "xml": "XML", "lua": "Lua", "c": "C", "rust": "Rust"}


def _short(folder: Path) -> str:
    home = str(Path.home())
    said = str(folder)
    return "~" + said[len(home):] if said == home or said.startswith(home + "/") else said


def pieces(text: str, size: int = 1200) -> list[tuple[int, int]]:
    """Cuts a long text into parts that each take well under a frame to lay out: at line ends, else between words."""
    out, at = [], 0
    while len(text) - at > size:
        cut = text.rfind("\n", at + size // 3, at + size)
        cut = cut + 1 if cut > 0 else text.rfind(" ", at + size // 3, at + size) + 1 or at + size
        out.append((at, cut))
        at = cut
    out.append((at, len(text)))
    return out
