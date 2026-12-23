#!/usr/bin/env bash
# The clipboard window with invented content, in both renderers, on a bus of its own:
# magpie is a single-instance program, and on the real bus this would open the real one.
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
if [ "${1:-}" != inside ]; then exec dbus-run-session -- "$0" inside; fi
RUN="${MAGPIE_RIG:-$HOME/.cache/claude-scratch/magpie/rig}"
. "$RUN/env"
[ "$(hyprctl -j monitors | jq -r '.[].name')" = R1 ] || { echo "not the nested session"; exit 1; }
export GTK_A11Y=none PYTHONPATH="$(cd "$HERE/../.." && pwd)/src" GDK_BACKEND=wayland LD_PRELOAD=libgtk4-layer-shell.so
export XDG_STATE_HOME="$RUN/clip/state" XDG_CACHE_HOME="$RUN/clip/cache" MAGPIE_CONFIG="$RUN/clip.toml"
mkdir -p "$RUN/clip/shots" "$XDG_STATE_HOME" "$XDG_CACHE_HOME"
cat > "$MAGPIE_CONFIG" <<T
store = "$RUN/clip/store"
screenshots = "$RUN/clip/shots"
shots_root = "$RUN/clip/shots"
shots_fallback = "$RUN/clip/shots"
T
if [ ! -d "$RUN/clip/store" ]; then
  for t in "The magpie on the balcony has found the silver spoon again" "https://example.org/birds/magpie" \
           "def nest(sticks): return sorted(sticks, key=shiny)" "#c8102e"; do
    printf '%s' "$t" | python3 -m magpie store text/plain || true
  done
  python3 -m magpie store image/png < "$RUN/out/sheet-light.png" || true
fi
for r in gl vulkan; do
  GSK_RENDERER=$r python3 -m magpie view & pid=$!
  sleep 2.5
  grim "$RUN/out/clip-$r.png"
  kill $pid; wait $pid 2>/dev/null || true
  sleep 0.3
done
