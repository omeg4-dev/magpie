#!/usr/bin/env bash
# Run a rig script inside the nested session, against a checkout of magpie.
#   tests/rig/run.sh SCRIPT [args…]          this checkout
#   MAGPIE_HOME=/other/checkout tests/rig/run.sh SCRIPT …
# The store, the state and the caches are throwaway folders: nothing real is read or written.
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
RUN="${MAGPIE_RIG:-$HOME/.cache/claude-scratch/magpie/rig}"
. "$RUN/env"
export MAGPIE_HOME="${MAGPIE_HOME:-$(cd "$HERE/../.." && pwd)}"
export PYTHONPATH="$MAGPIE_HOME/src:$HERE" PYTHONDONTWRITEBYTECODE=1
export XDG_STATE_HOME="$RUN/state" XDG_CACHE_HOME="$RUN/cache" MAGPIE_CONFIG="$RUN/magpie.toml"
mkdir -p "$XDG_STATE_HOME" "$XDG_CACHE_HOME" "$RUN/shots" "$RUN/store" "$RUN/out"
[ -f "$MAGPIE_CONFIG" ] && [ -n "${RIG_KEEP_CONFIG:-}" ] || cat > "$MAGPIE_CONFIG" <<T
store = "$RUN/store"
screenshots = "$RUN/shots"
shots_root = "$RUN/shots"
shots_fallback = "$RUN/shots"
shot_animation = ${RIG_ANIMATION:-false}
T
export RIG_OUT="$RUN/out" GDK_BACKEND=wayland LD_PRELOAD=libgtk4-layer-shell.so
exec python3 "$HERE/$1" "${@:2}"
