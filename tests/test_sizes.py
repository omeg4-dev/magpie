"""Tests for the out-of-store picture size cache."""

from __future__ import annotations

import hashlib
import io
import sqlite3
import threading
import time
from pathlib import Path

from PIL import Image

from magpie.sizes import Sizes, size_of


def _sha(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()


def _write_png(path: Path, width: int, height: int) -> Path:
    im = Image.new("RGB", (width, height), (40, 110, 160))
    im.save(path, "PNG")
    return path


def _write_jpeg(path: Path, width: int, height: int, orientation: int | None = None) -> Path:
    im = Image.new("RGB", (width, height), (180, 90, 40))
    if orientation is not None:
        exif = im.getexif()
        exif[274] = orientation
        im.save(path, "JPEG", exif=exif)
    else:
        im.save(path, "JPEG")
    return path


def test_default_path_uses_xdg_cache_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    cache = Sizes()
    try:
        nest = _write_png(tmp_path / "nest.png", 32, 18)
        assert cache.measure([(_sha("nest"), nest)]) == {_sha("nest"): (32, 18)}
        assert (tmp_path / "magpie" / "sizes.db").is_file()
    finally:
        cache.close()


def test_schema_uses_wal_and_without_rowid(tmp_path):
    db_path = tmp_path / "sizes.db"
    cache = Sizes(db_path)
    cache.close()

    with sqlite3.connect(db_path) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'size'").fetchone()[0]
    assert mode.lower() == "wal"
    assert "WITHOUT ROWID" in sql.upper()


def test_size_of_reads_header_without_decoding_pixels(tmp_path):
    png_path = _write_png(tmp_path / "wren.png", 123, 77)
    assert size_of(png_path) == (123, 77)

    # A JPEG whose pixel scan is truncated still has its header intact; reading
    # without load() succeeds.
    buf = io.BytesIO()
    Image.new("RGB", (320, 200), (10, 20, 30)).save(buf, "JPEG")
    raw = buf.getvalue()
    truncated = tmp_path / "truncated.jpg"
    truncated.write_bytes(raw[: len(raw) // 2])
    assert size_of(truncated) == (320, 200)


def test_size_of_jpeg_exif_orientations(tmp_path):
    # Orientations 5..8 swap width and height; 1..4 do not.
    assert size_of(_write_jpeg(tmp_path / "ori1.jpg", 120, 80, orientation=1)) == (120, 80)
    assert size_of(_write_jpeg(tmp_path / "ori3.jpg", 120, 80, orientation=3)) == (120, 80)
    assert size_of(_write_jpeg(tmp_path / "ori5.jpg", 120, 80, orientation=5)) == (80, 120)
    assert size_of(_write_jpeg(tmp_path / "ori6.jpg", 120, 80, orientation=6)) == (80, 120)
    assert size_of(_write_jpeg(tmp_path / "ori7.jpg", 120, 80, orientation=7)) == (80, 120)
    assert size_of(_write_jpeg(tmp_path / "ori8.jpg", 120, 80, orientation=8)) == (80, 120)


def test_size_of_svg_three_variants_and_blob_extension(tmp_path):
    unitless = tmp_path / "sparrow.svg"
    unitless.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120"></svg>', encoding="utf-8")
    assert size_of(unitless) == (240, 120)

    pixels = tmp_path / "robin.svg"
    pixels.write_text('<svg width="150px" height="90.6px"><circle r="10"/></svg>', encoding="utf-8")
    assert size_of(pixels) == (150, 91)

    viewbox_only = tmp_path / "starling.bin"
    viewbox_only.write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" viewBox="-10 -20 640 480">'
        '<rect width="100%" height="100%"/>'
        "</svg>",
        encoding="utf-8",
    )
    assert size_of(viewbox_only) == (640, 480)


def test_size_of_svg_reads_at_most_64kb(tmp_path):
    huge = tmp_path / "heron.svg"
    huge.write_text('<svg width="400" height="250">' + ("<!-- nest -->" * 8000) + "</svg>", encoding="utf-8")
    assert size_of(huge) == (400, 250)

    too_late = tmp_path / "late.svg"
    too_late.write_text("<!-- " + ("feather " * 9000) + ' --><svg width="400" height="250"></svg>', encoding="utf-8")
    assert size_of(too_late) is None


def test_size_of_unusable_zero_negative_and_missing_return_none(tmp_path):
    cases = {
        "zero.svg": b'<svg width="0" height="100" viewBox="0 0 50 50"></svg>',
        "neg.svg": b'<svg width="-10" height="100"></svg>',
        "pct_no_vb.svg": b'<svg width="100%" height="100%"></svg>',
        "bad_vb.svg": b'<svg viewBox="0 0 -20 30"></svg>',
        "short_vb.svg": b'<svg viewBox="0 0 20"></svg>',
        "garbage.bin": b"twigs and feathers, not a picture",
        "empty.bin": b"",
    }
    for name, data in cases.items():
        p = tmp_path / name
        p.write_bytes(data)
        assert size_of(p) is None, name

    assert size_of(tmp_path / "missing.png") is None
    assert size_of(tmp_path) is None


def test_known_get_missing_keep_order_and_deduplicate(tmp_path):
    db_path = tmp_path / "sizes.db"
    good = _write_png(tmp_path / "finch.png", 50, 30)
    bad = tmp_path / "broken.bin"
    bad.write_bytes(b"not a bird picture")

    s_good, s_bad, s_miss = _sha("finch"), _sha("broken"), _sha("gone")
    cache = Sizes(db_path)
    try:
        cache.measure([(s_good, good), (s_bad, bad), (s_miss, tmp_path / "absent.png")])
        assert cache.get(s_good) == (50, 30)
        assert cache.get(s_bad) == (0, 0)
        assert cache.get(s_miss) is None

        assert cache.known([s_miss, s_bad, s_good]) == {s_bad: (0, 0), s_good: (50, 30)}
        other = _sha("jay")
        assert cache.missing([other, s_good, s_miss, other, s_bad, s_miss]) == [other, s_miss]
    finally:
        cache.close()


def test_measure_skips_known_stores_unreadable_not_missing(tmp_path):
    db_path = tmp_path / "sizes.db"
    good = _write_png(tmp_path / "lark.png", 64, 48)
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"corrupt")
    absent = tmp_path / "migrated.png"

    s_good, s_bad, s_absent = _sha("lark"), _sha("bad"), _sha("migrated")
    cache = Sizes(db_path)
    try:
        first = cache.measure([(s_good, good), (s_bad, bad), (s_absent, absent)])
        assert first == {s_good: (64, 48), s_bad: (0, 0)}

        # Delete the good file; cached value is returned without re-reading disk.
        good.unlink()
        # Write a real image at the formerly missing path; it was not cached as (0, 0),
        # so the next measure picks it up.
        _write_png(absent, 90, 45)
        second = cache.measure([(s_good, good), (s_bad, bad), (s_absent, absent)])
        assert second == {s_good: (64, 48), s_bad: (0, 0), s_absent: (90, 45)}
    finally:
        cache.close()


def test_measure_batches_of_200_and_each_callback(tmp_path):
    pic = _write_png(tmp_path / "swift.png", 16, 12)
    items = [(_sha(f"swift-{i}"), pic) for i in range(450)]
    progress: list[int] = []

    cache = Sizes(tmp_path / "sizes.db")
    try:
        res = cache.measure(items, workers=4, each=progress.append)
        assert len(res) == 450
        assert progress == [200, 400, 450]
    finally:
        cache.close()


def test_second_sizes_knows_everything_without_opening_pictures(tmp_path):
    db_path = tmp_path / "sizes.db"
    p1 = _write_png(tmp_path / "owl.png", 111, 222)
    p2 = _write_jpeg(tmp_path / "hawk.jpg", 300, 150, orientation=6)
    s1, s2 = _sha("owl"), _sha("hawk")

    first = Sizes(db_path)
    first.measure([(s1, p1), (s2, p2)])
    first.close()

    p1.unlink()
    p2.unlink()

    second = Sizes(db_path)
    try:
        assert second.missing([s1, s2]) == []
        assert second.known([s1, s2]) == {s1: (111, 222), s2: (150, 300)}
        assert second.measure([(s1, p1), (s2, p2)]) == {s1: (111, 222), s2: (150, 300)}
    finally:
        second.close()

    # After closing the database, lookups still stay in memory without touching disk.
    assert second.get(s1) == (111, 222)
    assert second.known([s1, s2]) == {s1: (111, 222), s2: (150, 300)}
    assert second.missing([s1, s2, _sha("wren")]) == [_sha("wren")]


def test_two_threads_measuring_at_once(tmp_path):
    db_path = tmp_path / "sizes.db"
    p1 = _write_png(tmp_path / "thrush.png", 70, 40)
    p2 = _write_png(tmp_path / "plover.png", 85, 55)
    batch_a = [(_sha(f"a-{i}"), p1) for i in range(250)]
    batch_b = [(_sha(f"b-{i}"), p2) for i in range(250)]

    cache = Sizes(db_path)
    errors: list[BaseException] = []
    results: list[dict[str, tuple[int, int]]] = []

    def run(batch: list[tuple[str, Path]]) -> None:
        try:
            results.append(cache.measure(batch, workers=4))
        except BaseException as exc:
            errors.append(exc)

    try:
        t1 = threading.Thread(target=run, args=(batch_a,))
        t2 = threading.Thread(target=run, args=(batch_b,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert not errors
        assert len(results) == 2
        assert len(cache.known([s for s, _ in batch_a + batch_b])) == 500
        assert cache.get(batch_a[0][0]) == (70, 40)
        assert cache.get(batch_b[0][0]) == (85, 55)
    finally:
        cache.close()

    reopened = Sizes(db_path)
    try:
        assert len(reopened.known([s for s, _ in batch_a + batch_b])) == 500
    finally:
        reopened.close()


def test_damaged_cache_file_is_moved_to_broken(tmp_path):
    db_path = tmp_path / "sizes.db"
    garbage = b"broken nest data that is definitely not sqlite"
    db_path.write_bytes(garbage)

    cache = Sizes(db_path)
    try:
        broken = tmp_path / "sizes.db.broken"
        assert broken.is_file()
        assert broken.read_bytes() == garbage

        pic = _write_png(tmp_path / "dove.png", 44, 66)
        assert cache.measure([(_sha("dove"), pic)]) == {_sha("dove"): (44, 66)}
    finally:
        cache.close()

    reopened = Sizes(db_path)
    try:
        assert reopened.get(_sha("dove")) == (44, 66)
    finally:
        reopened.close()


def test_readonly_folder_works_in_memory_without_raising(tmp_path):
    ro_dir = tmp_path / "readonly"
    ro_dir.mkdir()
    pic = _write_png(tmp_path / "martin.png", 95, 35)
    ro_dir.chmod(0o555)
    try:
        cache = Sizes(ro_dir / "sizes.db")
        try:
            sha = _sha("martin")
            assert cache.measure([(sha, pic)]) == {sha: (95, 35)}
            assert cache.get(sha) == (95, 35)
            assert cache.known([sha]) == {sha: (95, 35)}
            assert cache.missing([sha]) == []
        finally:
            cache.close()
    finally:
        ro_dir.chmod(0o755)


def test_startup_loads_8000_rows_into_memory(tmp_path):
    db_path = tmp_path / "sizes.db"
    rows = [(_sha(f"flock-{i}"), 800, 600) for i in range(8000)]
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE IF NOT EXISTS size(sha TEXT PRIMARY KEY, w INTEGER, h INTEGER) WITHOUT ROWID")
        conn.executemany("INSERT INTO size(sha, w, h) VALUES (?, ?, ?)", rows)
        conn.commit()
    finally:
        conn.close()

    start = time.perf_counter()
    cache = Sizes(db_path)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    cache.close()

    assert elapsed_ms < 250.0, f"loaded 8000 rows in {elapsed_ms:.2f} ms"
    assert cache.get(rows[0][0]) == (800, 600)
    assert cache.get(rows[-1][0]) == (800, 600)
    assert len(cache.known([sha for sha, _, _ in rows])) == 8000
    assert cache.missing([sha for sha, _, _ in rows]) == []
