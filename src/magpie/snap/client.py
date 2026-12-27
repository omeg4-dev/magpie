"""Asking for a screenshot from outside the process that takes it, without Qt.

The key itself does not come this way: Hyprland tells the process directly. This is what `magpie shot` does, and what is left
when that process is not there: start it, ask again, and if that fails too, let the old tool take the picture.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time

from ..config import load
from ..window.client import clean, command

__all__ = ["setting", "shoot", "answers", "ask", "bus_name", "NAME", "PATH", "UNIT", "MODES"]

NAME, PATH, UNIT = "dev.omega.MagpieShot", "/dev/omega/MagpieShot", "magpie-shot.service"
KINDS = ("qml", "gtk")
MODES = ("region", "monitor", "all")
HUNG_S = 0.5                # Shoot is answered before the picture is taken; no answer in this time means stuck
START_S = 1.4               # how long a started one has to answer before the old tool takes over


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


def ask(mode: str, press: str = "", run=subprocess.run, timeout: float = HUNG_S) -> bool:
    return _call(f"{NAME}.Shoot", mode, press, run=run, timeout=timeout)


def answers(run=subprocess.run) -> bool:
    return _call("org.freedesktop.DBus.Peer.Ping", run=run, timeout=5)


def _end_owner(run=subprocess.run, kill=os.kill) -> None:
    """The one that holds the name and does not answer: ended, so that the name is free and the queued press dies with it."""
    try:
        done = run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
                    "--method", "org.freedesktop.DBus.GetConnectionUnixProcessID", bus_name()], capture_output=True, timeout=HUNG_S)
        pid = int(re.search(rb"uint32 (\d+)", done.stdout)[1])
        if pid > 1 and pid != os.getpid():
            kill(pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, AttributeError):
        pass


def shoot(mode: str, press: str = "", run=subprocess.run, spawn=subprocess.Popen, wait: float = START_S) -> bool:
    """Take it; if nobody answers, start the service; if there is none, start the process. False within about two seconds."""
    if bus_name() is None:
        return False
    hung = []

    def timed(argv, **more):
        try:
            return run(argv, **more)
        except subprocess.TimeoutExpired:
            hung.append(True)
            raise

    if ask(mode, press, timed):
        return True
    if hung:
        _end_owner(run)
    end = time.monotonic() + wait
    child = None
    try:
        verb = "restart" if hung else "start"
        started = run(["systemctl", "--user", verb, "--no-block", UNIT], capture_output=True, timeout=1).returncode == 0
    except (OSError, subprocess.SubprocessError):
        started = False
    if not started:
        try:
            child = spawn(command("snap"), env=clean(), start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return False
    while time.monotonic() < end:
        if ask(mode, press, run, timeout=max(0.1, end - time.monotonic())):
            return True
        if child is not None and getattr(child, "poll", lambda: None)() is not None:
            return False                             # it crashed on its way up: waiting longer brings nothing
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
    os.environ["MAGPIE_SHOT"] = "gtk"
    return None
