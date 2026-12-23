#!/usr/bin/env bash
# Run a script of this folder inside the nested Hyprland, against the planted store.
#   tests/rig/up.sh                                    first
#   tests/rig/window/run.sh old.py [open|scroll|sharp|memory]
#   tests/rig/window/run.sh bench.py …                 the new window
# Throwaway config, state, cache, session bus and runtime folder: nothing real is read, written or called.
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
RUN="${MAGPIE_RIG:-$HOME/.cache/claude-scratch/magpie/rig}"
if [ "${1:-}" != --inside ]; then
  . "$RUN/env"
  hyprctl -j monitors | jq -e '[.[].name]|index("R1")' >/dev/null || { echo "not the nested session"; exit 1; }
  export HYPR_REAL_RUNTIME="$XDG_RUNTIME_DIR" WAYLAND_DISPLAY="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
  export XDG_RUNTIME_DIR="$(mktemp -d /tmp/magpie-rig.XXXXXX)"; chmod 700 "$XDG_RUNTIME_DIR"
  ln -s "$HYPR_REAL_RUNTIME/hypr" "$XDG_RUNTIME_DIR/hypr"            # hyprctl asks the nested one by its signature
  trap 'rm -rf "$XDG_RUNTIME_DIR"' EXIT
  dbus-run-session -- "$0" --inside "$@"
  exit
fi
shift
export MAGPIE_HOME="${MAGPIE_HOME:-$(cd "$HERE/../../.." && pwd)}"
export PYTHONPATH="$MAGPIE_HOME/src:$HERE" PYTHONDONTWRITEBYTECODE=1 GTK_A11Y=none GTK_USE_PORTAL=0 GDK_DEBUG=no-portals NO_AT_BRIDGE=1 QT_ACCESSIBILITY=0
PLANTED="${MAGPIE_PLANTED:-$HOME/.cache/claude-scratch/magpie/planted}"
export MAGPIE_CONFIG="$PLANTED/magpie.toml" XDG_STATE_HOME="$RUN/win/state" XDG_CACHE_HOME="$RUN/win/cache" RIG_OUT="$RUN/out"
mkdir -p "$XDG_STATE_HOME" "$XDG_CACHE_HOME" "$RIG_OUT"
unset LD_PRELOAD
case "$1" in
  old.py) export GDK_BACKEND=wayland GSK_RENDERER=gl LD_PRELOAD=libgtk4-layer-shell.so ;;
esac
exec python3 "$HERE/$1" "${@:2}" 2> >(grep -vE "^(\[LOG\]|\[ERR\] \[pipewire|dbus-daemon|$)|runtime check failed" >&2)
