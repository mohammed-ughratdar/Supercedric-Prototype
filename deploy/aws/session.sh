#!/usr/bin/env bash
set -eu

if ! pactl info >/dev/null 2>&1; then
    pulseaudio --start --exit-idle-time=-1
fi
openbox --sm-disable --config-file /etc/supercedric/openbox.xml &
window_manager=$!
trap 'kill "$window_manager" 2>/dev/null || true' EXIT

while kill -0 "$window_manager" 2>/dev/null; do
    sudo -n /usr/local/sbin/supercedric-launch || sleep 4
    sleep 1
done
