"""The command line.

Mostly plumbing for things that are not the viewer: the two wl-paste watchers
call `magpie store`, a systemd timer (or the viewer itself) calls `magpie sync`,
and the rest is there so the store can be looked at without a compositor.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .capture import capture
from .config import Config, load
from .importers import (import_cliphist, import_noctalia, import_screenshots,
                        read_cliphist)
from .store import Store

__all__ = ["main"]

USAGE = """\
magpie — the clipboard, remembered

  magpie view [--mode M]  open the window (Super+V); M is clipboard|grid|screenshots|starred
  magpie shot [MODE]      take a screenshot; MODE is region (default), monitor or all
  magpie store            take stdin as a clipboard entry (for wl-paste --watch)
  magpie doctor           is the resident window alive? restart it if not (run by a timer)
  magpie sync             import Noctalia's history and index new screenshots
  magpie ocr [n]          read the words off pictures nobody has read yet
  magpie ocr-one <id>     read one picture now (spawned when you copy one)
  magpie recover          one-off: recover the cliphist run that came before
  magpie recent [n]       what is at the top of the clipboard
  magpie search <query>   find clipboard entries by their words
  magpie shots [query]    the screenshot browser, which is not the clipboard
  magpie stats            what the store holds
  magpie purge            really drop what was deleted long ago

The watchers, which is how anything gets in here at all:

  wl-paste --type text  --watch magpie store
  wl-paste --type image --watch magpie store
