"""What both windows are measured with, so that a number means the same for the old one and the new one."""

from __future__ import annotations

from PIL import Image


def spread(ms: list[float]) -> dict:
    s = sorted(ms)
    if not s:
        return {}
    at = lambda q: s[min(len(s) - 1, int(len(s) * q))]  # noqa: E731
    return {"n": len(s), "median": round(at(0.5), 2), "p95": round(at(0.95), 2), "max": round(s[-1], 2)}


def memory(pid: int) -> dict:
    rows = dict(line.split(":") for line in open(f"/proc/{pid}/smaps_rollup").read().splitlines()[1:])
    return {k: round(int(rows[k].split()[0]) / 1024) for k in ("Rss", "Pss", "Private_Dirty")}


def cpu(pid: int) -> float:
    import os

    f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


def _detail(im: Image.Image) -> float:
    """How much the picture changes from one pixel to the next, summed up."""
    import numpy as np

    a = np.asarray(im.convert("L"), dtype=float)
    return float(abs(a[:, 1:] - a[:, :-1]).mean() + abs(a[1:] - a[:-1]).mean())


def sharpness(shot: str, box, source: str, cover: bool, inset: int = 8) -> float | None:
    """The detail on the screen in `box` (device pixels) over the detail of the best reduction of `source` to it."""
    x, y, w, h = (round(v) for v in box)
    im = Image.open(source).convert("RGB")
    if cover:
        k = max(w / im.width, h / im.height)
        im = im.resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.Resampling.LANCZOS)
        left, top = (im.width - w) // 2, (im.height - h) // 2
        im = im.crop((left, top, left + w, top + h))
    else:
        im = im.resize((w, h), Image.Resampling.LANCZOS)
    cut = (inset, inset, w - inset, h - inset)
    best = _detail(im.crop(cut))
    if best < 2:                    # a plain area says nothing about sharpness
        return None
    return _detail(Image.open(shot).crop((x, y, x + w, y + h)).crop(cut)) / best
