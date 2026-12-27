from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import RelayConfig
from .host import add_asset_route
from .ice import ice_server_payload
from .security import (
    code_digest,
    new_peer_id,
    normalize_code,
    secure_equal,
    valid_access_code,
    valid_host_id,
)
from .trust import valid_device_id

logger = logging.getLogger("lumen.relay")
STATIC_DIR = Path(__file__).resolve().parent / "static"


@dataclass
class HostEntry:
    websocket: WebSocket
    host_id: str
    name: str
    access_digest: bytes
    connected_at: float
    active_peer: str | None = None
    send_lock: asyncio.Lock | None = None

    async def send(self, payload: dict[str, Any]) -> None:
        if self.send_lock is None:
            self.send_lock = asyncio.Lock()
        async with self.send_lock:
            await self.websocket.send_json(payload)


@dataclass
class ClientEntry:
    websocket: WebSocket
    peer_id: str
    host_id: str
    connected_at: float
    send_lock: asyncio.Lock | None = None

    async def send(self, payload: dict[str, Any]) -> None:
        if self.send_lock is None:
            self.send_lock = asyncio.Lock()
        async with self.send_lock:
            await self.websocket.send_json(payload)


class RelayRuntime:
    def __init__(self, config: RelayConfig) -> None:
        self.config = config
        self.hosts: dict[str, HostEntry] = {}
        self.clients: dict[str, ClientEntry] = {}
        self.lock = asyncio.Lock()
        self.pepper = os.getenv("RELAY_CODE_PEPPER", "").encode("utf-8") or secrets.token_bytes(32)
        self.failed_joins: dict[str, list[float]] = {}

    def _allowed_join_attempt(self, address: str) -> bool:
        now = time.monotonic()
        # Expire address buckets periodically so random source addresses cannot
        # grow this in-memory rate-limit table without bound.
        if len(self.failed_joins) > 2048:
            self.failed_joins = {
                key: [stamp for stamp in stamps if now - stamp < 60]
                for key, stamps in self.failed_joins.items()
                if any(now - stamp < 60 for stamp in stamps)
            }
        attempts = [stamp for stamp in self.failed_joins.get(address, []) if now - stamp < 60]
        self.failed_joins[address] = attempts
        return len(attempts) < 12

    def _record_failed_join(self, address: str) -> None:
        self.failed_joins.setdefault(address, []).append(time.monotonic())

    async def disconnect_host(self, host_id: str, expected: HostEntry | None = None) -> None:
        async with self.lock:
            entry = self.hosts.get(host_id)
            if entry is None or (expected is not None and entry is not expected):
                return
            self.hosts.pop(host_id, None)
            peer_id = entry.active_peer
            client = self.clients.pop(peer_id, None) if peer_id else None
        if client:
            with suppress(Exception):
                await client.send({"type": "error", "message": "The host disconnected."})
                await client.websocket.close(code=1011)

    async def disconnect_client(self, peer_id: str, expected: ClientEntry | None = None) -> None:
        async with self.lock:
            entry = self.clients.get(peer_id)
            if entry is None or (expected is not None and entry is not expected):
                return
            self.clients.pop(peer_id, None)
            host = self.hosts.get(entry.host_id)
            if host and host.active_peer == peer_id:
                host.active_peer = None
        if host:
            with suppress(Exception):
                await host.send({"type": "peer_left", "peer_id": peer_id})

    async def host_socket(self, websocket: WebSocket) -> None:
        await websocket.accept()
        entry: HostEntry | None = None
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=12)
            if len(raw.encode("utf-8")) > self.config.max_message_bytes:
                await websocket.close(code=1009)
                return
            message = json.loads(raw)
            if message.get("op") != "register":
                await websocket.send_json({"type": "error", "message": "Expected host registration."})
                await websocket.close(code=1008)
                return
            host_id = str(message.get("host_id", ""))
            name = str(message.get("name", "Desktop")).strip()[:64] or "Desktop"
            access_code = normalize_code(str(message.get("access_code", "")))
            if not valid_host_id(host_id) or not valid_access_code(access_code):
                await websocket.send_json({"type": "error", "message": "Invalid host ID or access code format."})
                await websocket.close(code=1008)
                return
            async with self.lock:
                if host_id not in self.hosts and len(self.hosts) >= self.config.max_hosts:
                    await websocket.send_json({"type": "error", "message": "Relay host capacity reached."})
                    await websocket.close(code=1013)
                    return
                if host_id in self.hosts:
                    await websocket.send_json({"type": "error", "message": "This host ID is already connected."})
                    await websocket.close(code=1008)
                    return
                entry = HostEntry(
                    websocket=websocket,
                    host_id=host_id,
                    name=name,
                    access_digest=code_digest(access_code, self.pepper),
                    connected_at=time.time(),
                    send_lock=asyncio.Lock(),
                )
                self.hosts[host_id] = entry
            await websocket.send_json({"type": "registered", "host_id": host_id})
            logger.info("Host registered: %s (%s)", name, host_id)
            while True:
                raw = await websocket.receive_text()
                if len(raw.encode("utf-8")) > self.config.max_message_bytes:
                    await websocket.close(code=1009)
                    break
                packet = json.loads(raw)
                kind = packet.get("type")
                peer_id = str(packet.get("peer_id", ""))
                async with self.lock:
                    client = self.clients.get(peer_id) if entry.active_peer == peer_id else None
                if kind in {"offer", "error", "device_trusted"} and client:
                    # Only bounded session-description messages are forwarded; the relay never sees media.
                    await client.send(packet)
                elif kind == "peer_closed" and client:
                    await client.send({"type": "error", "message": "The host ended the session."})
                    await self.disconnect_client(peer_id, client)
        except WebSocketDisconnect:
            pass
        except TimeoutError:
            with suppress(Exception):
                await websocket.close(code=1008)
        except Exception as exc:  # noqa: BLE001 - keep malformed peer traffic from terminating the relay
            logger.info("Host websocket ended: %s", exc)
        finally:
            if entry:
                await self.disconnect_host(entry.host_id, entry)

    async def client_socket(self, websocket: WebSocket) -> None:
        await websocket.accept()
        entry: ClientEntry | None = None
        address = websocket.client.host if websocket.client else "unknown"
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=12)
            if len(raw.encode("utf-8")) > self.config.max_message_bytes:
                await websocket.close(code=1009)
                return
            packet = json.loads(raw)
            if packet.get("op") != "join":
                await websocket.send_json({"type": "error", "message": "Expected join request."})
                await websocket.close(code=1008)
                return
            host_id = str(packet.get("host_id", ""))
            access_code = normalize_code(str(packet.get("access_code", "")))
            device_token = str(packet.get("device_token", ""))
            device_id = str(packet.get("device_id", ""))
            device_name = str(packet.get("device_name", "Lumen device")).strip()[:64] or "Lumen device"
            has_token = 32 <= len(device_token) <= 256
            if not self._allowed_join_attempt(address):
                await websocket.send_json({"type": "error", "message": "Too many attempts. Try again in one minute."})
                await websocket.close(code=1008)
                return
            if (
                not valid_host_id(host_id)
                or not valid_device_id(device_id)
                or not (has_token or valid_access_code(access_code))
            ):
                self._record_failed_join(address)
                await websocket.send_json({"type": "error", "message": "Invalid host, device or pairing credentials."})
                await websocket.close(code=1008)
                return
            peer_id = new_peer_id()
            async with self.lock:
                host = self.hosts.get(host_id)
                if host is None:
                    self._record_failed_join(address)
                    await websocket.send_json({"type": "error", "message": "Host is offline or could not be found."})
                    await websocket.close(code=1008)
                    return
                if not has_token:
                    supplied = code_digest(access_code, self.pepper)
                    if not secure_equal(host.access_digest, supplied):
                        self._record_failed_join(address)
                        await websocket.send_json({"type": "error", "message": "Host not found or pairing code is incorrect."})
                        await websocket.close(code=1008)
                        return
                if host.active_peer:
                    await websocket.send_json({"type": "error", "message": "That computer is already in a session."})
                    await websocket.close(code=1013)
                    return
                entry = ClientEntry(websocket, peer_id, host_id, time.time(), asyncio.Lock())
                self.clients[peer_id] = entry
                host.active_peer = peer_id
            ice_servers = ice_server_payload(self.config, f"{host_id}-{peer_id}")
            force_media_relay = bool(
                self.config.force_media_relay
                and any(
                    str(url).lower().startswith(("turn:", "turns:"))
                    for server in ice_servers
                    for url in (server.get("urls") if isinstance(server.get("urls"), list) else [server.get("urls")])
                    if url
                )
            )
            await websocket.send_json({
                "type": "joined",
                "host_name": host.name,
                "peer_id": peer_id,
                "ice_servers": ice_servers,
                "force_media_relay": force_media_relay,
            })
            await host.send({
                "type": "peer_joined",
                "peer_id": peer_id,
                "ice_servers": ice_servers,
                "force_media_relay": force_media_relay,
                "device_id": device_id,
                "device_name": device_name,
                "device_token": device_token if has_token else "",
                "access_code": access_code if not has_token else "",
            })
            logger.info("Client joined host %s", host_id)
            while True:
                raw = await websocket.receive_text()
                if len(raw.encode("utf-8")) > self.config.max_message_bytes:
                    await websocket.close(code=1009)
                    break
                message = json.loads(raw)
                kind = message.get("type")
                async with self.lock:
                    current_host = self.hosts.get(host_id)
                    can_forward = current_host is host and host.active_peer == peer_id
                if kind == "answer" and can_forward:
                    await host.send({
                        "type": "answer",
                        "peer_id": peer_id,
                        "sdp": str(message.get("sdp", ""))[: self.config.max_message_bytes],
                        "sdp_type": "answer",
                    })
                elif kind == "close":
                    break
        except WebSocketDisconnect:
            pass
        except TimeoutError:
            with suppress(Exception):
                await websocket.close(code=1008)
        except Exception as exc:  # noqa: BLE001 - keep malformed peer traffic from terminating the relay
            logger.info("Client websocket ended: %s", exc)
        finally:
            if entry:
                await self.disconnect_client(entry.peer_id, entry)


