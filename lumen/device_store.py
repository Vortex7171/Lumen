from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

from .config import user_config_dir


@dataclass(frozen=True)
class SavedDevice:
    device_id: str
    name: str
    address: str
    host_id: str = ""


class DeviceStore:
    """Atomic, private local store for the user's saved computers."""

    def __init__(self) -> None:
        self.path = user_config_dir() / "devices.json"

    def list(self) -> list[SavedDevice]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read the Lumen device library: {exc}") from exc

        raw_devices = data.get("devices", []) if isinstance(data, dict) else []
        devices: list[SavedDevice] = []
        for item in raw_devices:
            if not isinstance(item, dict):
                continue
            try:
                devices.append(
                    SavedDevice(
                        device_id=str(item["device_id"]),
                        name=str(item["name"]),
                        address=str(item["address"]),
                        host_id=str(item.get("host_id", "")),
                    )
                )
            except KeyError:
                continue
        return devices

    def _save(self, devices: list[SavedDevice]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "devices": [asdict(item) for item in devices]}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def add(self, name: str, address: str, host_id: str = "") -> SavedDevice:
        name = name.strip()[:64]
        address = address.strip().rstrip("/")
        host_id = host_id.strip().lower()
        parsed = urlsplit(address)

        if not name:
            raise ValueError("Give this computer a name.")
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Enter a full address beginning with http:// or https://.")
        if parsed.username or parsed.password:
            raise ValueError("Do not put usernames or passwords in a connection address.")
        if parsed.hostname is None:
            raise ValueError("Enter a valid host address.")
        if host_id and (not 6 <= len(host_id) <= 20 or not host_id.isalnum()):
            raise ValueError("The host ID must be 6–20 letters or numbers.")

        devices = self.list()
        duplicate = next(
            (item for item in devices if item.address == address and item.host_id == host_id),
            None,
        )
        if duplicate:
            updated = SavedDevice(duplicate.device_id, name, address, host_id)
            self._save([updated if item.device_id == duplicate.device_id else item for item in devices])
            return updated

        device = SavedDevice(secrets.token_hex(8), name, address, host_id)
        self._save([*devices, device])
        return device

    def remove(self, device_id: str) -> None:
        self._save([item for item in self.list() if item.device_id != device_id])
