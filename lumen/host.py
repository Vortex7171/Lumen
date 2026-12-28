from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import secrets
import socket
import sys
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, e2e
from .config import HostConfig, new_access_code
from .discovery import start_responder
from .files import FileReceiver
from .gamepad import VirtualGamepad
from .history import ConnectionHistory
from .native import NativePeer, create_native_video, sender_path
from .remote_input import InputController, read_clipboard, write_clipboard
from .trust import DeviceTrustStore, valid_device_id

logger = logging.getLogger("lumen.host")
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _lan_addresses() -> list[str]:
    """Return usable local IPv4 and IPv6 addresses."""
    found: set[str] = set()
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, family=socket.AF_UNSPEC):
            ip = item[4][0].split("%", 1)[0]
            address = ipaddress.ip_address(ip)
            if not address.is_loopback and not address.is_link_local and not address.is_unspecified:
                found.add(ip)
    except OSError:
        pass
    for family, target in (
        (socket.AF_INET, ("192.0.2.1", 9)),
        (socket.AF_INET6, ("2001:db8::1", 9, 0, 0)),
    ):
        with suppress(OSError):
            sock = socket.socket(family, socket.SOCK_DGRAM)
            sock.connect(target)
            ip = sock.getsockname()[0].split("%", 1)[0]
            address = ipaddress.ip_address(ip)
            if not address.is_loopback and not address.is_link_local and not address.is_unspecified:
                found.add(ip)
            sock.close()
    return sorted(found, key=lambda value: (ipaddress.ip_address(value).version, value))


def _address_url(address: str, port: int) -> str:
    host = f"[{address}]" if ipaddress.ip_address(address).version == 6 else address
    return f"http://{host}:{port}"


def _ws_url(base: str, role: str, host_id: str) -> str:
    parsed = urlsplit(base)
    scheme = "wss" if parsed.scheme in {"https", "wss"} else "ws"
    if parsed.scheme not in {"http", "https", "ws", "wss"}:
        raise ValueError("Relay URL must start with http(s):// or ws(s)://")
    path = parsed.path.rstrip("/")
    if not path.endswith("/v1/signal"):
        path += "/v1/signal"
    return urlunsplit((scheme, parsed.netloc, f"{path}/{role}", "", ""))


