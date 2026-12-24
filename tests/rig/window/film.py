"""Records docs/demo.gif on the invented showroom store, inside the nested Hyprland:

    python3 tests/rig/window/showroom.py DIR       and a DIR/magpie.toml that points there
    MAGPIE_PLANTED=DIR tests/rig/window/run.sh film.py OUT.gif
"""

import os
import subprocess
import sys

from desk import OUT, ground, keys, run, say


def script(w):
    subprocess.run(["hyprctl", "eval", "hl.config({ cursor = { invisible = true } })"], capture_output=True, check=True)
    ground(w)
    yield 0.6
    w.open("clipboard")                             # once to see where it lies
    yield 0.5
    x, y = w.win.property("leftGap") + 36 - 24, w.win.property("topGap") + 36 - 24
    box = f"{x},{y} {w.ui._large[0] + 48}x{w.ui._large[1] + 48}"
    w.close()
    yield 1.5
    film = subprocess.Popen(["wf-recorder", "-y", "-o", "R1", "-g", box, "-r", "60", "-c", "libx264rgb", "-p", "crf=6", "-p", "preset=ultrafast", "-f", f"{OUT}/window.mkv"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    yield 1.0
    w.open("clipboard")
    yield 1.0
    for _ in range(4):
        keys(w, "Down")
        yield 0.55
    for letter in "SILVER":
        keys(w, letter)
        yield 0.09
    yield 1.1
    for _ in range(6):
        keys(w, "Backspace")
    yield 0.4
    keys(w, "Tab")
    yield 1.3
    keys(w, "Tab", "Tab")
    yield 1.1
    sheet, panel = w.panel.property("sheet"), w.panel
    panel.setProperty("pulling", True)
    yield 0.3
    last = sheet.property("last")
    for n in range(75):                             # the slider, pulled down the years and back up
        k = n / 37 if n < 38 else (74 - n) / 37
        panel.setProperty("scrolled", last * 0.55 * k * k * (3 - 2 * k))
        yield 0.028
    panel.setProperty("pulling", False)
    yield 0.4
    keys(w, "Right")
    yield 0.35
    keys(w, "Space")
    yield 1.2
    keys(w, "Right")
    yield 1.0
    keys(w, "Escape")
    yield 0.8
    w.close()
    yield 0.5
    film.terminate()
    film.wait()
    say(box=box)
    # Full quality: below it gifski saves bytes by leaving traces of the last view on the dark ground.
    work = f"{OUT}/film"
    os.makedirs(work, exist_ok=True)
    for old in os.listdir(work):
        os.unlink(f"{work}/{old}")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", "0.9", "-i", f"{OUT}/window.mkv", "-vf", "fps=16,scale=900:-2:flags=lanczos", f"{work}/%04d.png"], check=True)
    subprocess.run(["gifski", "-q", "--fps", "16", "--quality", "100", "-W", "900", "-o", sys.argv[1], *sorted(f"{work}/{f}" for f in os.listdir(work))], check=True)


run(script)
