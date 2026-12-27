"""The new tool made slow or wrong on purpose, to show that the measuring scripts can say FAIL.

    RIG_SLOW=grab:100,clip:300  tests/rig/shot/run.sh clock.py new 2

grab: the screen is read later. tools: the editor opens later after letting go. enter: the surfaces hear of Enter later.
clip: the clipboard gets the picture later. flush: every frame of a drag costs more. tint: one pixel of the saved file is wrong.
Numbers are milliseconds (tint takes none). The sleeps are on the thread that draws, except clip.
"""

from __future__ import annotations

import os
import sys
import time


def apply() -> None:
    if "sheet" in os.environ.get("RIG_SLOW", ""):             # an experiment, not a slowing: the arrow sheet made once, full size
        from magpie.snap import marks

        reset = marks.Painter.reset

        def presized(self, renderer):
            reset(self, renderer)
            self._sheet = self._image(2560, 1440)

        marks.Painter.reset = presized
    wanted = dict((part.partition(":")[0], float(part.partition(":")[2] or 0) / 1000) for part in os.environ.get("RIG_SLOW", "").split(",") if part)
    if not wanted:
        return
    from magpie.snap import board, capture, conductor, finish

    def later(owner, name, seconds):
        real = getattr(owner, name)

        def slow(*args, **kwargs):
            time.sleep(seconds)
            return real(*args, **kwargs)

        setattr(owner, name, slow)

    if "grab" in wanted:
        source = capture.source
        def made():
            s = source()
            later(s, "grab", wanted["grab"])
            return s
        capture.source = made
    if "tools" in wanted:
        later(conductor.Conductor, "_chosen", wanted["tools"])
    if "enter" in wanted:
        later(conductor.Conductor, "save", wanted["enter"])
    if "flush" in wanted:
        later(board.Board, "flush", wanted["flush"])
    if "clip" in wanted:
        later(finish, "deliver", wanted["clip"])
    if "tint" in wanted:
        real = finish.deliver

        def tinted(job, surface, *args, **kwargs):
            import cairo

            ctx = cairo.Context(surface)
            ctx.set_source_rgb(1, 0, 1)
            ctx.rectangle(surface.get_width() // 2, surface.get_height() // 2, 2, 2)
            ctx.fill()
            surface.flush()
            return real(job, surface, *args, **kwargs)

        finish.deliver = tinted


if __name__ == "__main__":
    from magpie.snap import app as program  # first: it sets Qt's environment

    apply()
    sys.exit(program.main(sys.argv[1:]))
