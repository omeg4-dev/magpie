"""A small invented store for pictures of the window: a plausible week of copying, and three years of screenshots.

    python3 tests/rig/window/showroom.py DIR
"""

from __future__ import annotations

import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "src")]

import invent  # noqa: E402
from magpie.store import Store  # noqa: E402

PATHS = ("~/Documents/nests/spring-survey.ods", "/srv/nests/2026/recording-0412.flac")
READ = "silver spoon found under the hedge, second branch from the left, eleven nests counted this spring"


def copies(r: random.Random) -> list[tuple[bytes, str]]:
    def t(text):
        return text.encode(), "text/plain;charset=utf-8"

    def p(look, w, h):
        return invent.png(invent.picture(r, w, h, look)), "image/png"

    s, c = invent.SENTENCES, invent.CODE
    return [
        t(s[1] + "\n\n" + s[5] + " " + s[7]), t("https://birdwatch.example/sightings/2026/corvids?ref=balcony"), p("chart", 1180, 720), t(c["python"]),
        t(s[0]), t(PATHS[0]), t(invent.COMMANDS[0]), p("photo", 1600, 1000), t(s[2] + "\n" + s[11]), t(c["css"]), t("https://docs.example.dev/guides/nesting-boxes"),
        p("chat", 620, 980), t(s[6]), t(invent.COMMANDS[2]), t(c["json"]), t(s[8] + " " + s[10]), t(PATHS[1]), p("page", 900, 1200), t(c["sql"]), t(s[4]),
        t("https://recipes.example.net/bread/sourdough"), p("terminal", 1240, 640), t(s[9]), t(s[3] + " " + s[12]), t(c["javascript"]), p("table", 1400, 520),
        t("cinnamon ladder 4471"), t(s[13]), p("photo", 1000, 1000), t(c["html"]), t(c["bash"]), t(s[10])]


def build(root: Path, now: float | None = None) -> Store:
    now, r = now or time.time(), random.Random(11)
    store = Store(root / "store")
    ms, age = int(now * 1000), 20_000
    for n, (data, mime) in enumerate(copies(r)):
        entry = store.add(data, mime, at_ms=ms - age)
        if entry.is_image:
            store.set_ocr(entry.id, READ if n % 3 == 1 else "nothing much")
        age = round(age * 1.55) + r.randrange(60_000, 1_500_000)
        if n in (3, 7, 12):
            store.star(entry.id)
        if n in (0, 6):
            store.add(data, mime, at_ms=ms - age // 8)
    at, folder = now - 3000, root / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    looks = ("page", "terminal", "chat", "chart", "photo", "photo", "table", "page")
    for n in range(260):
        w, h = invent.shape(r)
        while w * h < 40_000:
            w, h = invent.shape(r)
        when = time.localtime(at)
        path = folder / f"Screenshot_{time.strftime('%Y-%m-%d_%H-%M-%S', when)}.png"
        path.write_bytes(invent.png(invent.picture(r, w, h, looks[(n * 5 + n // 7) % len(looks)])))
        entry = store.add_file(path, mime="image/png", at_ms=int(at * 1000))
        store.set_ocr(entry.id, READ if n % 9 == 2 else f"{r.choice(invent.WORDS)} {r.choice(invent.WORDS)}")
        if n in (2, 9, 40):
            store.star(entry.id)
        at -= r.expovariate(1 / (86_400 * (0.7 if n < 60 else 5)))
    return store


if __name__ == "__main__":
    build(Path(sys.argv[1]))