"""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv.pop(0) if argv else "help"
    if command in ("help", "-h", "--help"):
        print(USAGE, end="")
        return 0

    config = load()
    handler = COMMANDS.get(command)
    if handler is None:
        print(f"magpie: no such command: {command}\n\n{USAGE}", end="", file=sys.stderr)
        return 2
    return handler(config, argv)


def _store(config: Config) -> Store:
    return Store(config.store)


def cmd_view(config: Config, argv: list[str]) -> int:
    """Open the window, or bring up the one already running."""
    from .ui.app import run

    return run(["magpie"] + argv)


def cmd_window(config: Config, argv: list[str]) -> int:
    """The process behind the window. Its service starts it; `magpie view` is what you want."""
    from .window.app import main as window

    return window(argv)


def cmd_snap(config: Config, argv: list[str]) -> int:
    """The process behind the screenshots. Its service starts it; `magpie shot` is what you want."""
    from .snap.app import main as snap

    return snap(argv)


def alive(run=None) -> bool:
    """Whether something answers on the session bus as the resident magpie."""
    import subprocess

    run = run or subprocess.run
    try:
        done = run(["gdbus", "call", "--session", "--dest", "dev.omega.Magpie",
                    "--object-path", "/dev/omega/Magpie",
                    "--method", "org.freedesktop.DBus.Peer.Ping"],
                   capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def cmd_doctor(config: Config, argv: list[str], run=None) -> int:
    """The instant Super+V and the instant Print key depend on processes that are already running.

    If one is not, say so once and start it: the next press is then fast again
    instead of being the slow cold start nobody asked for. The GTK process is
    only one of them while the config asks for one of its two halves.
    """
    import subprocess

    from .snap import client as snap
    from .window import client

    run = run or subprocess.run
    checks = []
    if client.setting(config) == "gtk" or snap.setting(config) == "gtk":
        checks.append(("Magpie", "magpie-view", alive))
    if client.setting(config) == "qml":
        checks.append(("Magpie's window", "magpie-window", client.answers))
    if snap.setting(config) == "qml":
        checks.append(("The screenshot tool", "magpie-shot", snap.answers))
    well = True
    for name, unit, answers in checks:
        if answers(run):
            continue
        restarted = run(["systemctl", "--user", "restart", f"{unit}.service"],
                        capture_output=True).returncode == 0
        run(["notify-send", "-a", "Magpie", "-u", "low", f"{name} was not running",
             "Restarted it." if restarted else f"Could not restart it: systemctl --user status {unit}"],
            capture_output=True)
        well = well and restarted
    return 0 if well else 1


def cmd_shot(config: Config, argv: list[str]) -> int:
    """Take a screenshot: `region` (default), `monitor` or `all`."""
    from .ui.app import run

    return run(["magpie", "shot"] + argv)


def cmd_store(config: Config, argv: list[str]) -> int:
    """Called once per clipboard change, with the content on stdin."""
    import os

    from . import ocr

    data = sys.stdin.buffer.read()
    entry = capture(_store(config), data, os.environ.get("CLIPBOARD_STATE", "data"))
    if entry is None:
        return 1
    # A picture you just copied is the one you are most likely to search for
    # next, so it is read now rather than on the hour. Detached: this process
    # is wl-paste's child and the next copy must not wait for tesseract.
    if entry.is_image and not entry.read_yet:
        ocr.read_later(entry.id)
    return 0


def cmd_sync(config: Config, argv: list[str]) -> int:
    store = _store(config)
    from_noctalia = import_noctalia(store)
    shots = import_screenshots(store, config.screenshots)
    missing = store.forget_missing_files()
    purged = store.purge(after_ms=config.purge_days * 86_400_000)
    print(f"{from_noctalia} from noctalia, {shots} screenshots, "
          f"{missing} gone from disk, {purged} purged")
    return 0


def cmd_ocr(config: Config, argv: list[str]) -> int:
    """Read the words off every picture that has not been read yet.

    Slow on purpose — see `ocr.py` — and interruptible: each picture is written
    as it is finished, so stopping this halfway loses nothing but the one it
    was on. `magpie-ocr.timer` runs it nicely in the background.
    """
    import os
    from concurrent.futures import ThreadPoolExecutor

    from . import ocr

    store = _store(config)
    waiting = store.unread_images(limit=int(argv[0]) if argv else 5_000)
    # One thread each, several at a time. Tesseract parallelises one picture
    # badly and several pictures perfectly, and the whole job is nice'd into
    # the background anyway.
    os.environ["OMP_THREAD_LIMIT"] = "1"
    workers = max(1, (os.cpu_count() or 4) // 2)

    def one(entry):
        try:
            return entry, ocr.read(store.payload(entry))
        except OSError:
            return entry, None  # the file moved; try again next time

    read = words = 0
    # Written as each one finishes, so stopping this halfway loses only the
    # picture it was on.
    with ThreadPoolExecutor(workers) as pool:
        for entry, text in pool.map(one, waiting):
            if text is None:
                continue
            store.set_ocr(entry.id, text)
            read += 1
            words += len(text.split())
    print(f"{read} pictures read, {words} words found, "
          f"{len(store.unread_images(limit=10**9))} still waiting")
    return 0


def cmd_ocr_one(config: Config, argv: list[str]) -> int:
    """Read one picture, by id — what `magpie store` spawns for a fresh copy."""
    from . import ocr

    if not argv:
        print("magpie ocr-one: which one?", file=sys.stderr)
        return 2
    store = _store(config)
    entry = store.get(int(argv[0]))
    if entry is None or not entry.is_image or entry.read_yet:
        return 1
    try:
        text = ocr.read(store.payload(entry))
    except OSError:
        return 1  # the file moved; the hourly job will find it again
    store.set_ocr(entry.id, text)
    return 0


def cmd_recover(config: Config, argv: list[str]) -> int:
    """The one-off: 750 entries that predate Noctalia, and no clock in sight.

    Slow — it decodes every entry through cliphist — and worth running once.
    Running it again is harmless; it just finds nothing new.
    """
    store = _store(config)
    entries, first_ms, last_ms = read_cliphist()
    if not entries:
        print("no cliphist database to recover from")
        return 1
    added = import_cliphist(store, entries, first_ms=first_ms, last_ms=last_ms)
    print(f"{added} recovered from cliphist ({len(entries)} read)")
    return 0


def cmd_recent(config: Config, argv: list[str]) -> int:
    limit = int(argv[0]) if argv else 20
    for entry in _store(config).recent(limit, source="clipboard"):
        _line(entry)
    return 0


def cmd_search(config: Config, argv: list[str]) -> int:
    results = _store(config).search(" ".join(argv), source="clipboard")
    for entry in results:
        _line(entry)
    return 0 if results else 1


def cmd_shots(config: Config, argv: list[str]) -> int:
    """The screenshot browser. Deliberately a different list.

    The folder holds thousands of files and the clipboard holds what you
    actually copied; pouring one into the other would bury the other.
    """
    results = _store(config).search(" ".join(argv), source="screenshot")
    for entry in results[:200]:
        _line(entry)
    return 0 if results else 1


def cmd_stats(config: Config, argv: list[str]) -> int:
    store = _store(config)
    print(f"store       {config.store}")
    print(f"entries     {store.count()}")
    for source in ("clipboard", "screenshot"):
        print(f"  {source:<10}{store.count(source=source)}")
    for kind in ("text", "image", "files", "binary"):
        print(f"  {kind:<10}{len(store.recent(limit=10**9, kind=kind))}")
    blobs = list((Path(config.store) / 'blobs').rglob("*.bin"))
    print(f"payloads    {len(blobs)}, {sum(b.stat().st_size for b in blobs) >> 20} MiB")
    return 0


def cmd_purge(config: Config, argv: list[str]) -> int:
    print(f"{_store(config).purge(after_ms=config.purge_days * 86_400_000)} purged")
    return 0


def _line(entry) -> None:
    from datetime import datetime

    mark = "*" if entry.starred else " "
    # A reconstructed time is shown with a ~, because it was worked out from
    # the entries around it rather than measured.
    when = datetime.fromtimestamp(entry.last_seen_ms / 1000).strftime("%d %b %H:%M")
    when = ("~" if entry.time_approx else " ") + when
    print(f"{entry.id:>7}{mark} {when} {entry.kind:<7} {entry.preview[:70]}")


COMMANDS = {
    "view": cmd_view,
    "window": cmd_window,
    "snap": cmd_snap,
    "shot": cmd_shot,
    "doctor": cmd_doctor,
    "store": cmd_store,
    "sync": cmd_sync,
    "ocr": cmd_ocr,
    "ocr-one": cmd_ocr_one,
    "recover": cmd_recover,
    "recent": cmd_recent,
    "search": cmd_search,
    "shots": cmd_shots,
    "stats": cmd_stats,
    "purge": cmd_purge,
}
