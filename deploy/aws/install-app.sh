#!/usr/bin/env bash
set -euo pipefail

app=/opt/supercedric
config=/etc/supercedric
operator=supercedric

id "$operator" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$operator"
id supercedric-reviewer >/dev/null 2>&1 || useradd --no-create-home --shell /usr/sbin/nologin supercedric-reviewer
install -d -m 0755 "$config" /usr/local/libexec
DEBIAN_FRONTEND=noninteractive apt-get install -qy --no-install-recommends apparmor libatomic1
python3 -m venv "$app/.venv"
"$app/.venv/bin/python" -m pip install --disable-pip-version-check -r "$app/requirements.txt"
PLAYWRIGHT_BROWSERS_PATH="$app/browsers" "$app/.venv/bin/python" -m playwright install --with-deps --no-shell --no-progress chromium

browser=$(PLAYWRIGHT_BROWSERS_PATH="$app/browsers" "$app/.venv/bin/python" - <<'PY'
from playwright.sync_api import sync_playwright

with sync_playwright() as playwright:
    print(playwright.chromium.executable_path)
PY
)
cat > /etc/apparmor.d/supercedric-chromium <<EOF
abi <abi/4.0>,
include <tunables/global>
profile supercedric-chromium "$browser" flags=(unconfined) {
    userns,
}
EOF
apparmor_parser -r /etc/apparmor.d/supercedric-chromium

"$app/.venv/bin/python" - "$app" "$config" <<'PY'
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

app, config = map(Path, sys.argv[1:])
sys.path.insert(0, str(app))
from supercedric.config import get_demo_url

demo = urlsplit(get_demo_url())
policy = json.loads((app / "deploy/aws/browser-policy.json").read_text())
policy["URLAllowlist"].append(f"{demo.scheme}://{demo.netloc}")
(config / "browser-policy.json").write_text(json.dumps(policy, indent=2) + "\n")
PY
for policy_root in /etc/opt/chrome /etc/opt/chrome_for_testing /etc/chromium; do
    install -D -m 0644 "$config/browser-policy.json" "$policy_root/policies/managed/supercedric.json"
done

install -m 0644 "$app/deploy/aws/openbox.xml" "$config/openbox.xml"
install -m 0755 "$app/deploy/aws/session.sh" /usr/local/libexec/supercedric-session
install -m 0755 "$app/deploy/aws/launch.sh" /usr/local/sbin/supercedric-launch

cat > /etc/sudoers.d/supercedric-launch <<'EOF'
Defaults!/usr/local/sbin/supercedric-launch env_keep += "DISPLAY XAUTHORITY XDG_RUNTIME_DIR PULSE_SERVER DBUS_SESSION_BUS_ADDRESS"
supercedric ALL=(root) NOPASSWD: /usr/local/sbin/supercedric-launch ""
EOF
chmod 0440 /etc/sudoers.d/supercedric-launch
visudo -cf /etc/sudoers.d/supercedric-launch

cat > "$config/dcv.perm" <<'EOF'
[permissions]
supercedric-reviewer allow display audio-in audio-out keyboard mouse pointer unsupervised-access
EOF
if [[ ! -e /etc/systemd/system/dcvserver.service.d/supercedric-invite.conf ]]; then
    cat > /etc/dcv/dcv.conf <<'EOF'
[security]
authentication="system"

[connectivity]
web-port=8443
enable-quic-frontend=false
EOF
fi

install -m 0644 "$app/deploy/aws/supercedric-dcv.service" /etc/systemd/system/supercedric-dcv.service
systemctl daemon-reload
systemctl restart dcvserver
