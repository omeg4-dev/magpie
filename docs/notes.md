# Magpie

A clipboard that keeps everything, and a browser for it — the copies, the
images, and the screenshot folder they mostly come from.

Super+V opens it. Escape closes it, Enter copies and closes, the arrows move,
and everything else in it is a button.

![the gallery](docs/demo.gif)

*Recorded against a planted store, not a real clipboard:
`MAGPIE_CONFIG=/path/to/config.toml` points the whole program somewhere else,
which is how you demonstrate a clipboard without showing anyone yours.*

## What it recovered

815 clipboard entries going back to 30 May 2026, out of two dead stores and a
folder of screenshots.

## Why not just the shell's clipboard

Noctalia's clipboard is an `index.json` rewritten in full on every copy. That is
why it caps out: the setting says a hundred thousand entries and the file holds
a hundred and thirteen. Magpie is SQLite, so the hundred-thousandth copy costs
exactly what the tenth did, and nothing has to be thrown away to make room.

## How it is put together

**The store** (`store.py`) — SQLite with an FTS5 index, at `/mnt/xv/magpie`.
Two ideas hold it up:

*Content addressing.* A payload is written once under the sha256 of its bytes,
so copying the same screenshot back and forth all afternoon costs one file.

*A repeat is not a new entry.* Copying the same string again moves the entry it
already had to the top and counts it. Your Noctalia history is 113 entries and
60 distinct things — one of them copied 35 times — and a list that shows that
string 35 times is a list you cannot read.

Deleting is a tombstone, so undo is always available; a purge thirty days later
is what actually drops the bytes, and a pinned entry is never purged at all.

**Files stay where they are.** `/mnt/xv/Random/Screenshots` is a real folder
that a file manager and an editor also use, so magpie indexes it in place and
never writes to it. A screenshot and the same image on the clipboard are two
different things — one is a file you can reveal, the other is a moment in a
history — so they stay two entries even though the bytes are identical.

### The clipboard and the screenshot folder are two lists

They share a store and they are never the same list. The folder holds 2,700
files and the clipboard holds what you actually copied; pouring one into the
other buries the other. So the clipboard view is the clipboard, and the
screenshot browser is a button away.

A screenshot you take *now* still lands in both, because `screenshot.sh` puts
it on the clipboard when it saves it — one entry for the copy, one for the
file, and they are genuinely different things: one is a moment in a history,
the other is a file you can reveal in a file manager.

### Getting the old history back

Before Noctalia there was cliphist, and its database is still on disk: 750
entries, in order, with **no timestamps at all** — a monotonic counter and no
clock.

They are datable anyway. Some of those entries are screenshots that were also
*saved*, and a file on disk has a date. Hashing the payloads against the
screenshot folder matched 65 of them exactly, in strictly increasing counter
order, a median of 24 minutes apart. Everything else is interpolated over the
counter between two things that really happened.

The result: 135 entries carry a measured time, 680 carry a reconstructed one
and are marked as such — `magpie recent` prints those with a `~`, and the
viewer will say so too. An entry between two anchors is right to within the gap
between them, which is usually minutes; guessing is not the same as pretending
not to have guessed.

    magpie recover      # the one-off, ~2 seconds

## The viewer

A layer-shell surface, not a window. No border, no titlebar, no place in the
window stack to argue over: it appears where it is put, takes the keyboard, and
goes away again — the same kind of thing the bar is. It makes a small noise, and
that is the whole of the ceremony.

Until v0.3.0 it was GTK, in one process with the screenshot tool. It is Qt Quick
now (`window/`), in a process of its own. The old one is still in `ui/`, behind
`window = "gtk"`.

**It is already running when you press the key.** `magpie-window.service` builds
the window once at login and then waits, hidden. Opening it is one D-Bus call and
one draw. The four tabs are laid out ahead of time, while nobody is looking,
because the first version was only instant on paper: the frames were quick, and
the up to 135 milliseconds before the first of them were not in my benchmark.

**The surface never changes size.** It is as large as the largest tab from the
start and mostly transparent. What grows is the card drawn in it, and the region
that takes the pointer. Resizing the surface itself means asking the compositor
for permission sixty times on the way to being wider.

**Everything sits on whole pixels.** At 125 % only every fourth logical pixel is
one, so sizes and positions are multiples of four, the scroll offset is rounded
to device pixels, and a thumbnail is made at exactly the size it is shown. In the
big view one pixel of the picture is one pixel of the screen whenever it fits.

