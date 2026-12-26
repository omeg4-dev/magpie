import sys

from .preload import ensure_preloaded, wanted

# Before anything imports Gtk: gtk4-layer-shell has to beat libwayland-client
# into the process or its interposed symbols never take effect. Only for the
# window, though — LD_PRELOAD is inherited, and the reading job spawns
# thousands of children that would each load it for nothing.
# And the new window has no use for it at all, so `view` asks for that one first.
if sys.argv[1:2] == ["view"]:
    from .window.client import view

    code = view(sys.argv[2:])
    if code is not None:
        sys.exit(code)
if sys.argv[1:2] == ["shot"]:
    from .snap.client import shot

    code = shot(sys.argv[2:])
    if code is not None:
        sys.exit(code)
if wanted(sys.argv[1:]):
    ensure_preloaded()

from .cli import main  # noqa: E402

sys.exit(main())
