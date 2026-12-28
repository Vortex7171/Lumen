#!/bin/sh
set -eu
: "${TURN_SHARED_SECRET:?Set TURN_SHARED_SECRET in deploy/.env}"
: "${TURN_REALM:=lumen}"
: "${TURN_PORT:=3478}"
: "${TURN_MIN_PORT:=49160}"
: "${TURN_MAX_PORT:=49660}"
set -- -n \
  --log-file=stdout \
  --fingerprint \
  --use-auth-secret \
  "--static-auth-secret=${TURN_SHARED_SECRET}" \
  "--realm=${TURN_REALM}" \
  "--listening-port=${TURN_PORT}" \
  "--min-port=${TURN_MIN_PORT}" \
  "--max-port=${TURN_MAX_PORT}" \
  --no-cli \
  --no-tls \
  --no-dtls \
  --no-multicast-peers \
  "--max-bps=${TURN_MAX_BPS:-8000000}" \
  "--user-quota=${TURN_USER_QUOTA:-8}" \
  "--total-quota=${TURN_TOTAL_QUOTA:-200}"
# A public relay must not be usable to reach the server's own or private networks.
if [ "${TURN_ALLOW_PRIVATE_PEERS:-0}" != "1" ]; then
  for range in 0.0.0.0-0.255.255.255 10.0.0.0-10.255.255.255 100.64.0.0-100.127.255.255 \
    127.0.0.0-127.255.255.255 169.254.0.0-169.254.255.255 172.16.0.0-172.31.255.255 \
    192.168.0.0-192.168.255.255 ::1 fc00::-fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff \
    fe80::-febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff; do
    set -- "$@" "--denied-peer-ip=${range}"
  done
fi
if [ -n "${TURN_EXTERNAL_IP:-}" ]; then
  set -- "$@" "--external-ip=${TURN_EXTERNAL_IP}"
fi
exec turnserver "$@"
