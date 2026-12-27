#!/usr/bin/env bash
# The way back and forward again: `shot-switch.sh gtk` or `shot-switch.sh qml`.
set -euo pipefail
tool="${1:-}"
[[ $tool == gtk || $tool == qml ]] || { echo "usage: $0 gtk|qml" >&2; exit 2; }
export CONFIG="${MAGPIE_CONFIG:-$HOME/.config/magpie/config.toml}"
if [[ -f $CONFIG ]]; then
    cp -p "$CONFIG" "$CONFIG.bak"
else
    mkdir -p "$(dirname "$CONFIG")"
    : > "$CONFIG"
fi
window=$(python3 -I - "$tool" <<'P'
import os, re, sys, tomllib
path, tool = os.environ["CONFIG"], sys.argv[1]
text = open(path).read()
at = re.search(r"(?m)^\[", text)
head, tail = (text[:at.start()], text[at.start():]) if at else (text, "")
new_head, n = re.subn(r'(?m)^([ \t]*shot[ \t]*=[ \t]*)("[^"\n]*"|\'[^\'\n]*\')', lambda m: f'{m[1]}"{tool}"', head, count=1)
if not n:                      # a top-level key has to stand before the first table
    new_head = head + ("" if not head or head.endswith("\n") else "\n") + f'shot = "{tool}"\n'
new = new_head + tail
data = tomllib.loads(new)
open(path, "w").write(new)
print(data.get("window", "qml"))
P
)
echo "config: shot = \"$tool\" (before: $CONFIG.bak)"
run() { echo "systemctl --user $*"; systemctl --user "$@"; }
if [[ $tool == qml ]]; then
    run daemon-reload
    run enable magpie-shot.service
    run restart magpie-shot.service
    if [[ $window == gtk ]]; then run restart magpie-view.service; else run disable --now magpie-view.service; fi
else
    run disable --now magpie-shot.service
    run enable magpie-view.service
    run restart magpie-view.service
fi
if [[ -n ${MAGPIE_SWITCH_WAIT:-} ]]; then
    sleep "$MAGPIE_SWITCH_WAIT"
else
    bus="${MAGPIE_SHOT_BUS:-dev.omega.MagpieShot}"
    for _ in $(seq 25); do
        if [[ $tool == qml ]]; then
            out=$(gdbus call --session --timeout 1 --dest "$bus" --object-path /dev/omega/MagpieShot --method dev.omega.MagpieShot.State 2>/dev/null || true)
            [[ $out == *'"warm": true'* ]] && break
        else
            out=$(gdbus call --session --timeout 1 --dest dev.omega.Magpie --object-path /dev/omega/Magpie --method org.gtk.Actions.List 2>/dev/null || true)
            [[ $out == *shot* ]] && break
        fi
        sleep 0.2
    done
fi
exec "${MAGPIE_SELFTEST:-$HOME/.config/hypr/tests/shot-selftest.sh}"
