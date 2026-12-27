#!/usr/bin/env bash
# Run a script of this folder, or the screenshot tool itself, inside the nested Hyprland.
#   RIG_SECOND=1 tests/rig/up.sh             first (with MAGPIE_RIG=<folder> for a desk of your own)
#   tests/rig/shot/run.sh SCRIPT.py [args…]
# Throwaway config, state, cache, store, session bus and runtime folder: nothing real is read, written or called.
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
RUN="${MAGPIE_RIG:-$HOME/.cache/claude-scratch/magpie/rig}"
if [ "${1:-}" != --inside ]; then
  . "$RUN/env"
  hyprctl -j monitors | jq -e '[.[].name]|index("R1")' >/dev/null || { echo "not the nested session"; exit 1; }
  export HYPR_REAL_RUNTIME="$XDG_RUNTIME_DIR" WAYLAND_DISPLAY="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
  export XDG_RUNTIME_DIR="$(mktemp -d /tmp/magpie-rig.XXXXXX)"; chmod 700 "$XDG_RUNTIME_DIR"
  ln -s "$HYPR_REAL_RUNTIME/hypr" "$XDG_RUNTIME_DIR/hypr"
  trap 'rm -rf "$XDG_RUNTIME_DIR"' EXIT
  dbus-run-session --config-file="$HERE/../window/bus.conf" -- "$0" --inside "$@"
  exit
fi
shift
export MAGPIE_HOME="${MAGPIE_HOME:-$(cd "$HERE/../../.." && pwd)}"
export PYTHONPATH="$MAGPIE_HOME/src:$HERE:$HERE/../window" PYTHONDONTWRITEBYTECODE=1 GTK_A11Y=none GTK_USE_PORTAL=0 GDK_DEBUG=no-portals NO_AT_BRIDGE=1 QT_ACCESSIBILITY=0
S="$RUN/shot"; mkdir -p "$S"/{state,cache,shots,store,bin,colours} "$RUN/out"
export XDG_STATE_HOME="$S/state" XDG_CACHE_HOME="$S/cache" MAGPIE_CONFIG="$S/magpie.toml" MAGPIE_SHOT_BUS=dev.omega.MagpieShotTest RIG_OUT="$RUN/out" RIG_SHOTS="$S/shots"
export MAGPIE_QUIET="$S/ignore_clip_notify"          # what the tool touches instead of the real desktop's flag
[ -n "${RIG_KEEP_CONFIG:-}" ] || cat > "$MAGPIE_CONFIG" <<T
store = "$S/store"
screenshots = "$S/shots"
shots_root = "$S/shots"
shots_fallback = "$S/shots"
shot_animation = ${RIG_ANIMATION:-true}
shot = "${RIG_SHOT:-qml}"
T
# Fakes for everything that would reach out of here. They write down that they were called.
for name in notify-send xdg-open curl pw-play paplay systemctl; do
  printf '#!/bin/sh\necho "$(date +%%s.%%N) %s $*" >> "%s/calls"\n' "$name" "$S" > "$S/bin/$name"; chmod +x "$S/bin/$name"
done
export PATH="$S/bin:$PATH" RIG_CALLS="$S/calls"
unset LD_PRELOAD
if [ -z "${RIG_BARE:-}" ]; then
  coproc GROUND { exec python3 "$HERE/ground.py" 2>/dev/null; }
  trap 'kill "$GROUND_PID" 2>/dev/null || true' EXIT
  read -r -t 8 _ <&"${GROUND[0]}" || echo "the invented desktop did not come up"
fi
code=0; python3 "$HERE/$1" "${@:2}" || code=$?
exit "$code"
