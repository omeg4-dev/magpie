"""Invented clipboard content: sentences, links, code, paths and pictures. Nobody's real screen, ever.

Everything is made from a seed, so two stores planted on different days are the same store.
"""

from __future__ import annotations

import io
import math
import random

from PIL import Image, ImageDraw, ImageFont

FONTS = "/usr/share/fonts/noto/NotoSans-{}.ttf"
MONO = "/usr/share/fonts/noto/NotoSansMono-Regular.ttf"

SENTENCES = """The magpie on the balcony has found the silver spoon again and nobody is surprised.
Could you water the tomatoes on Thursday? The key is under the blue pot, not the green one.
Meeting moved to half past three, same room, bring the drawings of the birdhouse.
I counted eleven nests between the station and the old mill, two more than last spring.
A good label says what the thing is and not what it would like to be.
Remember: the ferry on Sunday leaves from the north pier and takes no bicycles.
Three cups of flour, one spoon of salt, and more patience than you think you have.
The recording from the garden is on the drive, the interesting part starts after nine minutes.
Please send the invoice to the new address, the old one is a bakery now.
We could paint the door yellow, but then the neighbours would have won.
The map is right and the forest is wrong, she said, and walked on.
Tickets for the evening concert are at the box office under the name Feathers.
Half of the notes were about birds and the other half were about the notes.
It rains on the left side of the street and nowhere else.""".splitlines()

WORDS = ("feather nest silver spoon balcony branch morning ladder harbour lantern pebble meadow thistle window kettle "
         "garden ticket station bridge yellow cinnamon paper compass river orchard button marble whistle copper "
         "blanket island candle violin sparrow notebook umbrella pepper mountain engine letter mirror").split()

SITES = (("example.org", "birds/magpie"), ("birdwatch.example", "sightings/2026/corvids"), ("maps.example.com", "routes/north-pier"),
         ("docs.example.dev", "guides/nesting-boxes"), ("recipes.example.net", "bread/sourdough"), ("news.example.com", "local/ferry-timetable"),
         ("git.example.dev", "feathers/nest-planner/issues/214"), ("video.example.tv", "watch?v=silver-spoon&t=540"))

CODE = {
    "python": '''def shiny(objects, minimum=0.6):
    """What a magpie would take home, best first."""
    found = [o for o in objects if o.gloss >= minimum]
    for item in sorted(found, key=lambda o: -o.gloss):
        print(f"{item.name:<12} {item.gloss:.2f}")
    return found
''',
    "bash": '''for nest in ~/nests/*/; do
    count=$(find "$nest" -name '*.egg' | wc -l)
    [ "$count" -gt 3 ] && echo "$nest is full"
done
''',
    "css": '''.nest {
  display: grid;
  gap: 12px;
  background: #1b1d22;
  border-radius: 14px;
}
''',
    "json": '''{
  "name": "nest-planner",
  "version": "2.4.1",
  "twigs": ["hazel", "birch"],
  "waterproof": true
}
''',
    "javascript": '''const nests = await fetchNests({ since: "2026-03-01" });
nests
  .filter((n) => n.eggs > 0)
  .forEach((n) => console.log(`${n.tree}: ${n.eggs}`));
''',
    "html": '''<section class="sightings">
  <h2>Seen this week</h2>
  <p>Eleven magpies, <em>one</em> spoon.</p>
</section>
''',
    "sql": '''SELECT tree, COUNT(*) AS nests
FROM sightings
WHERE seen_on >= '2026-03-01'
GROUP BY tree ORDER BY nests DESC;
''',
}
COMMANDS = ("rsync -av ~/nests/ backup:/srv/nests/", "git log --oneline --graph --since='2 weeks ago'", "\U000f08c7 ~ \u276f systemctl --user restart nest-counter",
            "ffmpeg -i garden.mkv -ss 00:09:00 -t 45 -c copy magpie.mkv", "sudo pacman -S --needed birdfont")
PATHS = ("/home/robin/Pictures/garden/magpie-on-fence.png", "~/Documents/nests/spring-survey.ods", "/srv/nests/2026/recording-0412.flac",
         "/etc/nest-counter/config.toml", "~/Projects/nest-planner/src/planner/twigs.py")


