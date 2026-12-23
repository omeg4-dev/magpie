"""Real pointer events inside the nested Hyprland. The tool refuses any other session."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent / "input"


class Pointer:
    def __init__(self) -> None:
        out = Path(os.environ["RIG_OUT"]).parent / "watch"
        out.mkdir(exist_ok=True)
        tool, xml = out / "pointer", HERE / "virtual-pointer.xml"
        if not tool.exists() or tool.stat().st_mtime < (HERE / "pointer.c").stat().st_mtime:
            subprocess.run(["wayland-scanner", "client-header", xml, out / "pointer-client.h"], check=True)
            subprocess.run(["wayland-scanner", "private-code", xml, out / "pointer-code.c"], check=True)
            subprocess.run(["cc", "-O1", "-w", f"-I{out}", "-o", tool, HERE / "pointer.c", out / "pointer-code.c", "-lwayland-client", "-lm"], check=True)
        screens = json.loads(subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True, check=True).stdout)
        w = max(m["x"] + m["width"] / m["scale"] for m in screens)
        h = max(m["y"] + m["height"] / m["scale"] for m in screens)
        env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
        self.p = subprocess.Popen([tool, str(round(w)), str(round(h))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)

    def send(self, *lines: str) -> None:
        """Start these and return at once; `wait` for as many answers."""
        self.p.stdin.write("".join(x + "\n" for x in lines))
        self.p.stdin.flush()

    def wait(self, count: int) -> None:
        for _ in range(count):
            self.p.stdout.readline()
