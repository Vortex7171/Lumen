#!/bin/sh
set -eu
: "${TURN_SHARED_SECRET:?Set TURN_SHARED_SECRET in deploy/.env}"
: "${TURN_REALM:=lumen}"
: "${TURN_PORT:=3478}"
: "${TURN_MIN_PORT:=49160}"
: "${TURN_MAX_PORT:=49200}"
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
  --no-dtls
if [ -n "${TURN_EXTERNAL_IP:-}" ]; then
  set -- "$@" "--external-ip=${TURN_EXTERNAL_IP}"
fi
exec turnserver "$@"
