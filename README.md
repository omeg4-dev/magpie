<div align="center">

# 🐦‍⬛ magpie

**A clipboard that keeps everything, and a screenshot tool that draws the red arrow.**

Two halves of one resident process on a Wayland desktop. One remembers what you copied.
The other makes the pictures it ends up remembering.

<img src="docs/shot.gif" width="760" alt="Dragging a region, drawing a curved red arrow and a circle in one movement each, saving">

</div>

---

## 📸 The screenshot tool

```
Ctrl + Print    drag a region        (frozen, magnifier, live size)
Super + Print   the focused monitor
Alt + Print     every monitor in one picture
```

The screen freezes the instant the key goes down, because nothing has to start. Let go of the
region and the editor is standing over it. **Enter** saves: to a file, to the clipboard and into
the store, with a notification to open or upload it. **Escape** pretends none of this happened.

### The arrow

Most screenshots need exactly one thing, and it is a fat red arrow of the kind that used to
promise you wouldn't believe number seven. So that is what got the attention.

Press **A** and drag. The arrow follows your hand: a bow gives a bow, an S gives an S, and a
drag that was *meant* to be straight comes out straight, wobble and all. The tip ends on the
pixel you let go of. Afterwards the middle handle bends it further.

Press **O** and loop around something, roughly, as with a pen. It becomes a clean ring.
Corner to corner works as well.

Both come in five styles: **classic swoosh**, **white outline**, **puffy 3D**, **marker** and
**plain**. Press the same key again for the next one. It remembers which you like.

<div align="center">
<img src="docs/styles.png" width="760" alt="All five styles: bowed, S-shaped, straight and short arrows, and rings">
</div>

### The rest of the drawer

| Key | | Key | |
|---|---|---|---|
| `A` | arrow, again for the next style | `O` | circle, again for the next style |
| `R` | box | `P` | pen |
| `T` | text | `B` | blur |
| `C` | crop | `E` | emoji |
| `L` `H` `N` | line, highlighter, numbered step | `X` `D` | pixelate, solid redaction |
| `V` | put the tool down | `F` | fill a box or circle |
| `1`…`9` | colour | `[` `]` | size |
| `U` `Shift+U` | AI upscale, 2× or 4× | `Ctrl+Z` | undo |

It opens with no tool in hand, so a stray drag does nothing. Hold **Shift** for an arrow in steps
of 45°. The wheel zooms and Space pans. Everything you draw stays an object until you save: click
it to move, bend or resize it.

Blur, pixelate and redaction are baked into the saved pixels. What was underneath is gone, not hidden.

Emoji are drawn in the font of the platform you choose (Apple, WhatsApp, Google, Microsoft,
OpenMoji, JoyPixels). Those fonts are other people's and not in this repository: put the `.ttf`
files in `~/.local/share/magpie-fonts/` and whatever is there shows up in the picker.

### Sharp, and not late

On a monitor at 125 % the old editor showed your screenshot slightly out of focus, which is a poor
trait in a tool for pointing at details. Now one pixel of the picture is one pixel of the screen
whenever it fits, and the frame is drawn by the graphics card.

| | Old editor | v0.3.0 |
|---|---|---|
| Contrast left in a one-pixel pattern at 125 % | 7–9 % | 100 % |
| Redraw while dragging an arrow, median | 9.6 ms | 1.8 ms |
| Worst redraw while dragging a blur | 57 ms | 3.8 ms |

*(2560×1440, ten marks already on it, one particular desktop. Yours will differ, but in the same direction.)*

---

## 📋 The clipboard

<div align="center">
<img src="docs/demo.gif" width="720" alt="The magpie gallery">
</div>

```
Super + V           the clipboard
Super + Shift + V   straight into the screenshot browser
Escape              close          Enter    copy and close
↑ ↓ ← →             move           PgUp/Dn  ten rows at a time
anything else       goes into the filter box
```

### It doesn't forget

Noctalia's clipboard is an `index.json` rewritten in full on every copy. That's why it caps out:
the setting says a hundred thousand entries and the file holds a hundred and thirteen.

magpie is SQLite. The hundred-thousandth copy costs exactly what the tenth did, and nothing gets
thrown away to make room.

### It reads your screenshots

A folder of three thousand screenshots is three thousand documents you can't search. magpie runs
OCR over every one, so *"that receipt from the electricity people"* is a search instead of an
afternoon of scrolling.

Reading is deliberately extravagant: read once, searched for years. Each picture is flattened and
then tried several ways: **as it is**, **doubled** with a sharpen and a contrast stretch (inverted
first if it is dark), and **tripled** if the text is too small to resolve at all. The wordiest
answer wins.

Flattening comes first, always. A screenshot is RGBA, and inverting a transparent pixel turns the
whole picture into one flat colour that reads as nothing. That one cost an afternoon.

---

## 🔊 Small things both halves agree on

**Escape and Enter act on release, not press.** Closing on the press hands the keyboard back
before the key is let go, and the window underneath gets the release. That's how Escape used to
dismiss the dialog behind the clipboard, and how Enter left a newline in the editor.

**Three sounds.** Opening is a click: seven milliseconds of noise, the kind you stop hearing.
Copying is one short note. A screenshot gets a faint shutter tick and two soft bells, going up.
None of them is ever waited for.

## 🚀 Running it

```sh
magpie view              # the clipboard window
magpie shot [mode]       # screenshot: region (default), monitor, all
magpie search <query>    # find entries by their words
magpie shots [query]     # the screenshot browser
magpie ocr [n]           # read pictures nobody has read yet
magpie stats             # what the store holds
```

`systemd/` has the service that keeps the window warm and the timers that feed it;
`wl-paste --watch magpie store` catches every copy. The service asks GTK for its GL renderer,
which here redraws an arrow about twice as fast as Vulkan. If your graphics card disagrees,
delete that line.

## 🧪 Trying it without showing anyone your clipboard

```sh
MAGPIE_CONFIG=/path/to/demo.toml magpie view
```

Points the whole program at another config, and so at another store. A sandboxed viewer also takes
its own identity rather than activating the instance already running. Otherwise the real clipboard
answers and the sandbox is ignored in silence. *(The pictures here are planted. Ask me how I know.)*

## ✅ Tests

```sh
python -m pytest          # 495 passed
tests/rig/up.sh           # a nested Hyprland, for what only a real screen can tell
tests/rig/run.sh bench.py # sharpness and redraw times, in there
```

📓 The long version, with the recovery of 815 entries from two dead stores and why every decision
went the way it did, is in [`docs/notes.md`](docs/notes.md).

---

<div align="center"><sub>MIT</sub></div>