def text(r: random.Random, kind: str) -> str:
    n = r.randrange(100, 9999)
    if kind == "link":
        host, path = r.choice(SITES)
        return f"https://{host}/{path}{'&' if '?' in path else '?'}ref={r.choice(WORDS)}{n}"
    if kind == "path":
        base, dot, ext = r.choice(PATHS).rpartition(".")
        return f"{base}-{n}.{ext}"
    if kind == "command":
        return f"{r.choice(COMMANDS)}  # {r.choice(WORDS)} {n}"
    if kind == "code":
        body = r.choice(list(CODE.values()))
        return body.replace("nest", r.choice(WORDS)) + (f"\n# {n}\n" if "def " in body or "done" in body else "\n" * (n % 3))
    if kind == "word":
        return f"{r.choice(WORDS)} {r.choice(WORDS)} {n}"
    lines = r.sample(SENTENCES, 1 if kind == "sentence" else r.randrange(2, 9))
    return ("\n\n" if n % 2 else "\n").join(lines) + f" {r.choice(WORDS).capitalize()} {n}."


def shape(r: random.Random) -> tuple[int, int]:
    """Sizes with the spread of a real screenshot folder: median 1.6:1 and 820 px wide, long tails."""
    z = r.gauss(0, 1)
    ratio = 1.6 * math.exp(z * (0.793 if z > 0 else 0.586))
    ratio = max(0.18, min(29.0, ratio))
    width = max(40, min(2560, round(820 * math.exp(r.gauss(0, 0.62)))))
    height = round(width / ratio)
    if height > 1440:
        width, height = max(40, round(1440 * ratio)), 1440
    return width, max(20, height)


def _font(size: int, bold: bool = False, mono: bool = False):
    try:
        return ImageFont.truetype(MONO if mono else FONTS.format("Bold" if bold else "Regular"), size)
    except OSError:
        return ImageFont.load_default()


LIGHT = (((250, 250, 252), (34, 36, 44), (226, 230, 238)), ((253, 249, 242), (54, 44, 34), (238, 228, 212)), ((244, 249, 246), (26, 48, 40), (212, 230, 220)))
DARK = (((24, 26, 31), (220, 222, 228), (46, 50, 60)), ((18, 26, 34), (206, 220, 232), (34, 48, 62)), ((32, 24, 30), (236, 222, 230), (58, 42, 54)))
ACCENTS = ((214, 74, 64), (48, 124, 214), (36, 158, 110), (226, 156, 40), (134, 92, 206), (20, 160, 176))


def picture(r: random.Random, w: int, h: int, look: str | None = None) -> Image.Image:
    look = look or r.choice(("page", "page", "terminal", "chat", "chart", "photo", "photo", "table"))
    if h < 90 or w < 90:
        look = "page"
    return {"page": _page, "terminal": _terminal, "chat": _chat, "chart": _chart, "photo": _photo, "table": _table}[look](r, w, h)


