#!/usr/bin/env bash
set -euo pipefail

exec 3</etc/supercedric/openai.key
exec /usr/sbin/runuser -u supercedric -- /usr/bin/env \
    SUPERCEDRIC_OPENAI_KEY_FD=3 \
    SUPERCEDRIC_CHROMIUM_SANDBOX=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/supercedric/browsers \
    PYTHONPATH=/opt/supercedric \
    /opt/supercedric/.venv/bin/python /opt/supercedric/deploy/aws/start.py