def create_relay_app(config: RelayConfig | None = None) -> FastAPI:
    runtime = RelayRuntime(config or RelayConfig.from_env())
    app = FastAPI(title="Lumen Rendezvous", version="0.1.0")
    app.state.runtime = runtime
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
        app.mount("/fonts", StaticFiles(directory=STATIC_DIR / "fonts", check_dir=False), name="fonts")
    for asset, media in (("app.js", "text/javascript"), ("viewer.css", "text/css"), ("theme.css", "text/css")):
        add_asset_route(app, asset, media)

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/manifest.webmanifest")
    async def manifest():
        return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/api/health")
    async def health():
        async with runtime.lock:
            turn_available = bool(
                runtime.config.turn_urls
                and (
                    runtime.config.turn_shared_secret
                    or (runtime.config.external_turn_username and runtime.config.external_turn_credential)
                )
            )
            return {
                "ok": True,
                "online_hosts": len(runtime.hosts),
                "active_sessions": len(runtime.clients),
                "turn_available": turn_available,
                "media_policy": "turn-only" if runtime.config.force_media_relay and turn_available else "direct-first",
                "stun_servers": len(runtime.config.stun_urls),
            }

    @app.get("/api/hosts/{host_id}")
    async def host_status(host_id: str):
        async with runtime.lock:
            host = runtime.hosts.get(host_id)
            if host is None:
                return {"online": False}
            return {"online": True, "name": host.name, "busy": bool(host.active_peer)}

    @app.websocket("/v1/signal/host")
    async def signal_host(websocket: WebSocket):
        await runtime.host_socket(websocket)

    @app.websocket("/v1/signal/client")
    async def signal_client(websocket: WebSocket):
        await runtime.client_socket(websocket)

    return app


def run_relay(host: str = "0.0.0.0", port: int = 8787) -> None:
    import uvicorn

    # Behind the bundled HTTPS proxy, trust its X-Forwarded-For so rate limits stay per user.
    trust_proxy = os.getenv("TRUST_PROXY", "0") == "1"
    uvicorn.run(
        create_relay_app(),
        host=host,
        port=port,
        log_level="info",
        proxy_headers=trust_proxy,
        forwarded_allow_ips="*" if trust_proxy else None,
    )
