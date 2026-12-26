"""Asking for a screenshot from outside the process that takes it, without Qt.

The key itself does not come this way: Hyprland tells the process directly. This is what `magpie shot` does, and what is left
when that process is not there: start it, ask again, and if that fails too, let the old tool take the picture.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from ..config import load
from ..window.client import clean, command

__all__ = ["setting", "shoot", "answers", "ask", "bus_name", "NAME", "PATH", "UNIT", "MODES"]

NAME, PATH, UNIT = "dev.omega.MagpieShot", "/dev/omega/MagpieShot", "magpie-shot.service"
KINDS = ("qml", "gtk")
MODES = ("region", "monitor", "all")


def setting(config=None) -> str:
    """Which tool takes the pictures: "qml", or "gtk" for the old one. Anything else means the new one."""
    said = os.environ.get("MAGPIE_SHOT") or getattr(config or load(), "shot", "qml")
    return said if said in KINDS else "qml"


def bus_name() -> str | None:
    """In a sandbox there is no name, or a real key press would end up there. Tests give it one of its own."""
    return os.environ.get("MAGPIE_SHOT_BUS") if os.environ.get("MAGPIE_CONFIG") else NAME


def _call(method: str, *args: str, run=subprocess.run, timeout: float = 3) -> bool:
    name = bus_name()
    if name is None:
        return False
    try:
        done = run(["gdbus", "call", "--session", "--dest", name, "--object-path", PATH, "--method", method, *args], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def ask(mode: str, press: str = "", run=subprocess.run) -> bool:
    return _call(f"{NAME}.Shoot", mode, press, run=run)


def answers(run=subprocess.run) -> bool:
    return _call("org.freedesktop.DBus.Peer.Ping", run=run, timeout=5)


def shoot(mode: str, press: str = "", run=subprocess.run, spawn=subprocess.Popen, wait: float = 4) -> bool:
    """Take it; if nobody answers, start the service; if there is none, start the process."""
    if ask(mode, press, run):
        return True
    for start in (lambda: run(["systemctl", "--user", "start", UNIT], capture_output=True, timeout=5).returncode == 0,
                  lambda: spawn(command("snap"), env=clean(), start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL) is not None):
        try:
            if not start():
                continue
        except (OSError, subprocess.SubprocessError):
            continue
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if ask(mode, press, run):
                return True
            time.sleep(0.05)
    return False


def shot(argv: list[str]) -> int | None:
    """`magpie shot [mode] [press]`. None means: this one belongs to the old tool."""
    if setting() != "qml" or (os.environ.get("MAGPIE_CONFIG") and not os.environ.get("MAGPIE_SHOT_BUS")):
        return None
    mode = argv[0] if argv and argv[0].partition(":")[0] in MODES else "region"
    if shoot(mode, argv[1] if len(argv) > 1 else ""):
        return 0
    print("magpie: the screenshot tool does not start (journalctl --user -u magpie-shot), using the old one", file=sys.stderr)
    return None
