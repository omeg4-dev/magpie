#!/usr/bin/env bash
# (Re)start the nested test Hyprland, silently on an unused workspace, with one
# headless 2560x1440 output at 1.25x and a magenta desktop. Prints its environment.
#   tests/rig/up.sh        start (or restart)
#   RIG_SECOND=1 tests/rig/up.sh    with a second one, 1920x1080 at 1x, to the right of it
#   tests/rig/up.sh down   stop it
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
RUN="${MAGPIE_RIG:-$HOME/.cache/claude-scratch/magpie/rig}"; mkdir -p "$RUN"
inst() { hyprctl instances -j | jq -r --argjson p "$(cat "$RUN/pid" 2>/dev/null || echo 0)" '.[]|select(.pid==$p).instance'; }
old=$(inst)
if [ -n "$old" ] && [ "$old" != "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then kill "$(cat "$RUN/pid")"; sleep 1.2; fi
[ "${1:-}" = down ] && { rm -f "$RUN/pid" "$RUN/env"; exit 0; }
hyprctl dispatch "hl.dsp.exec_cmd(\"[workspace 9 silent] env MAGPIE_RIG=$RUN $HERE/start.sh\")" >/dev/null
for _ in $(seq 40); do sleep .2; s=$(inst); [ -n "$s" ] && hyprctl -i "$s" -j monitors >/dev/null 2>&1 && break; done
sleep .6
hyprctl -i "$s" output create headless R1 >/dev/null
[ -n "${RIG_SECOND:-}" ] && hyprctl -i "$s" output create headless R2 >/dev/null
hyprctl -i "$s" eval 'hl.monitor({ output = "WAYLAND-1", disabled = true })' >/dev/null; sleep .5
sock=$(hyprctl instances -j | jq -r --arg s "$s" '.[]|select(.instance==$s).wl_socket')
printf 'export WAYLAND_DISPLAY=%s HYPRLAND_INSTANCE_SIGNATURE=%s\n' "$sock" "$s" > "$RUN/env"
cat "$RUN/env"
hyprctl -i "$s" -j monitors | jq -c '[.[]|{name,width,height,scale,refreshRate}]'
echo "config errors: [$(hyprctl -i "$s" configerrors | tr -d '\n ')]"
