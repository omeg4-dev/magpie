#!/usr/bin/env bash
# Self-test for the screenshot tool, old or new as the config says. Read-only: takes no screenshot and shows nothing.
set -uo pipefail
fail=0
check() {
    if eval "$2" >/dev/null 2>&1; then printf '  PASS  %s\n' "$1"; else printf '  FAIL  %s\n' "$1"; fail=1; fi
}
export CONFIG="${MAGPIE_CONFIG:-$HOME/.config/magpie/config.toml}"
get() {
    python3 -I -c '
import os, sys, tomllib
try:
    val = tomllib.load(open(os.environ["CONFIG"], "rb")).get(sys.argv[1], sys.argv[2])
except (OSError, ValueError):
    val = sys.argv[2]
print(os.path.expanduser(str(val)) if sys.argv[1] in ("shots_root", "store", "screenshots") else val)
' "$1" "$2"
}
tool=$(get shot qml); [ "$tool" = gtk ] || tool=qml
folder=$(get shots_root /mnt/xv/Random/Screenshots/Screenshots)
client="${MAGPIE_SHOT_CLIENT:-$HOME/.config/hypr/screenshot.sh}"
rules="${MAGPIE_SHOT_RULES:-$HOME/.config/hypr/windowrules.lua}"
bus="${MAGPIE_SHOT_BUS:-dev.omega.MagpieShot}"

# What the process says about itself: State() answers JSON, which gdbus prints inside ('...',).
# shellcheck disable=SC2329
state() {
    gdbus call --session --timeout 5 --dest "$bus" --object-path /dev/omega/MagpieShot --method dev.omega.MagpieShot.State |
        python3 -I -c 'import ast,json,sys; sys.exit(json.loads(ast.literal_eval(sys.stdin.read().strip())[0]).get(sys.argv[1]) is not True)' "$1"
}

echo "magpie shot self-test (shot = \"$tool\")"
for c in magpie grim wl-copy wl-paste notify-send gdbus jq; do check "$c on PATH" "command -v $c"; done
check "client script in place"            "test -x '$client' && sh -n '$client' && grep -q 'dev.omega.MagpieShot' '$client' && grep -q 'dev.omega.Magpie' '$client'"
if [ "$tool" = qml ]; then
    check "magpie-shot service running"       "systemctl --user is-active --quiet magpie-shot.service"
    check "magpie-shot answers on the bus"    "gdbus call --session --timeout 5 --dest '$bus' --object-path /dev/omega/MagpieShot --method org.freedesktop.DBus.Peer.Ping"
    check "Shoot method offered"              "gdbus introspect --session --dest '$bus' --object-path /dev/omega/MagpieShot | grep -q 'Shoot('"
    check "warmed up"                         "state warm"
    check "event way connected"               "state events"
    check "layer rule for magpie-snap"        "grep -v '^[[:space:]]*--' '$rules' | grep -q 'magpie-snap(-preview)?'"
else
    check "magpie-view daemon running"        "systemctl --user is-active --quiet magpie-view.service"
    check "daemon exposes the 'shot' action"  "gdbus call --session --timeout 5 --dest dev.omega.Magpie --object-path /dev/omega/Magpie --method org.gtk.Actions.List | grep -q shot"
    check "emoji fonts present (6 platforms)" "test \$(ls ~/.local/share/magpie-fonts/*.ttf | wc -l) -ge 5 && test -f /usr/share/fonts/noto/NotoColorEmoji.ttf"
fi
[[ $folder == /mnt/xv/* ]] && check "screenshot drive mounted (/mnt/xv)" "mountpoint -q /mnt/xv"
check "save folder writable"              "test -w '$folder'"
check "Ctrl+Print bound (region)"         "hyprctl -j binds | jq -e '.[]|select(.key==\"Print\" and .modmask==4)'"
check "Super+Print bound (monitor)"       "hyprctl -j binds | jq -e '.[]|select(.key==\"Print\" and .modmask==64)'"
check "Alt+Print bound (all)"             "hyprctl -j binds | jq -e '.[]|select(.key==\"Print\" and .modmask==8)'"
check "no Hyprland config errors"         "test -z \"\$(hyprctl configerrors | tr -d '[:space:]')\""
[ -n "${MAGPIE_SELFTEST_QUICK:-}" ] || check "magpie tests pass" "cd '${MAGPIE_HOME:-$HOME/.local/share/magpie}' && python3 -m pytest -q"
echo
[ "$fail" -eq 0 ] && echo "all checks passed" || echo "SOME CHECKS FAILED"
exit "$fail"
