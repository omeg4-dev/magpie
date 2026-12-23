"""Opening the window from outside it, without Qt: `magpie view`, and what the other process does with its `view` action.

The fast way is one message to a process that is already there. Everything after that is what to do when it is not.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from ..config import load

__all__ = ["setting", "show", "open_window", "answers", "command", "clean", "NAME", "PATH", "UNIT"]

NAME, PATH, UNIT = "dev.omega.MagpieWindow", "/dev/omega/MagpieWindow", "magpie-window.service"
KINDS = ("qml", "gtk")


def setting(config=None) -> str:
    """Which window there is: "qml", or "gtk" for the old one. Anything else means the new one."""
    said = os.environ.get("MAGPIE_WINDOW") or getattr(config or load(), "window", "qml")
    return said if said in KINDS else "qml"


def bus_name() -> str | None:
    """A sandboxed window has no name, or Super+V would find it. Tests give it one of its own."""
    return os.environ.get("MAGPIE_BUS") if os.environ.get("MAGPIE_CONFIG") else NAME


def clean(env=None) -> dict[str, str]:
    """The GTK side runs with a layer-shell library loaded in front of everything. Nothing else should."""
    return {k: v for k, v in (os.environ if env is None else env).items() if k not in ("LD_PRELOAD", "MAGPIE_PRELOADED")}


def command(*args: str) -> list[str]:
    return [sys.executable, "-m", "magpie", *args]


def _call(method: str, *args: str, run=subprocess.run, timeout: float = 3) -> bool:
    name = bus_name()
    if name is None:
        return False
    try:
        done = run(["gdbus", "call", "--session", "--dest", name, "--object-path", PATH, "--method", method, *args], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def show(mode: str, run=subprocess.run) -> bool:
    return _call(f"{NAME}.View", mode, run=run)


def answers(run=subprocess.run) -> bool:
    return _call("org.freedesktop.DBus.Peer.Ping", run=run, timeout=5)


def open_window(mode: str, run=subprocess.run, spawn=subprocess.Popen, wait: float = 4) -> bool:
    """Show it; if nobody answers, start the service; if there is none, start the process."""
    if show(mode, run):
        return True
    for start in (lambda: run(["systemctl", "--user", "start", UNIT], capture_output=True, timeout=5).returncode == 0,
                  lambda: spawn(command("window"), env=clean(), start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL) is not None):
        try:
            if not start():
                continue
        except (OSError, subprocess.SubprocessError):
            continue
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if show(mode, run):
                return True
            time.sleep(0.05)
    return False


def view(argv: list[str]) -> int | None:
    """`magpie view [--mode M]`. None means: this one belongs to the old window."""
    from .shelf import MODES

    if "--hidden" in argv or setting() != "qml":
        return None
    at = argv.index("--mode") + 1 if "--mode" in argv else len(argv)
    mode = argv[at] if at < len(argv) and argv[at] in MODES else "clipboard"
    if os.environ.get("MAGPIE_CONFIG") and not os.environ.get("MAGPIE_BUS"):
        os.execve(sys.executable, command("window", "--once", mode), clean())
    if open_window(mode):
        return 0
    print("magpie: the window does not start (journalctl --user -u magpie-window), opening the old one", file=sys.stderr)
    os.environ["MAGPIE_WINDOW"] = "gtk"
    return None
