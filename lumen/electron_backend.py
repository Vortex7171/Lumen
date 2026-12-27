from __future__ import annotations

import hmac
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from . import __version__
from .capture import media_capabilities
from .config import HostConfig, user_config_dir
from .device_store import DeviceStore
from .host import _address_url, _lan_addresses, create_host_app


class BackendState:
    def __init__(self) -> None:
        self.server: Any = None
        self.thread: threading.Thread | None = None
        self.config: HostConfig | None = None
        self.runtime: Any = None
        self.error: str | None = None
        self.started_at: float | None = None
        self.lock = threading.RLock()

    def start_host(self, values: dict[str, Any]) -> dict[str, Any]:
        import uvicorn

        with self.lock:
            if self.server is not None and self.server.started:
                return self.host_info()

            port = int(values.get("port", 47821))
            if not 1024 <= port <= 65535:
                raise ValueError("Host port must be between 1024 and 65535.")
            encoder = str(values.get("video_encoder", "auto")).lower()
            if encoder not in {"auto", "nvenc", "qsv", "amf", "vaapi", "videotoolbox", "software"}:
                raise ValueError("Choose a supported video encoder.")

            relay_url = str(values.get("relay_url", "")).strip() or None
            if relay_url and not relay_url.startswith(("https://", "http://", "wss://", "ws://")):
                raise ValueError("Relay address must begin with https:// or wss://.")

            config = HostConfig.from_env(
                bind="0.0.0.0",
                port=port,
                relay_url=relay_url,
                allow_input=bool(values.get("allow_input", False)),
                capture_audio=bool(values.get("capture_audio", False)),
                video_encoder=encoder,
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

            def run_server() -> None:
                try:
                    server.run()
                except (OSError, RuntimeError, ValueError) as exc:
                    errors.append(exc)

            thread = threading.Thread(target=run_server, name="LumenHost", daemon=True)
            thread.start()
            deadline = time.monotonic() + 8
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)

            if not server.started:
                server.should_exit = True
                thread.join(timeout=2)
                self.runtime = None
                detail = str(errors[-1]) if errors else "The host service did not become ready."
                raise RuntimeError(
                    f"Could not start hosting on port {config.port}. {detail} "
                    "Check whether another application is using that port."
                )

            self.server = server
            self.thread = thread
            self.config = config
            self.started_at = time.time()
            self.error = None
            return self.host_info()

    def stop_host(self) -> None:
        with self.lock:
            server, thread = self.server, self.thread
            if server is not None:
                server.should_exit = True
        if thread and thread.is_alive():
            thread.join(timeout=3)
        with self.lock:
            self.server = None
            self.thread = None
            self.config = None
            self.runtime = None
            self.started_at = None

    def host_info(self) -> dict[str, Any]:
        config = self.config
        if config is None:
            return {"running": False}
        addresses = _lan_addresses()
        return {
            "running": bool(self.server and self.server.started),
            "name": config.name,
            "host_id": config.host_id,
            "access_code": config.access_code,
            "port": config.port,
            "relay_url": config.relay_url or "",
            "urls": ["http://127.0.0.1:" + str(config.port)]
            + [_address_url(address, config.port) for address in addresses],
            "allow_input": config.allow_input,
            "capture_audio": config.capture_audio,
            "video_encoder": config.video_encoder,
            "trusted_devices": self.trusted_devices(),
            "uptime_seconds": int(time.time() - self.started_at) if self.started_at else 0,
        }

    def trusted_devices(self) -> list[dict[str, Any]]:
        if self.runtime is None:
            return []
        return list(self.runtime.trust_store.list_devices())


def _settings_path() -> Path:
    return user_config_dir() / "electron-settings.json"


def _read_settings() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "port": 47821,
        "relay_url": os.getenv("LUMEN_RELAY_URL", ""),
        "allow_input": False,
        "capture_audio": False,
        "video_encoder": "auto",
    }
    try:
        saved = json.loads(_settings_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defaults
    except (OSError, json.JSONDecodeError):
        return defaults
    if isinstance(saved, dict):
        defaults.update({key: saved[key] for key in defaults if key in saved})
    return defaults


def _write_settings(values: dict[str, Any]) -> dict[str, Any]:
    current = _read_settings()
    for key in ("port", "relay_url", "allow_input", "capture_audio", "video_encoder"):
        if key in values:
            current[key] = values[key]
    current["port"] = int(current["port"])
    if not 1024 <= current["port"] <= 65535:
        raise ValueError("Host port must be between 1024 and 65535.")
    current["relay_url"] = str(current["relay_url"]).strip()
    if current["relay_url"] and not current["relay_url"].startswith(("https://", "http://", "wss://", "ws://")):
        raise ValueError("Relay address must begin with https:// or wss://.")
    if current["video_encoder"] not in {"auto", "nvenc", "qsv", "amf", "vaapi", "videotoolbox", "software"}:
        raise ValueError("Choose a supported video encoder.")
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, indent=2), encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return current


def create_app() -> FastAPI:
    token = os.getenv("LUMEN_BRIDGE_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("LUMEN_BRIDGE_TOKEN must contain at least 32 characters.")

    state = BackendState()
    devices = DeviceStore()
    app = FastAPI(title="Lumen desktop backend", version=__version__)
    app.state.backend = state

    @app.middleware("http")
    async def require_local_token(request: Request, call_next):
        supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(token, supplied):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized local desktop request."})
        return await call_next(request)

    @app.get("/api/v1/health")
    async def health():
        return {"ok": True, "version": __version__}

    @app.get("/api/v1/status")
    async def status():
        return {
            "version": __version__,
            "host_running": bool(state.server and state.server.started),
            "host": state.host_info(),
            "addresses": _lan_addresses(),
        }

    @app.get("/api/v1/devices")
    async def list_devices():
        return {"devices": [item.__dict__ for item in devices.list()]}

    @app.post("/api/v1/devices")
    async def add_device(payload: dict[str, Any]):
        try:
            item = devices.add(
                str(payload.get("name", "")),
                str(payload.get("address", "")),
                str(payload.get("host_id", "")),
            )
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"device": item.__dict__}

    @app.delete("/api/v1/devices/{device_id}")
    async def remove_device(device_id: str):
        devices.remove(device_id)
        return {"ok": True}

    @app.get("/api/v1/settings")
    async def get_settings():
        return _read_settings()

    @app.put("/api/v1/settings")
    async def save_settings(payload: dict[str, Any]):
        try:
            return _write_settings(payload)
        except (TypeError, ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/host/start")
    async def start_host(payload: dict[str, Any]):
        values = _read_settings()
        values.update(payload)
        try:
            result = state.start_host(values)
            return {"host": result}
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/host/stop")
    async def stop_host():
        state.stop_host()
        return {"host": {"running": False}}

    @app.delete("/api/v1/host/trusted/{device_id}")
    async def revoke_device(device_id: str):
        if state.runtime is None:
            raise HTTPException(status_code=409, detail="Hosting is not running.")
        state.runtime.trust_store.revoke(device_id)
        return {"devices": state.trusted_devices()}

    @app.get("/api/v1/media-capabilities")
    async def get_media_capabilities():
        return media_capabilities()

    @app.on_event("shutdown")
    async def stop_running_host():
        state.stop_host()

    return app


def main() -> None:
    import uvicorn

    app = create_app()
    uvicorn.run(
        app,
        host=os.getenv("LUMEN_BRIDGE_HOST", "127.0.0.1"),
        port=int(os.getenv("LUMEN_BRIDGE_PORT", "47822")),
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
