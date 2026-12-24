"""Scrolls through everything, closes, and then watches itself do nothing: idle.py [SECONDS]"""

import os
import sys

from desk import keys, run, say
from measure import cpu, memory


def script(w):
    before = memory(os.getpid())
    for mode in ("clipboard", "grid", "starred", "screenshots"):
        w.open(mode)
        yield 0.4
        sheet = w.panel.property("sheet")
        while sheet.property("contentY") < sheet.property("last") - 1:
            sheet.setProperty("contentY", min(sheet.property("last"), sheet.property("contentY") + sheet.height() * 0.8))
            yield 0.012
        keys(w, "Control+Home")
        yield 0.2
        w.close()
        yield 0.2
    yield 5
    after, seconds, began, frames = memory(os.getpid()), float(sys.argv[1]) if len(sys.argv) > 1 else 60, cpu(os.getpid()), w.frames
    yield seconds
    disk = sum(f.stat().st_size for f in w.ui.pictures.root.rglob("*") if f.is_file())
    say(warm=before, after_everything=after, hidden_seconds=seconds, cpu_seconds=round(cpu(os.getpid()) - began, 3), frames=w.frames - frames, cache_mb=round(disk / 1e6, 1))


run(script)