**The whole index is in memory.** All four thousand rows without their text are
eight milliseconds of SQLite. That is cheaper than being clever about pages, and it
is why the slider knows where March is. The texts are
fetched for the rows on screen.

**The colours are the wallpaper's.** Noctalia regenerates the desktop's palette
on every wallpaper change and writes it to `~/.config/hypr/noctalia.lua`;
magpie reads that and derives everything from it (`palette.py`). The window
follows a wallpaper change without being restarted. `window/look.py` then checks
what came out: a text that would fall below a contrast of 4.5 against its ground
is moved until it does not, because a wallpaper has no opinion on legibility.
The star is yellow because a star is yellow, and Delete is the theme's own error
colour.

**The caret is always in the search box.** Typing narrows the list whatever else
you were doing. That is also why every other key had to be one that does not type
anything, or, like Space, one that would type something pointless into an empty
box.

Four tabs, on the rail:

*Clipboard* — the list, newest first, with the picture on the row when the entry
is a picture, and the preview beside it.

*Cards* — the same history seen denser: text on cards as well as images, because
most of a clipboard is text and a gallery of only the pictures hides it.

*Starred* — everything you said to keep, wherever it came from. Starring is a
bookmark and not a move, so the entry also stays exactly where it was, and a
starred entry is never purged.

*Screenshots* — the folder, as one wall. Rows are filled to the edge with
pictures in their own proportions. It used to be a row of years with a row of
months under it, because loading 2,700 thumbnails at once brought the whole thing
down. Now it loads the ones you can see.

An image can be popped out into a chromeless floating window that resizes like
any other and closes on Escape; the list gets out of the way when it does,
because a layer surface holds the keyboard exclusively.

### When the graphics card leaves

A driver that is reloaded, or a game that takes all the memory there is, ends the
context the window draws with, and Qt has nothing to say about it except on
stderr. So magpie reads its own stderr. If the context is gone, or if a window
was shown and nothing was drawn, the process replaces itself with one that draws
in software and opens the same tab, search and entry again: about a second. Half
an hour later, hidden, it tries the card once more.

### Two traps

No Python may run on the render thread. A slot connected directly to
`frameSwapped` waits for the interpreter lock, the main thread holds it while
waiting for the render thread, and both are very polite about it for ever.
Showing and hiding go through queued signals for the same reason.

`BorderImage` drew the corners of the shadow and left out the sides, on the
graphics card only. Now it is eight ordinary images. The test desktop used to be
black, and a missing shadow on black looks exactly like a shadow, so there is a
coloured one now and a check that goes all the way round.

### Keys

```
Super + V           the clipboard
Super + Shift + V   straight into the screenshots
Escape              close; from the big view, back
Enter               copy and close
click               select — looking is not choosing; Enter copies
click beside it     close
Tab, Shift + Tab    next tab, previous tab
Up / Down           move; Left / Right too, in the galleries and the big view
Page Up / Down      a screenful
Ctrl + Home / End   newest, oldest
Space               enlarge and back, while the search box is empty
Ctrl + S            star
Ctrl + O            open the link, the file or the picture
Ctrl + Shift + C    copy the path
Delete              delete, when the caret is at the end; Ctrl + Z brings it back
anything else       goes into the search box
```

Escape and Enter do their work when they are **released**, not when they are
pressed. Closing on the press hands the keyboard back to the window underneath
before the key is let go, and that window gets the release — which is how
pressing Escape to dismiss the clipboard also dismissed the dialog behind it,
and how Enter left a newline in the editor.

Dragging a picture out works by the window turning transparent and letting the
pointer through as soon as you leave it, since you cannot drop something on a
program that is covered. One case does nothing: an X11 program that had the focus
when the clipboard was opened. Hyprland does not tell it about the drag.

### The sounds

Two, generated by `tools/make_sounds.py` and committed as `assets/*.wav`.
Opening makes a **click** — seven milliseconds of noise under a steep decay,
the sound of a switch rather than of a notification, because it happens every
single time a window appears and has to be the kind of sound you stop hearing.
Copying makes **one short note**, because that is the thing you actually asked
for and the only confirmation you get.

Both are spawned detached: a window that waits eighty milliseconds for a
speaker is worse than a silent one. A machine with no `pw-play`, `paplay` or
`aplay` gets silence rather than an error.

