"""The old tool as its own process, as `magpie view --hidden` runs it, inside the sandbox.

One thing differs from the real start: with MAGPIE_CONFIG set the old program takes no name on the bus (ui/app.py, `sandboxed`),
so no key could reach it. Here it gets its real name, dev.omega.Magpie, on the rig's private bus; everything behind that name is the
real way: the action `shot`, the warm windows, grim, wl-copy.
"""

import os
import sys
from pathlib import Path

from magpie.shot import output

output.IGNORE_FLAG = Path(os.environ["MAGPIE_QUIET"])           # never the real desktop's flag

from gi.repository import Gio  # noqa: E402
from magpie.ui import app  # noqa: E402


class Named(app.MagpieApp):
    def __init__(self) -> None:
        super().__init__()
        self.set_application_id(app.APP_ID)
        self.set_flags(Gio.ApplicationFlags.HANDLES_COMMAND_LINE)


sys.exit(Named().run(["magpie", "view", "--hidden"]))
