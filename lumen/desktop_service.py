from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import socket
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import __version__
from .capture import media_capabilities
from .config import DEFAULT_HOST_PORT, HostConfig, user_config_dir
from .host import _address_url, _lan_addresses, create_host_app


@dataclass(frozen=True)
class SavedDevice:
    device_id: str
    name: str
    address: str
    host_id: str = ""


class DeviceStore:
    """The desktop library. Pairing tokens remain in the streaming client's private profile."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / "devices.json"

    def list(self) -> list[SavedDevice]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read the Lumen device library: {exc}") from exc
        if not isinstance(payload, dict):
            raise TypeError("The Lumen device library has an invalid format.")
        entries = payload.get("devices", [])
        if not isinstance(entries, list):
            raise TypeError("The Lumen device library contains an invalid devices list.")
        devices: list[SavedDevice] = []
        for item in entries:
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

    def save(self, devices: list[SavedDevice]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "devices": [asdict(device) for device in devices]}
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
        if not name:
            raise ValueError("Give this computer a name.")
        try:
            parsed = urlsplit(address)
            _ = parsed.port
        except ValueError as exc:
            raise ValueError("Enter a valid computer address, including a valid port.") from exc
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Use a complete http:// or https:// host or relay address.")
        if parsed.username or parsed.password:
            raise ValueError("Do not put usernames or passwords in a connection address.")
        if host_id and (not 6 <= len(host_id) <= 20 or not host_id.isalnum()):
            raise ValueError("The Host ID must be 6–20 letters or numbers.")

        devices = self.list()
        duplicate = next(
            (item for item in devices if item.address == address and item.host_id == host_id),
            None,
        )
        if duplicate:
            updated = SavedDevice(duplicate.device_id, name, address, host_id)
            self.save([updated if item.device_id == duplicate.device_id else item for item in devices])
            return updated

        device = SavedDevice(secrets.token_hex(8), name, address, host_id)
        self.save([*devices, device])
        return device

    def remove(self, device_id: str) -> None:
        self.save([device for device in self.list() if device.device_id != device_id])


DEFAULT_SETTINGS: dict[str, Any] = {
    "host_port": DEFAULT_HOST_PORT,
    "relay_url": "",
    "allow_input": False,
    "capture_audio": False,
    "video_encoder": "auto",
    "max_width": 1920,
}


class SettingsStore:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "desktop-settings.json"
        self.directory = directory

    def read(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return dict(DEFAULT_SETTINGS)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read Lumen settings: {exc}") from exc
        values = dict(DEFAULT_SETTINGS)
        if isinstance(payload, dict):
            for key in values:
                if key in payload:
                    values[key] = payload[key]
        return values

    def write(self, values: dict[str, Any]) -> dict[str, Any]:
        self.directory.mkdir(parents=True, exist_ok=True)
        merged = dict(DEFAULT_SETTINGS)
        merged.update(values)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        return merged


class SettingsPayload(BaseModel):
    host_port: int = Field(ge=1024, le=65535)
    relay_url: str = Field(default="", max_length=512)
    allow_input: bool = False
    capture_audio: bool = False
    video_encoder: str = Field(default="auto", pattern="^(auto|software|nvenc|qsv|amf|vaapi|videotoolbox)$")
    max_width: int = Field(default=1920, ge=1280, le=7680)


def normalize_relay_url(value: str) -> str:
    """Validate and normalize a user-supplied signalling/TURN relay URL."""
    relay = value.strip()
    if not relay:
        return ""
    try:
        parsed = urlsplit(relay)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid relay URL, including a valid port.") from exc
    if parsed.scheme.lower() not in {"http", "https", "ws", "wss"} or not parsed.hostname:
        raise ValueError("Relay URL must use http(s):// or ws(s):// and include a hostname.")
    if parsed.username or parsed.password:
        raise ValueError("Do not put usernames or passwords in the relay URL.")
    if parsed.fragment:
        raise ValueError("Relay URLs must not contain a fragment.")
    return relay.rstrip("/")


class DevicePayload(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    address: str = Field(min_length=8, max_length=512)
    host_id: str = Field(default="", max_length=20)


class HostController:
    def __init__(self, settings: SettingsStore) -> None:
        self.settings = settings
        self.server: Any = None
        self.thread: threading.Thread | None = None
        self.config: HostConfig | None = None
        self.runtime: Any = None
        self._lock = threading.RLock()

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.server is not None and self.thread and self.thread.is_alive():
                return self.snapshot()

            import uvicorn

            values = self.settings.read()
            relay_url = str(values.get("relay_url", "")).strip() or None
            config = HostConfig.from_env(
                bind="0.0.0.0",
                port=int(values["host_port"]),
                relay_url=relay_url,
                allow_input=bool(values["allow_input"]),
                capture_audio=bool(values["capture_audio"]),
                video_encoder=str(values["video_encoder"]),
                max_width=int(values["max_width"]),
            )
            host_app = create_host_app(config)
            self.runtime = host_app.state.runtime
            server = uvicorn.Server(
                uvicorn.Config(
                    host_app,
                    host=config.bind,
                    port=config.port,
                    log_level="warning",
                    access_log=False,
                    log_config=None,
                )
            )
            errors: list[BaseException] = []

            def serve() -> None:
                try:
                    server.run()
                except (OSError, RuntimeError, ValueError) as exc:
                    errors.append(exc)

            thread = threading.Thread(target=serve, name="LumenHost", daemon=True)
            thread.start()
            deadline = time.monotonic() + 8.0
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                server.should_exit = True
                thread.join(timeout=1.5)
                self.runtime = None
                detail = str(errors[-1]) if errors else "The host server exited before becoming ready."
                raise RuntimeError(
                    f"Hosting could not start on port {config.port}. {detail} "
                    "Check whether another app is using that port."
                )
            self.config = config
            self.server = server
            self.thread = thread
            return self.snapshot()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if self.server is not None:
                self.server.should_exit = True
            if self.thread and self.thread.is_alive():
                self.thread.join(timeout=3.0)
            self.server = None
            self.thread = None
            self.config = None
            self.runtime = None
            return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            config = self.config
            if config is None:
                return {
                    "running": False,
                    "host_id": "",
                    "pairing_code": "",
                    "urls": [],
                    "trusted_devices": [],
                }
            urls = [_address_url("127.0.0.1", config.port)]
            urls.extend(_address_url(address, config.port) for address in _lan_addresses())
            if config.relay_url:
                urls.append(config.relay_url)
            trusted = self.runtime.trust_store.list_devices() if self.runtime else []
            return {
                "running": True,
                "host_id": config.host_id,
                "pairing_code": config.access_code,
                "urls": urls,
                "relay_url": config.relay_url or "",
                "trusted_devices": trusted,
            }

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            if self.runtime is None:
                raise RuntimeError("Start hosting before managing trusted devices.")
            return bool(self.runtime.trust_store.revoke(device_id))


def create_app(token: str | None = None, config_dir: Path | None = None) -> FastAPI:
    auth_token = token or os.environ.get("LUMEN_DESKTOP_TOKEN", "")
    if len(auth_token) < 32:
        raise RuntimeError("The local desktop service requires a private launch token.")
    directory = config_dir or user_config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    devices = DeviceStore(directory)
    settings = SettingsStore(directory)
    host = HostController(settings)

    app = FastAPI(title="Lumen Desktop Service", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.devices = devices
    app.state.settings = settings
    app.state.host = host

    @app.middleware("http")
    async def local_auth(request: Request, call_next):
        supplied = request.headers.get("x-lumen-token", "")
        if not secrets.compare_digest(auth_token, supplied):
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)

    @app.get("/api/desktop/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "lumen-desktop", "version": __version__}

    @app.get("/api/desktop/devices")
    def list_devices() -> list[dict[str, Any]]:
        try:
            return [asdict(device) for device in devices.list()]
        except (RuntimeError, TypeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/desktop/devices", status_code=201)
    def add_device(payload: DevicePayload) -> dict[str, Any]:
        try:
            return asdict(devices.add(payload.name, payload.address, payload.host_id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.delete("/api/desktop/devices/{device_id}")
    def remove_device(device_id: str) -> dict[str, bool]:
        devices.remove(device_id)
        return {"removed": True}

    @app.get("/api/desktop/settings")
    def get_settings() -> dict[str, Any]:
        return settings.read()

    @app.put("/api/desktop/settings")
    def put_settings(payload: SettingsPayload) -> dict[str, Any]:
        values = payload.model_dump()
        try:
            values["relay_url"] = normalize_relay_url(values["relay_url"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            return settings.write(values)
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/desktop/host")
    def host_status() -> dict[str, Any]:
        return host.snapshot()

    @app.post("/api/desktop/host/start")
    def start_host() -> dict[str, Any]:
        try:
            return host.start()
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/desktop/host/stop")
    def stop_host() -> dict[str, Any]:
        return host.stop()

    @app.delete("/api/desktop/host/trusted/{device_id}")
    def revoke_device(device_id: str) -> dict[str, bool]:
        try:
            return {"revoked": host.revoke(device_id)}
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/desktop/media")
    def media_check() -> dict[str, Any]:
        try:
            return media_capabilities()
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Lumen's private local desktop control service")
    parser.parse_args()
    token = os.environ.get("LUMEN_DESKTOP_TOKEN", "")
    app = create_app(token=token)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = int(listener.getsockname()[1])

    import uvicorn

    print(f"LUMEN_DESKTOP_READY:{json.dumps({'port': port})}", flush=True)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
            log_config=None,
        )
    )
    try:
        asyncio.run(server.serve(sockets=[listener]))
    finally:
        listener.close()


if __name__ == "__main__":
    main()
