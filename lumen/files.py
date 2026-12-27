"""Receive files dropped onto the viewer. Only used when the host allows remote control."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 8 * 1024**3
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)


def safe_name(name: str) -> str:
    """A bare file name that is valid on Windows and Linux and cannot leave the folder."""
    name = re.split(r"[\\/]", name)[-1]
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "_", name).strip(" .")[:150] or "file"
    return "_" + name if _RESERVED.match(name) else name


def downloads_dir() -> Path:
    return Path.home() / "Downloads" / "Lumen"


class FileReceiver:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or downloads_dir()
        self.handle: Any = None
        self.path: Path | None = None
        self.name = ""
        self.size = 0
        self.received = 0

    def message(self, data: str | bytes) -> dict[str, Any] | None:
        """Handle one message, returning a reply for the viewer when there is news."""
        try:
            if isinstance(data, bytes):
                return self._chunk(data)
            packet = json.loads(data)
            if packet.get("event") == "start":
                return self._start(str(packet.get("name", "")), int(packet.get("size", -1)))
            if packet.get("event") == "cancel":
                self.close()
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.close()
            return {"type": "file_error", "message": str(exc)[:160]}
        return None

    def _start(self, name: str, size: int) -> dict[str, Any] | None:
        self.close()
        if not 0 <= size <= MAX_FILE_BYTES:
            raise ValueError("That file is too large to send.")
        self.name, self.size, self.received = safe_name(name), size, 0
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / (self.name + ".part")
        self.handle = self.path.open("wb")
        return self._finish() if size == 0 else None

    def _chunk(self, data: bytes) -> dict[str, Any] | None:
        if self.handle is None:
            return None
        self.received += len(data)
        if self.received > self.size:
            raise ValueError("The file was longer than announced.")
        self.handle.write(data)
        return self._finish() if self.received == self.size else None

    def _finish(self) -> dict[str, Any]:
        self.handle.close()
        self.handle = None
        target = self.directory / self.name
        stem, suffix, number = target.stem, target.suffix, 1
        # Never overwrite something already there.
        while target.exists():
            number += 1
            target = self.directory / f"{stem} ({number}){suffix}"
        self.path.rename(target)
        return {"type": "file_done", "name": target.name, "folder": str(self.directory)}

    def close(self) -> None:
        """Throw away a transfer that did not finish."""
        if self.handle is not None:
            self.handle.close()
            self.handle = None
            self.path.unlink(missing_ok=True)
