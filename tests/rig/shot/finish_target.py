"""A plain window that writes down what is dropped on it, byte for byte as it was sent. GTK, because a Qt window swaps the list of
files for what the desktop's file portal says, and the rig has none. usage: finish_target.py OUT"""
import json
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

got = {}


def take(drop, kind, done):
    def opened(_drop, result):
        stream, _mime = drop.read_finish(result)
        sink = Gio.MemoryOutputStream.new_resizable()
        flags = Gio.OutputStreamSpliceFlags.CLOSE_SOURCE | Gio.OutputStreamSpliceFlags.CLOSE_TARGET
        sink.splice_async(stream, flags, GLib.PRIORITY_DEFAULT, None, lambda s, r: (s.splice_finish(r), done(s.steal_as_bytes().get_data())))

    drop.read_async([kind], GLib.PRIORITY_DEFAULT, None, opened)


def dropped(_target, drop, _x, _y):
    got["formats"] = drop.get_formats().get_mime_types()

    def urls(data):
        got["urls"] = data.decode().strip()
        take(drop, "image/png", picture)

    def picture(data):
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
        got["size"] = [texture.get_width(), texture.get_height()]
        with open(sys.argv[1], "w") as f:
            json.dump(got, f)
        drop.finish(Gdk.DragAction.COPY)

    take(drop, "text/uri-list", urls)
    return True


def start(app):
    window = Gtk.ApplicationWindow(application=app, title="target-wayland", default_width=500, default_height=500)
    target = Gtk.DropTargetAsync(actions=Gdk.DragAction.COPY)
    target.connect("drop", dropped)
    window.add_controller(target)
    window.present()


app = Gtk.Application(application_id="dev.omega.FinishTarget", flags=Gio.ApplicationFlags.NON_UNIQUE)
app.connect("activate", start)
app.run([])
