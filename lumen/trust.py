from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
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
    """Stores per-device token digests, never the bearer tokens themselves."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or user_config_dir()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "trusted-devices.json"
        self.key_path = self.directory / "device-trust.key"
        self._key = self._load_or_create_key()
        self._devices: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._load()

    def _load_or_create_key(self) -> bytes:
        try:
            value = self.key_path.read_bytes()
            if len(value) == 32:
                return value
        except OSError:
            pass

        value = secrets.token_bytes(32)
        try:
            descriptor = os.open(self.key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            existing = self.key_path.read_bytes()
            if len(existing) != 32:
                raise RuntimeError("The Lumen device-trust key is invalid; back it up before replacing it.")
            return existing
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        return value

    def _digest(self, token: str) -> str:
        return hmac.new(self._key, token.encode("utf-8"), hashlib.sha256).hexdigest()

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
            and isinstance(value.get("token_hash"), str)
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

    def pair(self, device_id: str, name: str) -> str:
        if not valid_device_id(device_id):
            raise ValueError("Invalid device ID.")
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._devices[device_id] = {
                "name": (name.strip()[:64] or "Lumen device"),
                "token_hash": self._digest(token),
                "paired_at": int(time.time()),
            }
            self._save()
        return token

    def is_trusted(self, device_id: str, token: str) -> bool:
        if not valid_device_id(device_id) or not isinstance(token, str) or not 32 <= len(token) <= 256:
            return False
        with self._lock:
            entry = self._devices.get(device_id)
            if entry is None:
                return False
            return hmac.compare_digest(entry["token_hash"], self._digest(token))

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
