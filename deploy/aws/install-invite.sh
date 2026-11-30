#!/usr/bin/env bash
set -euo pipefail

app=/opt/supercedric
viewer=/var/lib/supercedric/dcv-viewer
install -d -m 0755 "$viewer"
cp -a /usr/share/dcv/www/. "$viewer/"
install -m 0644 "$app/deploy/aws/viewer-microphone.js" "$viewer/viewer-microphone.js"
python3 - "$viewer/index.html" <<'PY'
from pathlib import Path
import sys

index = Path(sys.argv[1])
html = index.read_text()
head_end = "</head>"
if head_end not in html:
    raise SystemExit("The installed DCV viewer has an unexpected HTML entry point.")
script = '<script defer src="./viewer-microphone.js"></script>'
index.write_text(html.replace(head_end, f"{script}{head_end}", 1))
PY

install -m 0644 "$app/deploy/aws/supercedric-invite.service" /etc/systemd/system/supercedric-invite.service
install -d -m 0755 /etc/systemd/system/dcvserver.service.d
cat > /etc/systemd/system/dcvserver.service.d/supercedric-invite.conf <<'EOF'
[Unit]
Wants=supercedric-invite.service
After=supercedric-invite.service
EOF

cat > /etc/dcv/dcv.conf <<'EOF'
[security]
authentication="system"
auth-token-verifier="http://127.0.0.1:8444/"
auth-token-verifier-timeout=5

[connectivity]
web-port=8443
web-root="/var/lib/supercedric/dcv-viewer"
enable-quic-frontend=false
web-extra-http-headers=[("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")]
EOF

systemctl daemon-reload
systemctl enable supercedric-invite.service
systemctl restart supercedric-invite.service
systemctl stop supercedric-dcv.service
systemctl restart dcvserver
systemctl start supercedric-dcv.service
passwd -l supercedric-reviewer
dcv list-sessions
