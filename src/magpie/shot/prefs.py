"""The few things the screenshot tool remembers: `shot.json` in the state folder.

Several parts write to it (the emoji picker its platform, the editor its styles),
each knowing only its own key. So a write is always read, merge, replace: nobody
can wipe out what somebody else remembered.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

__all__ = ["folder", "get", "put"]

NAME = "shot.json"


def folder() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(base) / "magpie"


def _all(root: Path) -> dict:
    try:
        data = json.loads((root / NAME).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get(key: str, allowed=None, default=None, root: Path | None = None):
    """What was remembered under `key`; `default` if nothing was, or nothing that is `allowed`."""
    value = _all(root or folder()).get(key, default)
    return value if allowed is None or value in allowed else default


def put(root: Path | None = None, **values) -> None:
    """Remember these, and leave the rest as it is. Never raises: a full disk must
    not get in the way of a screenshot."""
    root = root or folder()
    data = _all(root)
    if all(key in data and data[key] == value for key, value in values.items()):
        return
    data.update(values)
    try:
        root.mkdir(parents=True, exist_ok=True)
        fresh = root / f"{NAME}.{os.getpid()}.tmp"
        fresh.write_text(json.dumps(data))
        os.replace(fresh, root / NAME)
    except OSError:
        pass
