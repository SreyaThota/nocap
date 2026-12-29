#!/bin/sh
# One-time setup of a fresh Lightsail Ubuntu 24.04 LTS server (docs/DEPLOY.md, step by step).
# Run it once as the `ubuntu` user Lightsail gives you, with the public half of the deploy key:
#
#   curl -fsSLO https://raw.githubusercontent.com/SreyaThota/nocap/main/scripts/server-setup.sh
#   less server-setup.sh                 # read it first
#   sudo sh server-setup.sh 'ssh-ed25519 AAAA... github-deploy'
#
# What it does, and nothing else:
#   1. security updates now, and from then on automatically every day (unattended-upgrades);
#   2. Docker Engine and the Compose plugin from Docker's own apt repository;
#   3. a `deploy` user that GitHub Actions logs in as, with only the deploy key; it is in the
#      docker group, which is as strong as root on this machine: guard the key like a root key;
#   4. SSH: keys only, no passwords, no root login (your own `ubuntu` login keeps working);
#   5. the repository in /home/deploy/nocap and a .env (chmod 600) with a fresh database password;
#   6. the daily backup at 03:17 UTC (cron), which logs to /home/deploy/backup.log.
# The firewall (80, 443, 22) is the Lightsail firewall in the AWS console, not this script.
#
# Safe to run twice: every step checks what is already there.
set -eu

deploy_key=${1:-}
case $deploy_key in
    ssh-ed25519\ * | ecdsa-sha2-* | ssh-rsa\ *) ;;
    *) echo "usage: sudo sh server-setup.sh '<public deploy key, one line>'"; exit 2 ;;
esac
[ "$(id -u)" -eq 0 ] || { echo "run it with sudo"; exit 2; }
. /etc/os-release
[ "$ID" = ubuntu ] || { echo "this script is for Ubuntu; this is $ID"; exit 2; }
repo_url=https://github.com/SreyaThota/nocap.git
home=/home/deploy
step() { printf '\n== %s\n' "$*"; }
export DEBIAN_FRONTEND=noninteractive

step "1. security updates, now and automatically"
apt-get update -q
apt-get upgrade -y -q
apt-get install -y -q ca-certificates curl git openssl python3 unattended-upgrades
cat >/etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

step "2. Docker Engine and Compose from Docker's apt repository"
if ! command -v docker >/dev/null; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
        >/etc/apt/sources.list.d/docker.list
    apt-get update -q
    apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
docker compose version

step "3. the deploy user, with the deploy key only"
id deploy >/dev/null 2>&1 || adduser --disabled-password --gecos "" deploy
usermod -aG docker deploy
install -d -m 700 -o deploy -g deploy "$home/.ssh"
printf '%s\n' "$deploy_key" >"$home/.ssh/authorized_keys"
chown deploy:deploy "$home/.ssh/authorized_keys"
chmod 600 "$home/.ssh/authorized_keys"

step "4. SSH: keys only, no root login"
cat >/etc/ssh/sshd_config.d/10-nocap.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sshd -t
systemctl reload ssh

step "5. the repository and a private .env"
if [ ! -d "$home/nocap/.git" ]; then
    sudo -u deploy git clone -q "$repo_url" "$home/nocap"
fi
if [ ! -f "$home/nocap/.env" ]; then
    sudo -u deploy sh -c "umask 077; cp '$home/nocap/.env.example' '$home/nocap/.env'"
    password=$(openssl rand -hex 24)
    sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$password/" "$home/nocap/.env"
    echo "wrote $home/nocap/.env with a new database password; fill in the rest (docs/DEPLOY.md)"
fi
chmod 600 "$home/nocap/.env"

step "6. the daily backup"
cat >/etc/cron.d/nocap-backup <<'EOF'
# NoCap: daily database backup to S3 (scripts/backup.sh). The log keeps only the last run.
17 3 * * * deploy cd /home/deploy/nocap && sh scripts/backup.sh >/home/deploy/backup.log 2>&1
EOF
chmod 644 /etc/cron.d/nocap-backup

printf '\nDone. Next: fill in %s/nocap/.env (docs/DEPLOY.md, step 7), then add the GitHub secrets.\n' "$home"
