#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
cloud-init status --wait
apt-get update -q
apt-get install -qy --no-install-recommends ca-certificates curl python3-venv pulseaudio pulseaudio-utils dbus-x11 openbox xauth x11-utils
if ! dpkg-query -W -f='${db:Status-Status}' nice-dcv-server 2>/dev/null | grep -qx installed; then
    dcv_download=$(mktemp -d)
    curl --fail --location --retry 2 --output "$dcv_download/dcv.tgz" https://d1uj6qtbmh3dt5.cloudfront.net/2026.0/Servers/nice-dcv-2026.0-25174-ubuntu2404-x86_64.tgz
    tar --extract --gzip --file "$dcv_download/dcv.tgz" --directory "$dcv_download" --strip-components=1
    cd "$dcv_download"
    apt-get install -qy ./nice-dcv-server_*.deb ./nice-dcv-web-viewer_*.deb ./nice-xdcv_*.deb
fi
usermod -aG video dcv
systemctl enable --now dcvserver
printf '%s\n' "DCV and desktop components installed"
