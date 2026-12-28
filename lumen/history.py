"""Who connected to this computer, and when. Kept locally; the last 200 sessions."""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

LIMIT = 200
_LOCK = threading.Lock()


class ConnectionHistory:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "history.json"

    def entries(self) -> list[dict[str, Any]]:
        """Newest first."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    def _save(self, entries: list[dict[str, Any]]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(entries[:LIMIT]), encoding="utf-8")
            if os.name != "nt":
                temporary.chmod(0o600)
            temporary.replace(self.path)
        except OSError:
            pass  # history must never stop a session

    def start(self, device_id: str, name: str, how: str) -> str:
        entry_id = secrets.token_hex(8)
        with _LOCK:
            self._save([
                {"id": entry_id, "device_id": device_id, "name": name.strip()[:64] or "Lumen device",
                 "how": how, "started": int(time.time()), "ended": None},
                *self.entries(),
            ])
        return entry_id

    def end(self, entry_id: str) -> None:
        with _LOCK:
            entries = self.entries()
            for item in entries:
                if item.get("id") == entry_id:
                    item["ended"] = int(time.time())
            self._save(entries)

    def clear(self) -> None:
        with _LOCK:
            self._save([])