## Reading the screenshots

A screenshot is a document you cannot search, which is the whole problem with a
folder of three thousand of them. `ocr.py` turns each one into words the FTS
index holds, so *"that receipt from the electricity people"* is a search rather
than an afternoon of scrolling.

It is deliberately extravagant. A screenshot is read once and searched for
years, so it is prepared several ways and read several ways and the wordiest
answer wins — six runs of tesseract for one picture, about a second each:

*Flattened first, always.* A screenshot is RGBA, and inverting a transparent
pixel turns the entire picture into one flat colour that reads as nothing at
all. That one cost an afternoon.

*As it is, and enlarged.* Tesseract 5 is often better on the plain picture than
on any amount of help, and often much worse; there is nothing in the bytes that
says which. The enlarged variant is doubled, sharpened and contrast-stretched,
and inverted first when the picture is dark — which nearly all of this
desktop's screenshots are. Small pictures get a tripled variant as well,
because their text is below what tesseract can resolve at all.

*Two page-segmentation modes.* A terminal and a web page want different ones,
and 3 regularly breaks a terminal into columns where 6 reads it straight.

Then the answer is cleaned: OCR on a photograph produces pages of speckle, and
every line of it is a false match the next time you search for something.

The time it was read is recorded even when nothing was found, so the backlog
does not come back to the same wordless screenshot every hour.

    magpie ocr [n]      read the pictures nobody has read yet, newest first

`magpie-ocr.timer` runs it at idle priority for both CPU and disk, several
pictures at a time with one thread each — tesseract parallelises one picture
badly and several pictures perfectly. The 2,723 already on disk take about
forty minutes of a machine you are still using.

**Capture** (`capture.py`) — driven by `wl-paste`, one watcher per type,
because wl-paste negotiates a single type per invocation and hands the content
over on stdin with no mime attached. The type is read back off the bytes.

The one thing it deliberately drops is a selection wl-paste marks *sensitive*.
Password managers set that flag precisely so a clipboard history does not keep
the password.

## Running it

```sh
cp systemd/* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now magpie-watch@text magpie-watch@image magpie-sync.timer
systemctl --user enable --now magpie-window magpie-view
systemctl --user enable --now magpie-ocr.timer
```

`magpie-window` is the clipboard, `magpie-view` the screenshot tool.
`magpie-watch@text` and `@image` are the two watchers; the timer indexes new
screenshots and purges the bin, hourly. The two windows hang on
`graphical-session.target`. The watchers are bound to `default.target`, so that
they also run where Hyprland is started outside systemd and never activates the
other one: the user manager has `WAYLAND_DISPLAY`, which is all `wl-paste` needs.

Put `magpie` on `PATH`; it runs straight from the source tree:

```sh
cat > ~/.local/bin/magpie <<'SH'
#!/bin/sh
PROJECT="${MAGPIE_HOME:-$HOME/Projects/magpie}"
export PYTHONPATH="$PROJECT/src${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m magpie "$@"
SH
chmod +x ~/.local/bin/magpie
```

### From the command line

```
magpie sync             import Noctalia's history and index new screenshots
magpie ocr [n]          read the words off pictures nobody has read yet
magpie recover          one-off: recover the cliphist run that came before
magpie recent [n]       what is at the top of the clipboard
magpie search <query>   find clipboard entries by their words
magpie shots [query]    the screenshot browser — searches what is *in* them too
magpie stats            what the store holds
magpie purge            really drop what was deleted long ago
magpie view [--mode clipboard|grid|starred|screenshots] [--hidden]
magpie doctor           do both processes answer
```

The search box and the command line both go through the same query path
(`search.py`). Every word you type is quoted on its own and matched by its
beginning, in any order; what you put in quotes stays together. Nothing is ever
read as FTS5 syntax, because a clipboard is mostly URLs, paths and command lines,
and those are full of it.

### Configuring

`~/.config/magpie/config.toml`, all optional:

```toml
store = "/mnt/xv/magpie"
screenshots = "/mnt/xv/Random/Screenshots"
purge_days = 30
window = "qml"          # or "gtk", the old one; restart both services after
```

A missing or broken file is never fatal. This is the clipboard: a viewer that
refuses to open over a typo in a TOML file is worse than one that opens on the
defaults.

## Working on it

```sh
python3 -m pytest -q
```
