#!/usr/bin/env bash
set -euo pipefail
cd /opt/qa-portal
ip=$(python3 -c 'import ipaddress,sys; print(ipaddress.IPv4Address(sys.argv[1]))' "$1")
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y docker.io nginx python3-venv curl sqlite3
systemctl enable --now docker nginx
id qa-portal >/dev/null 2>&1 || useradd --system --home-dir /var/lib/qa-portal --shell /usr/sbin/nologin qa-portal
install -d -o qa-portal -g qa-portal -m 700 /var/lib/qa-portal
install -d -m 700 /etc/qa-portal /var/backups/qa-portal
if [[ ! -s /etc/qa-portal/admin.env ]]; then
    (umask 077; printf 'QA_ADMIN_PASSWORD=%s\n' "$(openssl rand -hex 24)" > /etc/qa-portal/admin.env)
fi
python3 -m venv .runtime
.runtime/bin/pip install fastapi uvicorn cryptography
docker build --target selenium_runner -t qa-pytest:local .
docker build --target portal -t qa-exercise:local .
install -m 0755 deploy/ec2/isolated-test.py /usr/local/sbin/qa-isolated-test
echo 'qa-portal ALL=(root) NOPASSWD: /usr/local/sbin/qa-isolated-test ""' > /etc/sudoers.d/qa-portal-runner
chmod 440 /etc/sudoers.d/qa-portal-runner
visudo -cf /etc/sudoers.d/qa-portal-runner
cat >/etc/systemd/system/qa-portal.service <<'UNIT'
[Unit]
Description=QA Intern Assessment Portal
After=network.target docker.service
Requires=docker.service
[Service]
User=qa-portal
WorkingDirectory=/opt/qa-portal
Environment=QA_DATA_DIR=/var/lib/qa-portal
Environment=QA_TEST_MODE=isolated
EnvironmentFile=/etc/qa-portal/admin.env
UMask=0077
ExecStart=/opt/qa-portal/.runtime/bin/python -m uvicorn app:app --host 127.0.0.1 --port 5000 --no-access-log
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable qa-portal
systemctl restart qa-portal
for i in {1..30}; do curl -fsS http://127.0.0.1:5000/health && break; sleep 1; done
curl -fsS http://127.0.0.1:5000/health
install -m 0755 deploy/ec2/backup.sh /etc/cron.daily/qa-portal-backup
/etc/cron.daily/qa-portal-backup
install -d /var/www/qa-acme/.well-known/acme-challenge
cat >/etc/nginx/sites-available/qa-portal <<EOF
server {
  listen 80 default_server;
  server_name $ip;
  location /.well-known/acme-challenge/ { root /var/www/qa-acme; }
  location / { return 301 https://$ip\$request_uri; }
}
EOF
unlink /etc/nginx/sites-enabled/default 2>/dev/null || true
ln -sfn /etc/nginx/sites-available/qa-portal /etc/nginx/sites-enabled/qa-portal
nginx -t && systemctl reload nginx
python3 -m venv /opt/qa-certbot
/opt/qa-certbot/bin/pip install certbot
/opt/qa-certbot/bin/certbot certonly --non-interactive --agree-tos --register-unsafely-without-email --webroot -w /var/www/qa-acme --preferred-profile shortlived --ip-address "$ip" --cert-name qa-portal --keep-until-expiring
cat >>/etc/nginx/sites-available/qa-portal <<EOF
server {
  listen 443 ssl;
  server_name $ip;
  ssl_certificate /etc/letsencrypt/live/qa-portal/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/qa-portal/privkey.pem;
  client_max_body_size 50k;
  location / {
    proxy_set_header Host \$host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_read_timeout 600s;
    proxy_pass http://127.0.0.1:5000;
  }
}
EOF
nginx -t && systemctl reload nginx
echo '17 */6 * * * root /opt/qa-certbot/bin/certbot renew --quiet --deploy-hook "systemctl reload nginx"' >/etc/cron.d/qa-cert-renew
curl -fsS "https://$ip/health"

