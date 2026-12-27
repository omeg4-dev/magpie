"""One screenshot on film, every frame the compositor draws, each with its time, so that the movement can be judged frame by frame.

    tests/rig/shot/run.sh film.py [new|old] [--video] [segment…]

Segments: open hover select draw save cancel. Frames: <rig>/out/film/<kind>/<segment>/<n>_<ms>.jpg (R1 at half size, pointer included),
contact sheets <rig>/out/film/<kind>-<segment>-<page>.jpg. ms count from the event that starts the movement. --video also writes
<kind>.mp4 with the real timing. Only invented things are on the screen. Capturing whole frames slows the compositor, so the
times here are not the measured ones (those are clock.py's and frames.py's).
"""

from __future__ import annotations

import math
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from drive import Beat, Under, clock, press, tidy, tool_surfaces, wait
from PIL import Image, ImageDraw
from stopwatch import Eye, Hand

OUT = Path(os.environ["RIG_OUT"]) / "film"
A, B = (500, 250), (1300, 600)
SEGMENTS = ("open", "hover", "select", "draw", "save", "cancel")
kind = next((a for a in sys.argv[1:] if a in ("new", "old")), "new")
wanted = [a for a in sys.argv[1:] if a in SEGMENTS] or list(SEGMENTS)


def read(raw: Path):
    """What the eye dumped: (ms of the frame, picture)."""
    with open(raw, "rb") as f:
        while head := f.read(16):
            at, w, h = struct.unpack("<dII", head)
            data = f.read(w * h * 4)
            if len(data) < w * h * 4:
                return
            yield at, Image.frombytes("RGB", (w, h), data, "raw", "BGRX")


def sheets(name: str, frames: list[tuple[float, Path]]) -> list[Path]:
    made = []
    for page, start in enumerate(range(0, len(frames), 20)):
        part = frames[start:start + 20]
        sheet = Image.new("RGB", (4 * 644, 5 * 378), (120, 30, 30))
        d = ImageDraw.Draw(sheet)
        for n, (ms, path) in enumerate(part):
            x, y = (n % 4) * 644, (n // 4) * 378
            with Image.open(path) as im:
                sheet.paste(im.resize((640, 360), Image.LANCZOS), (x + 2, y + 16))
            d.rectangle((x, y, x + 643, y + 15), fill=(0, 0, 0))
            d.text((x + 6, y + 2), f"#{start + n}   {ms:+.1f} ms", fill=(255, 255, 255))
        out = OUT / f"{name}-{page}.jpg"
        sheet.crop((0, 0, sheet.width, ((len(part) + 3) // 4) * 378)).save(out, quality=88)
        made.append(out)
    return made


def record(segment: str, seconds: float, action) -> list[tuple[float, Path]]:
    """Film R1 while `action` runs; it returns the time of the event that starts the movement."""
    folder = OUT / kind / segment
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    raw = OUT / f"{segment}.raw"
    eye = Eye("R1", (0, 0, 2048, 1152), seconds + 3, dump=(raw, 2))
    time.sleep(0.05)
    t0 = action()
    time.sleep(seconds)
    eye.stop()
    kept = []
    for at, image in read(raw):
        if at < t0 - 30:
            continue
        path = folder / f"{len(kept):04d}_{at - t0:+08.1f}.jpg"
        image.save(path, quality=90)
        kept.append((at - t0, path))
    raw.unlink()
    for old in OUT.glob(f"{kind}-{segment}-*.jpg"):
        old.unlink()
    made = sheets(f"{kind}-{segment}", kept)
    moving = [ms for ms, _ in kept if ms >= 0]
    gaps = [b - a for a, b in zip(moving, moving[1:])]
    print(f"{segment}: {len(kept)} frames, {sorted(gaps)[len(gaps) // 2]:.1f} ms apart (median), longest {max(gaps):.1f}; sheets {made[0].parent}/{kind}-{segment}-*.jpg"
          if gaps else f"{segment}: SKIP, {len(kept)} frames: nothing moved", flush=True)
    return kept


def main() -> int:
    tidy()
    OUT.mkdir(parents=True, exist_ok=True)
    under, hand = Under(kind), None
    under.start().bind()
    hand = Hand()
    everything: list[tuple[float, Path]] = []

    def first(commands, what) -> float:
        return next(s.at for s in hand.do(*commands) if s.what == what)

    def opened() -> None:
        if not tool_surfaces():
            press(hand, "region")
            assert wait(tool_surfaces, 4), "the key opens nothing"
            time.sleep(0.6)

    def segment_open() -> float:
        return press(hand, "region")

    def segment_hover() -> float:
        opened()
        t0 = clock()
        hand.do(*Hand.path((900, 500), (300, 880), 250, ease=True), "s 180", *Hand.path((300, 880), (1650, 700), 300, ease=True))
        return t0

    def segment_select() -> float:
        opened()
        hand.do(Hand.move(*A), "s 200")
        sent = hand.do("d", *Hand.path(A, B, 450, ease=True), "s 120", "u")
        return sent[0].at

    def segment_draw() -> float:
        hand.do(Hand.tap("a"), "s 60", Hand.move(1150, 540), "s 150")
        points = [(1150 - 480 * i / 40, 540 - 200 * i / 40 - 80 * math.sin(math.pi * i / 40)) for i in range(41)]
        sent = hand.do("d", *[c for p in points[1:] for c in ("s 12", Hand.move(*p))], "s 100", "u")
        return sent[0].at

    def segment_save() -> float:
        return first((Hand.down("Return"), "s 40", Hand.up("Return")), Hand.up("Return"))

    def segment_cancel() -> float:
        under.close(hand)
        time.sleep(0.5)
        opened()
        return first((Hand.down("Esc"), "s 40", Hand.up("Esc")), Hand.up("Esc"))

    parts = {"open": segment_open, "hover": segment_hover, "select": segment_select, "draw": segment_draw, "save": segment_save, "cancel": segment_cancel}
    lengths = {"open": 0.45, "hover": 0.3, "select": 0.6, "draw": 0.3, "save": 0.8, "cancel": 0.35}
    try:
        hand.do(Hand.move(900, 500), "s 200")
        for segment in SEGMENTS:
            if segment not in wanted:
                continue
            try:
                if segment in ("draw", "save") and not tool_surfaces():
                    under.close(hand)
                    opened()
                    hand.do(Hand.move(*A), "s 80", "d", *Hand.path(A, B, 200), "u", "s 600")
                everything += record(segment, lengths[segment], parts[segment])
            except Exception as error:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                print(f"{segment}: SKIP, {error}", flush=True)
                under.close(hand)
        under.close(hand)
    finally:
        under.stop()
        hand.stop()
        tidy()
    if "--video" in sys.argv and everything:
        video(everything)
    return 0


def video(frames: list[tuple[float, Path]]) -> None:
    listing = OUT / f"{kind}.txt"
    lines = []
    for (ms, path), (after, _) in zip(frames, frames[1:] + [(math.inf, None)]):
        lines.append(f"file '{path}'\nduration {max(0.004, min(0.5, after - ms if after > ms else 0.5)):.4f}\n")
    listing.write_text("".join(lines) + f"file '{frames[-1][1]}'\n")
    out = OUT / f"{kind}.mp4"
    done = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-vf", "fps=60,format=yuv420p", str(out)])
    print(f"video: {out}" if done.returncode == 0 else "video: SKIP, ffmpeg failed")


if __name__ == "__main__":
    sys.exit(main())
