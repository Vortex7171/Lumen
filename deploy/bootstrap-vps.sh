#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Docker Engine and the Docker Compose plugin are required."
  echo "Install Docker for your Linux VPS, then run this script again."
  exit 1
fi

if [[ -e .env ]]; then
  echo "deploy/.env already exists; refusing to overwrite your configuration."
  echo "Review it, then run: docker compose up -d --build"
  exit 1
fi

read -r -p "Relay hostname (leave blank if you do not own a domain): " DOMAIN
if [[ -z "$DOMAIN" ]]; then
  # sslip.io resolves a name such as 203-0-113-5.sslip.io to that IP, so HTTPS still works.
  PUBLIC_IP="$(curl -4 -fsS https://api.ipify.org)"
  DOMAIN="${PUBLIC_IP//./-}.sslip.io"
  echo "Using $DOMAIN"
fi
DOMAIN="${DOMAIN,,}"
if [[ ! "$DOMAIN" =~ ^[a-z0-9.-]+$ || "$DOMAIN" == .* || "$DOMAIN" == *. ]]; then
  echo "Enter a valid DNS hostname."
  exit 1
fi

if command -v openssl >/dev/null 2>&1; then
  TURN_SECRET="$(openssl rand -hex 32)"
  RELAY_PEPPER="$(openssl rand -hex 32)"
else
  TURN_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  RELAY_PEPPER="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
fi

umask 077
cat > .env <<EOF
DOMAIN=$DOMAIN
TURN_HOST=$DOMAIN
TURN_PORT=3478
TURN_REALM=lumen
TURN_SHARED_SECRET=$TURN_SECRET
RELAY_CODE_PEPPER=$RELAY_PEPPER
TURN_MIN_PORT=49160
TURN_MAX_PORT=49660
TURN_CREDENTIAL_TTL=3600
STUN_URLS=stun:stun.cloudflare.com:3478,stun:stun.l.google.com:19302
MAX_HOSTS=10000
FORCE_MEDIA_RELAY=0
TURN_EXTERNAL_IP=
EOF
chmod 600 .env

echo "Created deploy/.env with private random secrets."
echo "Before continuing, make sure the DNS A record for $DOMAIN points to this VPS."
echo "Add an AAAA record only when this VPS has working public IPv6."
echo
echo "Required inbound firewall ports:"
echo "  TCP 80,443       HTTPS signalling and certificate validation"
echo "  UDP/TCP 3478     TURN control"
echo "  UDP 49160-49660  TURN media relay range"
echo "  TCP 22           SSH (keep your existing SSH rule)"
echo
docker compose config >/dev/null
docker compose up -d --build
echo
echo "Lumen VPS services started. Check status with: docker compose ps"
echo "Health endpoint: https://$DOMAIN/api/health"
