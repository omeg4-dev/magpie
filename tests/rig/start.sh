#!/usr/bin/env bash
# The nested Hyprland itself; up.sh runs it.
set -u
RUN="${MAGPIE_RIG:-$HOME/.cache/claude-scratch/magpie/rig}"; mkdir -p "$RUN"
export HYPRLAND_NO_SD_VARS=1 HYPRLAND_NO_SD_NOTIFY=1 HYPRLAND_NO_SD_TARGET=1
echo $$ > "$RUN/pid"
exec Hyprland --config "$(dirname "$(readlink -f "$0")")/hyprland.lua" > "$RUN/hyprland.log" 2>&1
