#!/usr/bin/env python3
"""The window under real keys and a real pointer. usage: run.py [SCALE]"""
import sys
import time

from desk import Desk


def main(scale: float) -> int:
    with Desk(scale, second=1.0 if scale != 1.0 else 1.25) as d:
        def is_(**want):
            return lambda: {k: v for k, v in d.ui().items() if k in want}

        def soon(what, **want):
            return d.soon(what, is_(**want), want)

        d.open()
        soon("opens on the clipboard, newest selected", open=True, mode="clipboard", at=0)
        d.check("the opening has its sound", [r[1][-1].rsplit("/", 1)[-1] for r in d.calls("pw-play")][:1] != [])
        d.keys("s", "i", "l", "v", "e", "r")
        soon("what is typed lands in the search", query="silver")
        d.check("and not in the window behind it", d.editor()["text"], "")
        d.keys(*["Backspace"] * 6)
        soon("an empty box shows everything", query="", total=32)

        for name in ("grid", "starred", "screenshots", "clipboard"):
            d.keys("Tab")
            soon(f"Tab: {name}", mode=name)
        d.keys("Shift+Tab")
        soon("Shift+Tab goes back", mode="screenshots", size=1)
        d.keys("Shift+Tab", "Shift+Tab", "Shift+Tab")
        soon("and the card shrinks again", mode="clipboard", size=0)
        d.keys("Down", "Down", "Down", "Up")
        soon("arrows move the selection", at=2)
        d.keys("PgDn")
        d.check("PgDn moves further", d.ui()["at"] > 6)
        d.keys("PgUp")
        soon("PgUp comes back", at=2)
        d.keys("Space")
        soon("Space enlarges the picture", big=True, size=1)
        d.keys("Esc")
        soon("Escape comes back to the list", big=False, open=True, size=0)

        first = d.ui()["id"]
        d.keys("Ctrl+s")
        soon("Ctrl+S stars it", id=first, starred=True)
        d.keys("Ctrl+s")
        soon("and once more takes the star away", id=first, starred=False)
        d.keys("Del")
        soon("Del deletes it", total=31, toast="Deleted")
        d.keys("Ctrl+z")
        soon("Ctrl+Z brings it back", total=32, id=first, toast="")
        d.keys("Del")
        soon("deleted again", total=31)
        d.click_on("Undo")
        soon("Undo with the pointer", total=32, id=first)

        d.say("d 1", "s 200")
        d.check("Escape held down does nothing yet", d.ui()["open"])
        d.say("u 1", "s 30")
        soon("and closes when it is let go", open=False, up=False)
        d.soon("the window behind has the keyboard again", lambda: d.editor()["active"])
        d.keys("s")
        d.soon("and gets what is typed", lambda: d.editor()["text"], "s")

        d.open()
        d.keys("Down")
        d.say("d 28", "s 200")
        d.check("Enter held down copies nothing yet", d.calls("wl-copy"), [])
        d.say("u 28", "s 30")
        soon("Enter copies and closes", open=False)
        d.soon("the right text", lambda: [r[3] for r in d.calls("wl-copy")], ["https://birdwatch.example/sightings/2026/corvids?ref=balcony"])
        d.check("nothing is typed into the window behind", d.editor()["text"], "s")
        d.open()
        d.keys("Down", "Ctrl+o")
        d.soon("Ctrl+O opens the link", lambda: [r[1] for r in d.calls("xdg-open")], [["https://birdwatch.example/sightings/2026/corvids?ref=balcony"]])

        d.open("screenshots")
        soon("opens straight on the screenshots", mode="screenshots", size=1)
        d.keys("Ctrl+Shift+c")
        d.soon("Ctrl+Shift+C copies the path", lambda: d.calls("wl-copy")[-1][3].endswith(".png"))
        d.open("screenshots")
        d.click(d.ask("tile(w, 1)"))
        soon("a click on a screenshot shows it large", big=True, at=1)
        d.keys("Right", "Right")
        soon("the arrow keys go through them", big=True, at=3)
        d.click_on("The one before")
        soon("and so do the arrows on the screen", at=2)
        d.click_on("Back")
        soon("Back shows the wall", big=False, open=True)
        head = d.ask("w.ui.lay.heads[0].count")
        d.click_on(d.ask("__import__('time').strftime('%B %Y', time.localtime(w.ui.shelf.items[0].last_seen_ms / 1000))"))
        soon("a click on a month shows only that month", total=head)
        d.click_on("Show all months")
        soon("and once more brings all of them back", total=260)
        d.click(d.ask("tile(w, 0)"))
        soon("large again", big=True)
        d.click_on("Copy")
        soon("the Copy button copies and closes", open=False)
        d.soon("as a picture", lambda: d.calls("wl-copy")[-1][1], ["--type", "image/png"])

        d.open()
        d.click([12, 12])
        soon("a click beside it closes it", open=False)
        d.focused = 1
        d.open()
        soon("it opens on the monitor in use", screen="Virtual-1", open=True)
        d.click(d.ask("tile(w, 3)"))
        soon("where a click finds the right row", at=3)
        d.check("with that monitor's scale", d.ask("w.win.devicePixelRatio()"), d.scales[1])
        d.click([12, 12])
        soon("a click on the other monitor closes it too", open=False)
        d.focused = 0

        d.open()
        before = d.ui()["theme"]
        (d.tmp / "colours/noctalia.lua").write_text(PALETTE)
        d.soon("a new wallpaper changes its colours while it is open", lambda: d.ui()["theme"] not in (before, None))
        d.close_it()
        d.animations = False
        d.open()
        soon("no movement when the desktop has none", motion=False)
        d.keys("Tab")
        d.check("the card is large at once", d.ui()["size"], 1)
        d.close_it()
        d.animations = True

        d.open("screenshots")
        d.click(d.ask("tile(w, 0)"))
        time.sleep(0.4)
        d.click_on("Open in its own window")
        soon("a picture in its own window, and the clipboard closes", pops=1, open=False)
        time.sleep(0.4)
        d.keys("Esc")
        soon("Escape closes that window", pops=0)

        d.open("screenshots")
        size = d.ask("w.ui.sizes.get(w.ui.shelf.items[1].sha256)")
        x, y = d.ask("tile(w, 1)")
        d.say(f"m {x} {y}", "s 60", "p", "s 60", *[f"m {x - 6 * n} {y}" for n in range(1, 6)], "s 60")
        d.say(*[step for n in range(1, 21) for step in (f"m {x - (x - 8) * n / 20} {y + 5 * n}", "s 16")], "s 200")
        soon("pulled out, the window makes room", open=False)
        d.say("r", "s 200")
        d.soon("and the picture arrives", lambda: (d.editor()["drop"] or {}).get("size"), size)
        d.check("as a file too", (d.editor()["drop"] or {}).get("file"))
        d.open()
        soon("afterwards it opens as always", open=True, mode="clipboard")
        d.close_it()
        return d.done()


PALETTE = "local primary = \"rgb(7a5068)\"\nlocal surface = \"rgb(faf8f9)\"\nlocal surface_lowest = \"rgb(ffffff)\"\n"

if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 1.0))
