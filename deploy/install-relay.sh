#!/usr/bin/env bash
# Install the Lumen relay plus a TURN server (for hole punching and relaying) on a Linux VPS.
#   sudo ./install-relay.sh             install or update
#   sudo PUBLIC_IP=1.2.3.4 TURN_MAX_PORT=49163 ./install-relay.sh   fixed address, few ports
#   sudo ./install-relay.sh uninstall   remove the Lumen services
# Uses its own config and services, so an existing coturn setup file is not overwritten.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Run with sudo."; exit 1; }
# An update keeps the address and port range chosen last time.
TURN_MAX_PORT="${TURN_MAX_PORT:-$(sed -n 's/^max-port=//p' /etc/lumen/turnserver.conf 2>/dev/null || true)}"
TURN_MAX_PORT="${TURN_MAX_PORT:-49660}"
TURN_MIN_PORT="${TURN_MIN_PORT:-$(sed -n 's/^min-port=//p' /etc/lumen/turnserver.conf 2>/dev/null || true)}"
TURN_MIN_PORT="${TURN_MIN_PORT:-49160}"
PUBLIC_IP="${PUBLIC_IP:-$(sed -n 's/^TURN_HOST=//p' /etc/lumen/relay.env 2>/dev/null || true)}"
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${1:-}" == "uninstall" ]]; then
  systemctl disable --now lumen-relay lumen-turn 2>/dev/null || true
  rm -rf /etc/systemd/system/lumen-relay.service /etc/systemd/system/lumen-turn.service /opt/lumen /etc/lumen
  systemctl daemon-reload
  echo "Lumen relay removed."
  exit 0
fi

[[ -x "$HERE/Lumen-Relay" ]] || { echo "Lumen-Relay must be next to this script."; exit 1; }

if ! command -v turnserver >/dev/null; then
  command -v apt-get >/dev/null || { echo "Install the 'coturn' package, then run this again."; exit 1; }
  apt-get update && apt-get install -y coturn curl openssl
  systemctl disable --now coturn 2>/dev/null || true
fi
if ss -lnu 2>/dev/null | grep -qE '[:.]3478 ' && ! systemctl is-active --quiet lumen-turn; then
  echo "UDP port 3478 is already in use (another TURN server?). Stop it first."
  exit 1
fi

PUBLIC_IP="${PUBLIC_IP:-$(curl -4 -fsS https://api.ipify.org)}"
LOCAL_IP="$(ip -4 route get 1.1.1.1 | awk '{for (i=1;i<NF;i++) if ($i=="src") print $(i+1)}')"

install -d /opt/lumen /etc/lumen
systemctl stop lumen-relay 2>/dev/null || true
install -m 755 "$HERE/Lumen-Relay" /opt/lumen/Lumen-Relay

# Keep existing secrets on update.
if [[ -f /etc/lumen/relay.env ]]; then
  SECRET="$(sed -n 's/^TURN_SHARED_SECRET=//p' /etc/lumen/relay.env)"
else
  SECRET="$(openssl rand -hex 32)"
  cat > /etc/lumen/relay.env <<ENV
TURN_HOST=$PUBLIC_IP
TURN_SHARED_SECRET=$SECRET
RELAY_PORT=8787
# Set to 1 to send every stream through this server (useful for testing relaying).
FORCE_MEDIA_RELAY=0
ENV
fi
sed -i "s/^TURN_HOST=.*/TURN_HOST=$PUBLIC_IP/" /etc/lumen/relay.env
chmod 600 /etc/lumen/relay.env

{
  cat <<CONF
listening-port=3478
fingerprint
use-auth-secret
static-auth-secret=$SECRET
realm=lumen
min-port=$TURN_MIN_PORT
max-port=$TURN_MAX_PORT
# One thread per CPU core (the default) exceeds the thread limit of many VPS containers.
relay-threads=2
no-cli
no-tls
no-dtls
no-multicast-peers
max-bps=8000000
user-quota=8
total-quota=200
denied-peer-ip=0.0.0.0-0.255.255.255
denied-peer-ip=10.0.0.0-10.255.255.255
denied-peer-ip=100.64.0.0-100.127.255.255
denied-peer-ip=127.0.0.0-127.255.255.255
denied-peer-ip=169.254.0.0-169.254.255.255
denied-peer-ip=172.16.0.0-172.31.255.255
denied-peer-ip=192.168.0.0-192.168.255.255
denied-peer-ip=::1
denied-peer-ip=fc00::-fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff
denied-peer-ip=fe80::-febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff
CONF
  # Clouds that NAT the public address need to be told about it.
  [[ "$LOCAL_IP" != "$PUBLIC_IP" ]] && echo "external-ip=$PUBLIC_IP/$LOCAL_IP"
} > /etc/lumen/turnserver.conf
# The TURN service runs unprivileged and only it needs to read this file.
id turnserver >/dev/null 2>&1 && TURN_USER=turnserver || TURN_USER=nobody
chown "$TURN_USER" /etc/lumen/turnserver.conf
chmod 600 /etc/lumen/turnserver.conf

cat > /etc/systemd/system/lumen-turn.service <<UNIT
[Unit]
Description=Lumen TURN server
After=network-online.target
Wants=network-online.target
[Service]
User=$TURN_USER
ExecStart=$(command -v turnserver) -c /etc/lumen/turnserver.conf --log-file=stdout --pidfile=
Restart=always
[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/lumen-relay.service <<UNIT
[Unit]
Description=Lumen relay
After=network-online.target
Wants=network-online.target
[Service]
DynamicUser=yes
EnvironmentFile=/etc/lumen/relay.env
ExecStart=/opt/lumen/Lumen-Relay
Restart=always
[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable lumen-turn lumen-relay
systemctl reset-failed lumen-turn lumen-relay 2>/dev/null || true
systemctl restart lumen-turn lumen-relay
sleep 3
# is-active with two names succeeds if either runs, so check each.
for service in lumen-turn lumen-relay; do
  systemctl is-active --quiet "$service" || { journalctl -u "$service" -n 30 --no-pager; echo "$service failed to start."; exit 1; }
done

cat <<DONE

Lumen relay is running.

  In Lumen on BOTH computers: Settings > My own relay > http://$PUBLIC_IP:8787

Open these ports in your VPS firewall:
  TCP 8787, TCP+UDP 3478, UDP $TURN_MIN_PORT-$TURN_MAX_PORT

Sessions are encrypted end to end between your computers. HTTPS is only needed for the browser viewer.
DONE
