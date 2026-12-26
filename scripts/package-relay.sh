#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/dist/relay-bundle}"
rm -rf "$OUT"
mkdir -p "$OUT/deploy" "$OUT/lumen"
cp "$ROOT/Dockerfile" "$ROOT/requirements-relay.txt" "$ROOT/README.md" "$OUT/"
cp "$ROOT/deploy/docker-compose.yml" "$ROOT/deploy/Caddyfile" "$ROOT/deploy/turn-entrypoint.sh" "$ROOT/deploy/.env.example" "$OUT/deploy/"
cp "$ROOT/lumen/"*.py "$OUT/lumen/"
cp -R "$ROOT/lumen/static" "$OUT/lumen/"
cd "$(dirname "$OUT")"
base="$(basename "$OUT")"
tar -czf "Lumen-self-hosted-relay.tar.gz" "$base"
printf 'Created %s\n' "$(pwd)/Lumen-self-hosted-relay.tar.gz"
