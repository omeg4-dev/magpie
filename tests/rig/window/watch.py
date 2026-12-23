"""The outside view: builds and runs watch.c, and times an opening on the monitor itself."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOCOLS = Path("/usr/share/wayland-protocols/staging")


def build() -> Path:
    out = Path(os.environ["RIG_OUT"]).parent / "watch"
    tool = out / "watch"
    if tool.exists() and tool.stat().st_mtime > (HERE / "watch.c").stat().st_mtime:
        return tool
    out.mkdir(exist_ok=True)
    for name, xml in (("toplevel", "ext-foreign-toplevel-list/ext-foreign-toplevel-list-v1.xml"), ("copy", "ext-image-copy-capture/ext-image-copy-capture-v1.xml"), ("source", "ext-image-capture-source/ext-image-capture-source-v1.xml")):
        subprocess.run(["wayland-scanner", "client-header", PROTOCOLS / xml, out / f"{name}-client.h"], check=True)
        subprocess.run(["wayland-scanner", "private-code", PROTOCOLS / xml, out / f"{name}.c"], check=True)
    subprocess.run(["cc", "-O2", "-w", f"-I{out}", "-o", tool, HERE / "watch.c", out / "copy.c", out / "source.c", out / "toplevel.c", "-lwayland-client"], check=True)
    return tool


class Watch:
    """Frames of the monitor while the `with` block runs, as (ms, changed pixels, [colours])."""

    def __init__(self, seconds: float, box=(0, 0, 2560, 1440), points=()) -> None:
        args = [str(round(v)) for p in points for v in p]
        env = {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}
        self.p = subprocess.Popen([build(), str(seconds), *map(str, map(round, box)), *args], stdout=subprocess.PIPE, text=True, env=env)
        assert self.p.stdout.readline().startswith("ready")
        self.p.stdout.readline()                         # the first frame is what was there already
        self.begin = time.perf_counter() * 1e3

    def frames(self) -> list:
        """Waits for the end. A still screen sends no frame, so the tool may have to be stopped."""
        try:
            out, _ = self.p.communicate(timeout=0.05)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            out, _ = self.p.communicate()
        rows = [r.split() for r in out.splitlines()]
        return [(float(r[0]), int(r[1]), r[2:]) for r in rows if len(r) > 1]
