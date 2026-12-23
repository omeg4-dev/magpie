"""Remember how large every picture is, outside the store.

The gallery lays out thousands of pictures before it draws the first one, so it
needs every width and height up front. The store schema does not carry them, so
they are measured once from the image header and kept in a separate SQLite
cache keyed by sha256.
"""

from __future__ import annotations

import math
import os
import re
import sqlite3
import threading
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image

__all__ = ["Sizes", "size_of"]

_BATCH = 200
_SVG_HEAD_BYTES = 65536
_SVG_CHUNK_BYTES = 4096
_ORIENTATION_TAG = 274
_SWAP_ORIENTATIONS = frozenset((5, 6, 7, 8))
_LENGTH_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(?:px)?$", re.IGNORECASE)
_VIEWBOX_SPLIT_RE = re.compile(r"[\s,]+")
_SCHEMA = "CREATE TABLE IF NOT EXISTS size(sha TEXT PRIMARY KEY, w INTEGER, h INTEGER) WITHOUT ROWID"


class Sizes:
    """Thread-safe, disk-backed cache of picture dimensions keyed by sha256."""

    def __init__(self, path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[int, int]] = {}
        self._db: sqlite3.Connection | None = None

        target = _default_path() if path is None else Path(path)
        self._db, self._cache = _open_cache(target)

    def known(self, shas: Iterable[str]) -> dict[str, tuple[int, int]]:
        with self._lock:
            cache = self._cache
            return {sha: size for sha in shas if (size := cache.get(sha)) is not None}

    def get(self, sha: str) -> tuple[int, int] | None:
        with self._lock:
            return self._cache.get(sha)

    def missing(self, shas: Iterable[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        with self._lock:
            cache = self._cache
            for sha in shas:
                if sha not in cache and sha not in seen:
                    seen.add(sha)
                    out.append(sha)
        return out

    def measure(
        self,
        items: Iterable[tuple[str, Path]],
        workers: int = 8,
        each: Callable[[int], None] | None = None,
    ) -> dict[str, tuple[int, int]]:
        requested: list[str] = []
        seen: set[str] = set()
        todo: list[tuple[str, Path]] = []
        with self._lock:
            cache = self._cache
            for sha, path in items:
                if sha not in seen:
                    seen.add(sha)
                    requested.append(sha)
                    if sha not in cache:
                        todo.append((sha, Path(path)))

        if todo:
            self._measure_batch(todo, workers, each)

        with self._lock:
            cache = self._cache
            return {sha: size for sha in requested if (size := cache.get(sha)) is not None}

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                try:
                    self._db.close()
                except sqlite3.Error:
                    pass
                self._db = None

    def _measure_batch(
        self,
        todo: list[tuple[str, Path]],
        workers: int,
        each: Callable[[int], None] | None,
    ) -> None:
        batch: list[tuple[str, int, int]] = []
        done = 0
        last_reported = 0

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [pool.submit(_measure_one, item) for item in todo]
            for fut in as_completed(futures):
                sha, size = fut.result()
                done += 1
                if size is not None:
                    batch.append((sha, size[0], size[1]))
                if len(batch) >= _BATCH:
                    self._commit(batch)
                    batch.clear()
                    if each is not None:
                        each(done)
                        last_reported = done

        if batch:
            self._commit(batch)
        if each is not None and done > last_reported:
            each(done)

    def _commit(self, batch: list[tuple[str, int, int]]) -> None:
        if not batch:
            return
        with self._lock:
            for sha, w, h in batch:
                self._cache[sha] = (w, h)
            if self._db is None:
                return
            try:
                self._db.executemany(
                    "INSERT OR REPLACE INTO size(sha, w, h) VALUES (?, ?, ?)",
                    batch,
                )
                self._db.commit()
            except (sqlite3.Error, OSError):
                try:
                    self._db.close()
                except sqlite3.Error:
                    pass
                self._db = None


def size_of(path: Path) -> tuple[int, int] | None:
    """Measure a picture from its header without decoding pixels."""
    try:
        p = Path(path)
        try:
            with Image.open(p) as im:
                w, h = im.size
                if im.format == "JPEG" and _exif_orientation(im) in _SWAP_ORIENTATIONS:
                    w, h = h, w
                return (int(w), int(h)) if w > 0 and h > 0 else None
        except Image.UnidentifiedImageError:
            return _svg_size(p)
    except Exception:
        return None


def _default_path() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "magpie" / "sizes.db"


def _open_cache(path: Path) -> tuple[sqlite3.Connection | None, dict[str, tuple[int, int]]]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None, {}

    try:
        return _open_db(path)
    except sqlite3.DatabaseError as exc:
        if not _is_damaged_db(exc) or not path.is_file():
            return None, {}
        try:
            _quarantine_broken(path)
            return _open_db(path)
        except (OSError, sqlite3.Error):
            return None, {}
    except (OSError, sqlite3.Error):
        return None, {}


def _open_db(path: Path) -> tuple[sqlite3.Connection, dict[str, tuple[int, int]]]:
    db = sqlite3.connect(path, check_same_thread=False)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(_SCHEMA)
        cache = {sha: (w, h) for sha, w, h in db.execute("SELECT sha, w, h FROM size").fetchall()}
        return db, cache
    except Exception:
        db.close()
        raise


def _is_damaged_db(exc: sqlite3.DatabaseError) -> bool:
    msg = str(exc).lower()
    if "readonly" in msg or "unable to open" in msg or "permission" in msg:
        return False
    return (
        type(exc) is sqlite3.DatabaseError
        or "not a database" in msg
        or "malformed" in msg
        or "corrupt" in msg
    )


def _quarantine_broken(path: Path) -> None:
    os.replace(path, path.with_name(path.name + ".broken"))
    for suffix in ("-wal", "-shm", "-journal"):
        path.with_name(path.name + suffix).unlink(missing_ok=True)


def _measure_one(item: tuple[str, Path]) -> tuple[str, tuple[int, int] | None]:
    sha, path = item
    size = size_of(path)
    if size is None and _exists(path):
        return sha, (0, 0)
    return sha, size


def _exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _exif_orientation(im: Image.Image) -> int | None:
    try:
        val = im.getexif().get(_ORIENTATION_TAG)
        return int(val) if val is not None else None
    except Exception:
        return None


def _svg_size(path: Path) -> tuple[int, int] | None:
    parser = ET.XMLPullParser(["start"])
    read = 0
    attrib: dict[str, str] | None = None
    try:
        with open(path, "rb") as fh:
            while read < _SVG_HEAD_BYTES:
                chunk = fh.read(min(_SVG_CHUNK_BYTES, _SVG_HEAD_BYTES - read))
                if not chunk:
                    break
                read += len(chunk)
                parser.feed(chunk)
                for _, elem in parser.read_events():
                    if elem.tag != "svg" and not elem.tag.endswith("}svg"):
                        return None
                    attrib = elem.attrib
                    break
                if attrib is not None:
                    break
    except Exception:
        return None
    if attrib is None:
        return None
    return _svg_dimensions(attrib)


def _svg_dimensions(attrib: dict[str, str]) -> tuple[int, int] | None:
    raw_w = attrib.get("width")
    raw_h = attrib.get("height")
    w = _svg_length(raw_w) if raw_w is not None else None
    h = _svg_length(raw_h) if raw_h is not None else None
    if (w is not None and w <= 0) or (h is not None and h <= 0):
        return None
    if w is not None and h is not None:
        rw, rh = round(w), round(h)
        return (rw, rh) if rw > 0 and rh > 0 else None

    viewbox = attrib.get("viewBox")
    if viewbox is None:
        return None
    parts = _VIEWBOX_SPLIT_RE.split(viewbox.strip())
    if len(parts) != 4:
        return None
    try:
        nums = [float(part) for part in parts]
    except ValueError:
        return None
    if not all(math.isfinite(n) for n in nums):
        return None
    vb_w, vb_h = nums[2], nums[3]
    if vb_w <= 0 or vb_h <= 0:
        return None
    rw, rh = round(vb_w), round(vb_h)
    return (rw, rh) if rw > 0 and rh > 0 else None


def _svg_length(value: str) -> float | None:
    match = _LENGTH_RE.match(value.strip())
    if match is None:
        return None
    num = float(match.group(1))
    return num if math.isfinite(num) else None
