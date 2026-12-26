# magpie.snap: who does what

One process (`magpie-shot.service`), one hidden full-screen layer surface per monitor (`qml/Stage.qml`), from the key press
to the end of the flight into the corner. The old GTK tool in `../shot/` stays as it is; its GTK-free modules (`model`,
`curve`, `shapes`, `crop`, `viewport`, `render`, `emoji`, `thumbs`, `upscale`, `prefs`, `grab`, `output`) are imported, never changed.

## Rules for everybody
- **Units.** Python talks in *native pixels of the monitor*, whole numbers; a box is always `(x, y, w, h)`. QML works in logical
  pixels: `logical = native / stage.dpr`. `Screen.devicePixelRatio` lies, never use it. `Kit.Theme.dpr` is right only for what
  belongs to the chosen monitor (the editor); parts that exist on every monitor use `stage.dpr`.
- **No Python on the thread that draws.** No `QQuickPaintedItem`, no direct connection to `beforeRendering` and its like. A picture
  made in Python goes `provider.put(key, qimage) -> url` and a QML `Image { source: url; cache: false; asynchronous: false }`.
  Many changes in one frame become one picture: mark it dirty, make it in the slot of `stage.win.afterAnimating` (GUI thread).
- **Never slower for movement.** Input counts from the first frame. A movement can be interrupted anywhere and goes on from where it
  is (`Behavior`, `SmoothedAnimation`, `SpringAnimation`, never a chain of timers). `ui.motion` false means duration 0.
- **Look:** `import "../../window/qml" as Kit` gives `Kit.Theme` (colours `Kit.Theme.c.*`, radii 20/12/8, times 110/160/190), `Kit.Label`,
  `Kit.Icon`, `Kit.IconButton`, `Kit.Tips`, `Kit.Shadow`. These files are not ours: do not change them. New icons go to
  `snap/qml/icons/*.svg` (24x24, stroke 1.7, `currentColor`, as in `window/qml/icons`) and are found by `Kit.Icon` by name.
- **Esc and Enter act on release** and the release is eaten by whoever used the press; else the window below gets it.
- Context properties: `ui` (dress.Look), `snap` (Conductor), `choose`, `board`, `tools`, `finish`.
- Keys go Stage → `snap.key` → by phase to `choose.key` or `tools.key` then `board.key`, all with the same signature
  `key(index, key, text, mods, pressed, auto) -> bool` (`key` = Qt.Key as int, `mods` = Qt.KeyboardModifiers as int).
  An item that takes the text cursor (text mark, emoji search) handles Esc and Enter itself, also eats their release, and calls
  `Window.window.takeKeys()` when it is done.

## Phases (`snap.phase`)
`idle` → `grab` → `choose` (region only) → `edit` → `leave` → `idle`.

## capture.py
    class Shot: name, x, y, width, height (logical, in the desktop's layout), pw, ph (native), scale, focused, workspace, data, stride
        image() -> QImage            RGB32 over the same memory, no copy; valid until the grab after the next one
        cut(box) -> ImageSurface     ARGB32, opaque, a copy
        hex(x, y) -> "#rrggbb"
    class Source: grab() -> [Shot]   all monitors at once; windows(shots) -> [shot.grab.Window]; pointer() -> (x, y) | None (layout, logical)
    compose(shots) -> ImageSurface   "all monitors", the size grim would give (largest scale)
    source() -> Source               MAGPIE_FAKE_SCREEN=<folder> gives the fake one

## choose.py / Choose.qml, Loupe.qml, Dim.qml
    signals chosen(int index, object box), whole(int index), cancelled()
    arm(shots, windows, pointer), disarm(), key(...)
`Choose { stage; index }` lies in every Stage, handles the pointer itself and offers `hole` (rect, logical) and `holed` (bool).
`Dim { hole; holed; shade }` is used in both phases; in `edit` the hole is `Board.hole`.

## board.py / Board.qml, Mark.qml, TextBox.qml, CropFrame.qml, Handles.qml
    open(surface, *, origin, room, dpr, shot=None, fitted=False)      shot: edges can be pulled; fitted: "all monitors", shown small, centred
    close(), key(...)
    signals saved(), cancelled(), asked(str)                          asked: "emoji", "upscale2", "upscale4", "more"
    renderer, doc, items() -> deep copy                               for the file
    for the tools (all properties notify): tool, subject, style, colour, size, fill, canUndo, canRedo, canDelete, zoom, info,
      drawing (the pointer is busy on the picture), editingText, cropping, picW, picH
    slots: setTool(str) nextStyle() setStyle(str) setColour(int) setSize(int) setFill(bool) undo() redo() remove() fit() save() cancel() finishText()
    picture() -> ImageSurface, upscaled(surface, factor), addSticker(surface, char, platform), sharpened(surface, char, platform), hold(bool) (save waits)
`Board { stage }` offers `frame` (the Item with picture and marks: what flies), `box` (rect, logical, what is seen of the picture), `hole`, `holed`.

## tools.py / Tools.qml, Options.qml, Emoji.qml, ToolButton.qml
    Tools(board, provider); key(...); opened()  (a new screenshot), closed()
`Tools { stage; view }` (`view` = the Board item) places itself: below `view.box` if there is room, else above, else inside at the lower edge.

## finish.py, encode.py / Flight.qml, Preview.qml
    go(renderer, items, stage, view)     clipboard first, then file, index; flight; click; preview. Returns at once.
    now(surface)                         the same without a flight (`monitor:now`)
    hide_now() -> bool                   the preview off the screen before a capture; True if it was there
    signal landed()                      the stage is no longer needed
    encode.png(surface) -> bytes

## Conductor (conductor.py, app.py, client.py, dress.py, provider.py, Stage.qml, Editor.qml)
    snap.trigger(mode, press="")   mode: region | monitor | all, and `monitor:now`; a press is counted once, however it arrives
    stage.win, stage.name, stage.dpr, stage.index, stage.shot
Service answers on `dev.omega.MagpieShot`, `/dev/omega/MagpieShot`, `dev.omega.MagpieShot.Shoot(mode, press)`. In a sandbox (`MAGPIE_CONFIG`
set) only under the name in `MAGPIE_SHOT_BUS`. Namespaces: `magpie-snap`, `magpie-snap-preview`.
