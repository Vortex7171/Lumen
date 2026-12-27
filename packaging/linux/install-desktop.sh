#!/bin/sh
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"

install -Dm644 "$ROOT_DIR/lumen/static/lumen-mark.svg" \
  "$DATA_HOME/icons/hicolor/scalable/apps/lumen.svg"
install -Dm644 "$ROOT_DIR/packaging/linux/lumen.desktop" \
  "$DATA_HOME/applications/lumen.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi

printf '%s\n' "Lumen launcher installed for the current user."
printf '%s\n' "Install the Python package with its desktop extra so the 'lumen-desktop' command is available."