class HostRuntime:
    def __init__(self, config: HostConfig, trust_store: DeviceTrustStore | None = None) -> None:
        self.config = config
        self.peers: dict[str, Any] = {}
        self.controllers: dict[str, InputController] = {}
        self.cursor_tasks: dict[str, asyncio.Task] = {}
        self.lock = asyncio.Lock()
        self.remote_task: asyncio.Task | None = None
        self.remote_ws: Any = None
        self.remote_send_lock = asyncio.Lock()
        self.started_at = time.time()
        self.relay_state = "connecting" if config.relay_url else "off"
        self.trust_store = trust_store or DeviceTrustStore()
        self.access_code = config.access_code
        self.sessions: dict[str, dict[str, Any]] = {}
        self.history = ConnectionHistory(self.trust_store.directory)
        self.failures: list[float] = []

    async def authenticate(self, device_id: str, device_name: str, auth: Any) -> dict[str, Any] | str:
        """Check a viewer's join proof. Returns the session, or why it was refused."""
        if not isinstance(auth, dict) or not valid_device_id(device_id) or not e2e.valid_nonce(auth.get("nonce")):
            return "Update Lumen on both computers: this version uses a new, encrypted sign-in."
        now = time.monotonic()
        self.failures = [stamp for stamp in self.failures if now - stamp < 60]
        if len(self.failures) >= 10:
            return "Too many failed attempts. Try again in one minute."
        client_nonce = auth["nonce"]
        pairing = auth.get("mode") == "pair"
        if pairing:
            key = await asyncio.to_thread(e2e.pairing_key, self.access_code, client_nonce)
        else:
            key = self.trust_store.key_for(device_id)
        if key is None or not e2e.verify(key, auth.get("proof"), "join", device_id, client_nonce):
            self.failures.append(now)
            if pairing:
                return "The pairing code is incorrect. Check the code shown on the other computer."
            return "This device is not paired. Enter the pairing code shown by the host to pair it."
        return {
            "key": key,
            "client_nonce": client_nonce,
            "host_nonce": secrets.token_hex(16),
            "offer": "",
            "device": (device_id, device_name),
            "pair": (device_id, device_name, self.access_code) if pairing else None,
        }

    def signed_sender(
        self, peer_id: str, session: dict[str, Any], send: Callable[[dict[str, Any]], Awaitable[None]]
    ) -> Callable[[dict[str, Any]], Awaitable[None]]:
        """Sign the offer on its way out, so the viewer knows its fingerprint is really ours."""
        self.sessions[peer_id] = session

        async def signed(payload: dict[str, Any]) -> None:
            if payload.get("type") == "offer":
                session["offer"] = payload["sdp"]
                payload = {
                    **payload,
                    "nonce": session["host_nonce"],
                    "mac": e2e.sign(
                        session["key"], "offer", session["client_nonce"], session["host_nonce"], payload["sdp"]
                    ),
                }
            await send(payload)

        return signed

    def confirm_answer(self, peer_id: str, sdp: str, mac: object) -> None:
        """Only an answer signed by the same viewer may set up the encrypted connection."""
        session = self.sessions.get(peer_id)
        if session is None or not session["offer"] or not e2e.verify(
            session["key"], mac, "answer",
            session["client_nonce"], session["host_nonce"], session["offer"], sdp,
        ):
            raise ValueError("The viewer's reply could not be verified")
        if session["pair"]:
            device_id, device_name, code = session["pair"]
            if code != self.access_code:
                raise ValueError("That pairing code has already been used")
            key = e2e.device_key(session["key"], device_id, session["client_nonce"])
            self.trust_store.add(device_id, device_name, key)
            session["pair"] = None
            self._rotate_code()
            how = "Paired with code"
        else:
            how = "Paired device"
        if "history" not in session:
            session["history"] = self.history.start(*session["device"], how)

    def _rotate_code(self) -> None:
        """A pairing code works once. A code fixed by LUMEN_ACCESS_CODE stays as it is."""
        if os.getenv("LUMEN_ACCESS_CODE", "").strip():
            return
        self.access_code = new_access_code()
        path = self.trust_store.directory / "pairing-code"
        try:
            path.write_text(self.access_code + "\n", encoding="utf-8")
            if os.name != "nt":
                path.chmod(0o600)
        except OSError:
            logger.warning("Could not save the new pairing code", exc_info=True)
        logger.info("A device was paired; a new pairing code was created")

    async def close(self) -> None:
        if self.remote_task:
            self.remote_task.cancel()
            with suppress(asyncio.CancelledError):
                await self.remote_task
        async with self.lock:
            peers = list(self.peers.values())
            self.peers.clear()
        for task in self.cursor_tasks.values():
            task.cancel()
        self.cursor_tasks.clear()
        for controller in self.controllers.values():
            controller.close()
        self.controllers.clear()
        for pc in peers:
            for sender in pc.getSenders():
                if sender.track:
                    sender.track.stop()
            with suppress(Exception):
                await pc.close()

    async def send_remote(self, payload: dict[str, Any]) -> None:
        if self.remote_ws is None:
            raise RuntimeError("Not connected to rendezvous server")
        async with self.remote_send_lock:
            await self.remote_ws.send(json.dumps(payload, separators=(",", ":")))

    async def start_peer(
        self,
        peer_id: str,
        send: Callable[[dict[str, Any]], Awaitable[None]],
        ice_servers: list[dict[str, Any]] | None = None,
    ) -> None:
        try:
            from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCRtpSender

            from .capture import DesktopAudioTrack, StreamSettings, create_video_track
        except ImportError as exc:
            await send({"type": "error", "peer_id": peer_id, "message": f"Streaming engine unavailable: {exc}"})
            return

        async with self.lock:
            if self.peers:
                await send({"type": "error", "peer_id": peer_id, "message": "This host is already in a streaming session."})
                return
            rtc_servers = []
            for server in ice_servers or []:
                urls = server.get("urls") or []
                if isinstance(urls, str):
                    urls = [urls]
                if urls:
                    rtc_servers.append(
                        RTCIceServer(
                            urls=urls,
                            username=server.get("username"),
                            credential=server.get("credential"),
                        )
                    )
            # Reserve the session while the capture method is being chosen.
            self.peers[peer_id] = pc = RTCPeerConnection(configuration=RTCConfiguration(iceServers=rtc_servers))

        video_track = None
        audio_track = None
        audio_error = ""
        try:
            settings = StreamSettings(
                max_width=self.config.max_width,
                fps=self.config.fps,
                bitrate_kbps=self.config.bitrate_kbps,
            )
            binary = sender_path()
            native_video = None
            if binary:
                try:
                    native_video = await asyncio.to_thread(create_native_video, settings, self.config.video_encoder)
                except Exception:
                    logger.warning("Direct capture is unavailable", exc_info=True)
            if native_video:
                await pc.close()
                pc = NativePeer(binary, ice_servers or [])
                pc.video = video_track = native_video
                async with self.lock:
                    self.peers[peer_id] = pc
            else:
                video_track = await asyncio.to_thread(
                    create_video_track, settings, self.config.video_encoder
                )
                video_transceiver = pc.addTransceiver(video_track, direction="sendonly")
                h264_codecs = [
                    codec
                    for codec in RTCRtpSender.getCapabilities("video").codecs
                    if codec.mimeType.lower() == "video/h264"
                ]
                video_transceiver.setCodecPreferences(h264_codecs)
            if self.config.capture_audio:
                try:
                    audio_track = await asyncio.to_thread(DesktopAudioTrack.create)
                    if native_video:
                        pc.audio = audio_track
                    else:
                        pc.addTrack(audio_track)
                except Exception as exc:
                    audio_error = str(exc)[:240]
                    logger.warning("System audio capture is unavailable: %s", audio_error)
            self._open_control_channel(peer_id, pc, video_track)

            @pc.on("connectionstatechange")
            async def on_connection_state_change() -> None:
                logger.info("Peer %s connection state: %s", peer_id, pc.connectionState)
                if pc.connectionState in {"failed", "closed"}:
                    await self.drop_peer(peer_id)

            offer = await pc.createOffer()
            await pc.setLocalDescription(offer)
            await send(
                {
                    "type": "offer",
                    "peer_id": peer_id,
                    "sdp": pc.localDescription.sdp,
                    "sdp_type": pc.localDescription.type,
                    "input_available": self.config.allow_input,
                    "audio_available": audio_track is not None,
                    "audio_error": audio_error,
                    "video_encoder": video_track.encoder,
                }
            )
        except Exception as exc:
            logger.exception("Could not create streaming offer")
            if video_track:
                video_track.stop()
            with suppress(Exception):
                await send({"type": "error", "peer_id": peer_id, "message": f"Could not start screen capture: {str(exc)[:160]}"})
            await self.drop_peer(peer_id)

    def _open_control_channel(self, peer_id: str, pc: Any, video_track: Any) -> None:
        """Carry input, clipboard and live stream settings between viewer and host."""
        from .capture import list_monitors

        channel = pc.createDataChannel("input", ordered=True)
        controller = InputController()
        self.controllers[peer_id] = controller
        gamepad = VirtualGamepad()
        if self.config.allow_input:
            files = pc.createDataChannel("files", ordered=True)
            receiver = FileReceiver()

            @files.on("message")
            def on_file(message: str | bytes) -> None:
                reply = receiver.message(message)
                if reply and files.readyState == "open":
                    files.send(json.dumps(reply))

            files.on("close", receiver.close)

        channel.on("close", gamepad.close)
        try:
            monitors = list_monitors()
        except Exception:
            logger.warning("Could not list displays", exc_info=True)
            monitors = []

        def send(payload: dict[str, Any]) -> None:
            if channel.readyState == "open":
                channel.send(json.dumps(payload))

        def send_state() -> None:
            current = video_track.settings
            send({
                "type": "state",
                "monitors": monitors,
                "monitor": current.monitor,
                "max_width": current.max_width,
                "fps": current.fps,
                "bitrate_kbps": current.bitrate_kbps,
                "limits": {"max_width": self.config.max_width, "fps": self.config.fps},
                "encoder": video_track.encoder,
                "allow_input": self.config.allow_input,
            })

        async def follow_cursor() -> None:
            last = None
            while channel.readyState != "closed" and self.controllers.get(peer_id) is controller:
                current = next(
                    (m for m in monitors if m["id"] == video_track.settings.monitor), None
                )
                if current and channel.readyState == "open" and channel.bufferedAmount < 4096:
                    try:
                        position = await controller.cursor(current)
                    except Exception:  # noqa: BLE001 - no pointer access on this desktop
                        logger.debug("Cursor position unavailable", exc_info=True)
                        return
                    if position != last:
                        send(position)
                        last = position
                await asyncio.sleep(1 / 30)

        def on_open() -> None:
            send_state()
            self.cursor_tasks[peer_id] = asyncio.create_task(follow_cursor())

        channel.on("open", on_open)

        @channel.on("message")
        async def on_message(message: str | bytes) -> None:
            if not isinstance(message, str) or len(message) > 100_000:
                return
            try:
                payload = json.loads(message)
                event = payload.get("event")
                if event == "hello":
                    send_state()
                elif event == "config":
                    changes = {
                        key: int(payload[key])
                        for key in ("monitor", "max_width", "fps", "bitrate_kbps")
                        if key in payload
                    }
                    for key, limit in (("max_width", self.config.max_width), ("fps", self.config.fps)):
                        if key in changes:
                            changes[key] = min(changes[key], limit)
                    if "monitor" in changes and changes["monitor"] not in {m["id"] for m in monitors}:
                        del changes["monitor"]
                    video_track.configure(**changes)
                    send_state()
                elif not self.config.allow_input:
                    return
                elif event == "clipboard_set":
                    await asyncio.to_thread(write_clipboard, str(payload.get("value", "")))
                elif event == "clipboard_get":
                    send({"type": "clipboard", "value": await asyncio.to_thread(read_clipboard)})
                elif event == "pad":
                    problem = gamepad.update(list(payload["buttons"])[:17], list(payload["axes"])[:4])
                    if problem:
                        send({"type": "notice", "message": problem})
                elif event == "release":
                    controller.release_all()
                else:
                    current = next(
                        (m for m in monitors if m["id"] == video_track.settings.monitor), None
                    )
                    controller.submit(payload, current)
            except Exception:
                logger.debug("Ignored invalid control message", exc_info=True)

    async def accept_answer(self, peer_id: str, sdp: str, sdp_type: str = "answer") -> None:
        async with self.lock:
            pc = self.peers.get(peer_id)
        if pc is None:
            raise ValueError("No active session for that peer")
        from aiortc import RTCSessionDescription

        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type=sdp_type))

    async def drop_peer(self, peer_id: str) -> None:
        async with self.lock:
            pc = self.peers.pop(peer_id, None)
            controller = self.controllers.pop(peer_id, None)
            session = self.sessions.pop(peer_id, None)
            if session and "history" in session:
                self.history.end(session["history"])
            task = self.cursor_tasks.pop(peer_id, None)
        if task:
            task.cancel()
        if controller:
            controller.close()
        if pc is not None:
            for sender in pc.getSenders():
                if sender.track:
                    sender.track.stop()
            with suppress(Exception):
                await pc.close()
    async def remote_loop(self) -> None:
        if not self.config.relay_url:
            return
        try:
            from websockets.asyncio.client import connect
        except ImportError as exc:
            logger.error("WebSocket client library missing: %s", exc)
            return
        url = _ws_url(self.config.relay_url, "host", self.config.host_id)
        delay = 2.0
        while True:
            try:
                logger.info("Connecting to rendezvous service %s", url)
                async with connect(url, ping_interval=20, ping_timeout=20, max_size=256 * 1024) as ws:
                    self.remote_ws = ws
                    await ws.send(
                        json.dumps(
                            {
                                "op": "register",
                                "host_id": self.config.host_id,
                                "name": self.config.name,
                                "protocol": e2e.PROTOCOL,
                            }
                        )
                    )
                    first = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                    if first.get("type") != "registered":
                        raise RuntimeError(first.get("message", "Relay rejected registration"))
                    if first.get("protocol") != e2e.PROTOCOL:
                        raise RuntimeError("The relay is out of date. Update it to the latest release.")
                    logger.info("Registered with relay as %s", self.config.host_id)
                    delay = 2.0
                    self.relay_state = "online"
                    async for raw in ws:
                        if not isinstance(raw, str) or len(raw) > 256 * 1024:
                            continue
                        message = json.loads(raw)
                        kind = message.get("type")
                        peer_id = str(message.get("peer_id", ""))
                        if kind == "peer_joined":
                            session = await self.authenticate(
                                str(message.get("device_id", "")),
                                str(message.get("device_name", "Lumen device")),
                                message.get("auth"),
                            )
                            if isinstance(session, str):
                                await self.send_remote({"type": "error", "peer_id": peer_id, "message": session})
                                await self.send_remote({"type": "peer_closed", "peer_id": peer_id})
                                continue
                            await self.start_peer(
                                peer_id,
                                self.signed_sender(peer_id, session, self.send_remote),
                                message.get("ice_servers", []),
                            )
                        elif kind == "answer":
                            try:
                                self.confirm_answer(peer_id, str(message.get("sdp", "")), message.get("mac"))
                                await self.accept_answer(peer_id, message.get("sdp", ""), message.get("sdp_type", "answer"))
                            except Exception as exc:
                                logger.warning("Rejected remote answer: %s", exc)
                                await self.send_remote({"type": "error", "peer_id": peer_id, "message": str(exc)[:200]})
                                await self.drop_peer(peer_id)
                        elif kind == "peer_left":
                            await self.drop_peer(peer_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Relay connection lost: %s", exc)
                self.relay_state = f"Cannot reach the relay: {str(exc)[:120]}"
            finally:
                self.remote_ws = None
                async with self.lock:
                    peer_ids = list(self.peers)
                for peer_id in peer_ids:
                    await self.drop_peer(peer_id)
            await asyncio.sleep(delay)
            delay = min(30.0, delay * 1.8)


def add_asset_route(app: FastAPI, name: str, media_type: str) -> None:
    """Serve viewer files at the root so the same relative links work from disk and over HTTP."""

    @app.get(f"/{name}", include_in_schema=False)
    async def asset():
        return FileResponse(STATIC_DIR / name, media_type=media_type)


def create_host_app(
    config: HostConfig | None = None, trust_store: DeviceTrustStore | None = None
) -> FastAPI:
    config = config or HostConfig.from_env()
    runtime = HostRuntime(config, trust_store=trust_store)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if config.relay_url:
            runtime.remote_task = asyncio.create_task(runtime.remote_loop(), name="lumen-relay")
        responder = None
        if config.bind not in {"127.0.0.1", "::1"}:
            responder = await start_responder(config.host_id, config.name, config.port)
        yield
        if responder:
            responder.close()
        await runtime.close()

    app = FastAPI(title="Lumen Host", version=__version__, lifespan=lifespan)
    app.state.runtime = runtime
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
        app.mount("/fonts", StaticFiles(directory=STATIC_DIR / "fonts", check_dir=False), name="fonts")

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/manifest.webmanifest")
    async def manifest():
        return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")

    for asset, media in (("app.js", "text/javascript"), ("viewer.css", "text/css"), ("theme.css", "text/css")):
        add_asset_route(app, asset, media)

    @app.get("/api/info")
    async def info():
        return {
            "name": config.name,
            "host_id": config.host_id,
            "host_mode": "host-and-client",
            "relay_enabled": bool(config.relay_url),
            "allow_input": config.allow_input,
            "addresses": _lan_addresses(),
            "urls": [_address_url(address, config.port) for address in _lan_addresses()],
            "ipv6_available": any(ipaddress.ip_address(address).version == 6 for address in _lan_addresses()),
            "port": config.port,
            "version": __version__,
        }

    @app.get("/api/health")
    async def health():
        return {"ok": True, "uptime_seconds": int(time.time() - runtime.started_at)}

    @app.websocket("/ws/local")
    async def local_signaling(websocket: WebSocket):
        await websocket.accept()
        peer_id = "local"
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=15)
            if len(raw) > 4096:
                await websocket.close(code=1009)
                return
            message = json.loads(raw)
            device_id = str(message.get("device_id", ""))
            device_name = str(message.get("device_name", "Lumen device"))
            session = await runtime.authenticate(device_id, device_name, message.get("auth"))
            if isinstance(session, str):
                await websocket.send_json({"type": "error", "message": session})
                await websocket.close(code=1008)
                return
            await websocket.send_json({"type": "joined", "host_name": config.name, "ice_servers": []})

            async def send(payload: dict[str, Any]) -> None:
                await websocket.send_json(payload)

            await runtime.start_peer(peer_id, runtime.signed_sender(peer_id, session, send), [])
            while True:
                raw = await websocket.receive_text()
                if len(raw) > 256 * 1024:
                    await websocket.close(code=1009)
                    return
                packet = json.loads(raw)
                if packet.get("type") == "answer":
                    runtime.confirm_answer(peer_id, str(packet.get("sdp", "")), packet.get("mac"))
                    await runtime.accept_answer(peer_id, str(packet.get("sdp", "")), str(packet.get("sdp_type", "answer")))
                elif packet.get("type") == "close":
                    break
        except WebSocketDisconnect:
            pass
        except TimeoutError:
            with suppress(Exception):
                await websocket.close(code=1008)
        except Exception as exc:
            logger.info("Local session ended: %s", exc)
            with suppress(Exception):
                await websocket.send_json({"type": "error", "message": str(exc)[:200]})
        finally:
            await runtime.drop_peer(peer_id)

    return app


def run_host(config: HostConfig | None = None) -> None:
    import uvicorn

    config = config or HostConfig.from_env()
    app = create_host_app(config)
    print("\nLumen host is starting")
    print(f"  Computer:   {config.name}")
    print(f"  Host ID:    {config.host_id}")
    print(f"  Access code:{config.access_code}")
    print(f"  Local URL:  http://127.0.0.1:{config.port}")
    for address in _lan_addresses():
        print(f"  LAN URL:    {_address_url(address, config.port)}")
    print(f"  Remote:     {'enabled' if config.relay_url else 'not configured'}")
    print(f"  Input:      {'enabled' if config.allow_input else 'disabled (view only)'}")
    print("\nKeep the access code private. Press Ctrl+C to stop.\n")
    if os.getenv("LUMEN_NO_BROWSER", "0").lower() not in {"1", "true", "yes"}:
        has_desktop = os.name == "nt" or sys.platform == "darwin" or bool(os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))
        if has_desktop:
            import threading
            import webbrowser

            threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{config.port}")).start()
    uvicorn.run(app, host=config.bind, port=config.port, log_level="info", access_log=False)
