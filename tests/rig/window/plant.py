"""Plant an invented store: 4,000 copies and 3,200 screenshots, with the shapes and dates of a real one.

    python3 tests/rig/window/plant.py DIR [entries] [screenshots] [months]

Writes DIR/magpie.toml, DIR/store, DIR/shots. Does nothing when DIR is already planted with the same numbers.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "src")]

import invent  # noqa: E402

from magpie.store import Store  # noqa: E402

#: "Now" for the planted store: the newest entry is this old, so "just now" and "14:32" both appear.
MIX = (("link", 0.187), ("multi", 0.14), ("code", 0.16), ("command", 0.09), ("path", 0.07), ("word", 0.10), ("sentence", 1.0))


def _shot(job) -> tuple[str, int]:
    path, seed, at = job
    r = random.Random(seed)
    w, h = (2320, 80) if seed % 1600 == 7 else invent.shape(r)       # 29:1, the extreme
    im = invent.picture(r, w, h)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "PNG", compress_level=1)
    os.utime(path, (at, at))
    return path, at


def _copy(seed: int) -> bytes:
    r = random.Random(seed)
    return invent.png(invent.picture(r, *invent.shape(r)))


def month_list(now: datetime, count: int) -> list[tuple[int, int]]:
    """`count` months up to this one, with a gap or two, as real folders have."""
    out, y, m = [], now.year, now.month
    while len(out) < count:
        if (y, m) not in ((2023, 2), (2024, 8)):
            out.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def plant(root: Path, entries: int = 4000, shots: int = 3200, months: int = 53, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    want = {"entries": entries, "shots": shots, "months": months, "v": 6}
    mark = root / "planted.json"
    if mark.exists() and json.loads(mark.read_text())["want"] == want:
        return json.loads(mark.read_text())
    if mark.exists():                                # planted by an older version of this file: start over
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "magpie.toml").write_text(f'store = "{root}/store"\nscreenshots = "{root}/shots"\nshots_root = "{root}/shots"\nshots_fallback = "{root}/shots"\n')
    r = random.Random(20261223)
    ends = now.timestamp()

    jobs, where = [], month_list(now, months)
    weights = [0.4 + r.random() * 1.6 for _ in where]
    per = [max(1, round(shots * w / sum(weights))) for w in weights]
    per[0] += shots - sum(per)
    for (y, m), n in zip(where, per):
        first = datetime(y, m, 1).timestamp()
        last = min(ends - 60, (datetime(y + m // 12, m % 12 + 1, 1)).timestamp() - 1)
        for i in range(n):
            at = int(r.uniform(first, last))
            jobs.append((f"{root}/shots/{y}-{m:02d}/{datetime.fromtimestamp(at):%Y-%m-%d_%H-%M-%S}_{i:03d}.png", len(jobs) + 1, at))
    store = Store(root / "store")
    db = store.db
    db.execute("BEGIN")
    pictures = round(entries * 0.16)
    with ProcessPoolExecutor() as pool:
        for path, at in pool.map(_shot, jobs, chunksize=16):
            e = store.add_file(path, mime="image/png", at_ms=at * 1000)
            if r.random() < 0.8:
                store.set_ocr(e.id, " ".join(r.sample(invent.WORDS, 9)))
        blobs = pool.map(_copy, range(500_000, 500_000 + pictures), chunksize=8)
        kinds = ["picture"] * pictures + ["text"] * (entries - pictures)
        r.shuffle(kinds)
        seen: set[str] = set()
        # Newest first in time: dense today, then back to the end of May.
        span = ends - datetime(now.year, 5, 30).timestamp()
        for i, kind in enumerate(kinds):
            at = int((ends - 25 - (i * 170 if i < 60 else 60 * 170 + (i - 60) / entries * (span - 60 * 170))) * 1000)
            approx = i > entries * 0.83
            if kind == "picture":
                e = store.add(next(blobs), "image/png", at_ms=at, time_approx=approx)
                store.set_ocr(e.id, " ".join(r.sample(invent.WORDS, 9)))
                continue
            pick, name = r.random(), "sentence"
            for name, share in MIX:
                if pick < share:
                    break
                pick -= share
            body = invent.text(r, name) if i != 40 else "\n".join(invent.text(r, "code") for _ in range(4000))[:225_664]
            while body in seen:                 # the store would count it as a repeat, not as an entry
                body = body.rstrip() + f" {r.randrange(10_000)}"
            seen.add(body)
            store.add(body.encode(), "text/plain;charset=utf-8", at_ms=at, time_approx=approx)
    oldest = db.execute("SELECT id FROM entry WHERE source='clipboard' ORDER BY last_seen_ms LIMIT 1").fetchone()[0]
    db.execute("UPDATE entry SET starred = 1 WHERE id IN (SELECT id FROM entry WHERE source='clipboard' ORDER BY last_seen_ms DESC LIMIT 12 OFFSET 3)")
    db.execute("COMMIT")
    said = {"want": want, "entries": store.count(source="clipboard"), "shots": store.count(source="screenshot"),
            "months": len(store.months(source="screenshot")), "oldest": oldest}
    mark.write_text(json.dumps(said))
    return said


if __name__ == "__main__":
    print(json.dumps(plant(Path(sys.argv[1]).expanduser().resolve(), *map(int, sys.argv[2:]))))
