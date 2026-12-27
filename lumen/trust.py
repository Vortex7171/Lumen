from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from .config import user_config_dir


def valid_device_id(value: str) -> bool:
    return (
        8 <= len(value) <= 80
        and all(char.isalnum() or char in "-_" for char in value)
    )


class DeviceTrustStore:
    """Stores each paired device's key, in a file only this user can read."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or user_config_dir()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "trusted-devices.json"
        self._devices: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError):
            # Do not silently overwrite an unreadable trust database.
            raise RuntimeError(f"Could not read Lumen trusted-device database: {self.path}")
        if not isinstance(data, dict):
            raise TypeError("The Lumen trusted-device database has an invalid format.")
        devices = data.get("devices", {})
        if not isinstance(devices, dict):
            raise TypeError("The Lumen trusted-device database has an invalid device list.")
        self._devices = {
            key: value
            for key, value in devices.items()
            if valid_device_id(key)
            and isinstance(value, dict)
            and isinstance(value.get("key"), str)
        }

    def _save(self) -> None:
        payload = {"version": 1, "devices": self._devices}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def add(self, device_id: str, name: str, key: bytes) -> None:
        if not valid_device_id(device_id):
            raise ValueError("Invalid device ID.")
        with self._lock:
            self._devices[device_id] = {
                "name": (name.strip()[:64] or "Lumen device"),
                "key": key.hex(),
                "paired_at": int(time.time()),
            }
            self._save()

    def key_for(self, device_id: str) -> bytes | None:
        with self._lock:
            entry = self._devices.get(device_id)
        return bytes.fromhex(entry["key"]) if entry else None

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            result = []
            for device_id, entry in self._devices.items():
                result.append(
                    {
                        "device_id": device_id,
                        "name": entry.get("name", "Lumen device"),
                        "paired_at": entry.get("paired_at", 0),
                    }
                )
            return sorted(result, key=lambda item: (item["name"].casefold(), item["device_id"]))

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            removed = self._devices.pop(device_id, None) is not None
            if removed:
                self._save()
            return removed
