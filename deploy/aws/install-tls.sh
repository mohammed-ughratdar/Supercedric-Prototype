#!/usr/bin/env bash
set -euo pipefail

public_ip=$1
python3 -c 'from ipaddress import IPv4Address; import sys; IPv4Address(sys.argv[1])' "$public_ip"
python3 -m venv /opt/supercedric-acme
/opt/supercedric-acme/bin/python -m pip install --disable-pip-version-check 'certbot>=5.4,<7'

cat > /usr/local/sbin/supercedric-dcv-certificate <<'HOOK'
#!/usr/bin/env bash
set -euo pipefail
install -o dcv -g dcv -m 0600 "$RENEWED_LINEAGE/privkey.pem" /etc/dcv/dcv.key
install -o dcv -g dcv -m 0600 "$RENEWED_LINEAGE/fullchain.pem" /etc/dcv/dcv.pem
HOOK
chmod 0755 /usr/local/sbin/supercedric-dcv-certificate

/opt/supercedric-acme/bin/certbot certonly --standalone --non-interactive --agree-tos \
    --register-unsafely-without-email --preferred-profile shortlived \
    --ip-address "$public_ip" --cert-name supercedric-pilot \
    --deploy-hook /usr/local/sbin/supercedric-dcv-certificate

cat > /etc/systemd/system/supercedric-certificate.service <<'UNIT'
[Unit]
Description=Renew the Supercedric DCV certificate

[Service]
Type=oneshot
ExecStart=/opt/supercedric-acme/bin/certbot renew --quiet
UNIT
cat > /etc/systemd/system/supercedric-certificate.timer <<'UNIT'
[Unit]
Description=Check the Supercedric DCV certificate twice daily

[Timer]
OnCalendar=*-*-* 01,13:00:00
RandomizedDelaySec=30m
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now supercedric-certificate.timer
