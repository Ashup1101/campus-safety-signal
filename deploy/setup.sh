#!/usr/bin/env bash
# One-time setup of a fresh Debian or Ubuntu VM for the alert server (v23). The owner runs it as
# root once (see README "Run it hosted"); running it again is safe. Rendered by scripts/deploy.py:
# {{DOMAIN}} is the free hostname, {{OWNER_IP}} the only address allowed to SSH in, {{PORT}} the
# server's local port.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "run as root (sudo bash setup.sh)" >&2
  exit 1
fi

# A non-root user owns the app; the service runs as it.
id campus >/dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin campus
install -d -o campus -g campus /opt/campus-safety/app /opt/campus-safety/data /opt/campus-safety/state
install -d -m 700 -o root -g root /etc/campus-safety
[ -f /etc/campus-safety/env ] || install -m 600 -o root -g root /dev/null /etc/campus-safety/env

# Packages: Caddy from its official repository, a firewall, and uv for the app.
apt-get update -q
apt-get install -y -q curl ufw debian-keyring debian-archive-keyring apt-transport-https gnupg
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -y -q caddy
fi
sudo -u campus -H bash -c 'command -v ~/.local/bin/uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh'
# pg_dump for the nightly backup, from PostgreSQL's own repository (matches Supabase's version).
if ! command -v pg_dump >/dev/null; then
  install -d /usr/share/postgresql-common/pgdg
  curl -1sLf https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
  . /etc/os-release
  echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
    > /etc/apt/sources.list.d/pgdg.list
  apt-get update -q
  apt-get install -y -q postgresql-client-17
fi

# Firewall: web traffic for everyone, SSH only from the owner's address.
ufw default deny incoming
ufw default allow outgoing
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow from {{OWNER_IP}} to any port 22 proto tcp
ufw --force enable

# SSH: keys only, no root password logins.
cat > /etc/ssh/sshd_config.d/50-campus-safety.conf <<'SSH'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
SSH
systemctl reload ssh 2>/dev/null || systemctl reload sshd

# The HTTPS front door and the service (started once the app is copied by make deploy-server).
install -m 644 Caddyfile /etc/caddy/Caddyfile
install -m 644 campus-safety.service /etc/systemd/system/campus-safety.service
install -m 644 campus-safety-backup.service /etc/systemd/system/campus-safety-backup.service
install -m 644 campus-safety-backup.timer /etc/systemd/system/campus-safety-backup.timer
systemctl daemon-reload
systemctl enable caddy campus-safety campus-safety-backup.timer
systemctl restart caddy

echo "setup done for {{DOMAIN}}: next, make deploy-secrets and make deploy-server from the Mac"