def _page(r, w, h):
    bg, ink, soft = r.choice(LIGHT + DARK)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    accent = r.choice(ACCENTS)
    pad = max(6, min(36, w // 18))
    if h < 90:
        size = max(9, min(24, int(h * 0.5)))
        f, x = _font(size), pad
        while x < w - pad:
            word = r.choice(WORDS)
            d.text((x, (h - size * 1.35) / 2), word, font=f, fill=accent if r.random() < 0.12 else ink)
            x += d.textlength(word + " ", font=f)
        return im
    big, small = _font(max(14, min(38, w // 22)), bold=True), _font(max(10, min(19, w // 46 + 5)))
    bar = max(18, big.size + 14)
    d.rectangle((0, 0, w, bar), fill=soft)
    d.ellipse((pad, bar * 0.3, pad + bar * 0.4, bar * 0.7), fill=accent)
    d.text((pad + bar * 0.6, (bar - big.size * 1.3) / 2), r.choice(("Bird watching weekly", "Nest planner", "The spoon report", "North pier")), font=big, fill=ink)
    y, step = bar + pad, int(small.size * 1.6)
    while y < h - step:
        if r.random() < 0.1 and h - y > 6 * step:
            d.rounded_rectangle((pad, y, w - pad, y + 5 * step), 10, fill=soft)
            d.rectangle((pad, y, pad + 4, y + 5 * step), fill=accent)
            d.text((pad + 18, y + step), " ".join(r.sample(WORDS, 3)).capitalize(), font=big, fill=ink)
            y += 6 * step
            continue
        x, end = pad, w - pad - (r.random() < 0.2) * r.random() * w * 0.6
        while x < end:
            word = r.choice(WORDS)
            length = d.textlength(word, font=small)
            if x + length > end:
                break
            d.text((x, y), word, font=small, fill=ink)
            x += length + small.size * 0.4
        y += step
    return im


def _terminal(r, w, h):
    bg, ink, soft = r.choice(DARK)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    f = _font(max(11, min(18, w // 60 + 6)), mono=True)
    lines = "\n".join(r.sample(list(CODE.values()), len(CODE))).splitlines()
    y, i, step = 14, r.randrange(len(lines)), int(f.size * 1.5)
    while y < h - step:
        line = lines[i % len(lines)]
        colour = r.choice(ACCENTS) if line.strip()[:1] in ("d", "f", "S", "<", ".") else ink
        d.text((16, y), line, font=f, fill=tuple(min(255, c + 60) for c in colour) if colour is not ink else ink)
        y, i = y + step, i + 1
    return im


def _chat(r, w, h):
    bg, ink, soft = r.choice(LIGHT + DARK)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    f, accent, y = _font(max(11, min(18, w // 50 + 7))), r.choice(ACCENTS), 16
    while y < h - 40:
        mine = r.random() < 0.45
        line = " ".join(r.sample(WORDS, r.randrange(2, 7)))
        length = min(w - 60, d.textlength(line, font=f) + 28)
        x = w - length - 16 if mine else 16
        d.rounded_rectangle((x, y, x + length, y + f.size * 2.1), f.size, fill=accent if mine else soft)
        d.text((x + 14, y + f.size * 0.4), line, font=f, fill=(255, 255, 255) if mine else ink)
        y += int(f.size * 2.6)
    return im


def _chart(r, w, h):
    bg, ink, soft = r.choice(LIGHT + DARK)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    f = _font(max(11, min(22, w // 40 + 4)), bold=True)
    d.text((20, 12), "Nests per month", font=f, fill=ink)
    top, bottom, n = 24 + f.size * 2, h - 24, r.randrange(6, 18)
    for i in range(4):
        y = top + (bottom - top) * i / 4
        d.line((20, y, w - 20, y), fill=soft, width=1)
    step, accent = (w - 40) / n, r.choice(ACCENTS)
    for i in range(n):
        value = (0.3 + 0.7 * r.random()) * (bottom - top)
        d.rounded_rectangle((20 + i * step + step * 0.15, bottom - value, 20 + (i + 1) * step - step * 0.15, bottom), min(6, step * 0.2), fill=accent)
    return im


def _photo(r, w, h):
    """A sky, hills and a sun: something with soft gradients in it."""
    over = 2 if w * h < 900_000 else 1                # drawn larger and reduced, so that the hills have smooth edges
    sw, sh = w * over, h * over
    big = Image.new("RGB", (sw, sh))
    d = ImageDraw.Draw(big)
    a, b = r.choice((((250, 196, 140), (90, 110, 170)), ((190, 220, 240), (60, 120, 180)), ((255, 170, 150), (70, 50, 110)), ((220, 236, 214), (90, 150, 150))))
    for y in range(sh):
        t = y / sh
        d.line((0, y, sw, y), fill=tuple(round(q + (p - q) * t) for p, q in zip(a, b)))
    s, x, y = min(sw, sh) * 0.11, r.uniform(0.2, 0.8) * sw, r.uniform(0.15, 0.45) * sh
    d.ellipse((x - s, y - s, x + s, y + s), fill=(255, 244, 214))
    for layer in range(4):
        base, phase, tone = sh * (0.5 + layer * 0.13), r.random() * 7, 1 - layer * 0.2
        points = [(i, base + sh * 0.09 * math.sin(i / sw * (5 + layer * 2) + phase) + sh * 0.03 * math.sin(i / sw * 23 + phase)) for i in range(0, sw + 6, 6)]
        d.polygon([(0, sh), *points, (sw, sh)], fill=(round(66 * tone), round(98 * tone), round(92 * tone)))
    return big.reduce(over) if over > 1 else big


def _table(r, w, h):
    bg, ink, soft = r.choice(LIGHT)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    f = _font(max(10, min(17, w // 60 + 6)))
    step, columns = int(f.size * 2), max(2, min(7, w // 130))
    for row, y in enumerate(range(0, h, step)):
        if row == 0 or row % 2 == 0:
            d.rectangle((0, y, w, y + step), fill=soft)
        for c in range(columns):
            d.text((12 + c * w / columns, y + f.size * 0.4), r.choice(WORDS) if c % 3 == 0 else str(r.randrange(10, 9900)), font=f, fill=ink)
    return im


def png(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "PNG", compress_level=1)
    return out.getvalue()
