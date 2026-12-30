"""Drive the native video sender (native/, written in Rust).

It takes over the WebRTC connection and reads frames straight from FFmpeg, so no video passes
through Python. NativePeer offers the parts of aiortc's RTCPeerConnection that the host uses,
which keeps sign-in, input and file handling the same for both. If anything here is not
available the host falls back to the aiortc path.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import platform
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from . import capture

logger = logging.getLogger("lumen.native")
_NAME = "lumen-sender.exe" if os.name == "nt" else "lumen-sender"


def sender_path() -> str | None:
    override = os.getenv("LUMEN_SENDER", "").strip()
    if override:
        return override if Path(override).is_file() else None  # "off" disables it
    bundled = Path(getattr(sys, "_MEIPASS", "")) / _NAME
    built = Path(__file__).resolve().parent.parent / "native" / "target" / "release" / _NAME
    for candidate in (bundled, built):
        if candidate.is_absolute() and candidate.is_file():
            return str(candidate)
    return None


class NativeVideo:
    """What to capture and how to encode it. The sender runs the resulting FFmpeg command."""

    def __init__(self, executable: str, encoder: str, zero_copy: bool, monitors: list, settings) -> None:
        self.executable = executable
        self.name = encoder
        self.zero_copy = zero_copy
        self.monitors = {item["id"]: item for item in monitors}
        self.settings = settings
        self.encoder = f"{encoder}, direct capture" + (" on GPU" if zero_copy else "")
        self.changed: Callable[[], None] = lambda: None

    def command(self) -> list[str]:
        monitor = self.monitors.get(self.settings.monitor) or next(iter(self.monitors.values()))
        return capture.direct_command(self.executable, self.name, monitor, self.settings, self.zero_copy)

    def configure(self, **changes: int) -> None:
        updated = replace(self.settings, **changes).clamped()
        if updated != self.settings:
            self.settings = updated
            self.changed()

    def stop(self) -> None:
        pass  # the encoder belongs to the sender and ends with it


def create_native_video(settings, preferred: str = "auto") -> NativeVideo | None:
    """The fastest capture and encoder pair that works on this computer, or None."""
    executables = capture.ffmpeg_executables()
    system = platform.system().lower()
    if not executables or system not in {"windows", "linux"}:
        return None
    if system == "linux" and not os.getenv("DISPLAY"):
        return None
    settings = settings.clamped()
    monitors = capture.list_monitors()
    if not monitors:
        return None
    monitor = next((m for m in monitors if m["id"] == settings.monitor), monitors[0])
    order = ["nvenc", "qsv", "amf"] if system == "windows" else ["nvenc", "vaapi", "qsv"]
    preferred = (preferred or "auto").lower()
    candidates = [*order, "software"] if preferred == "auto" else [preferred]
    compiled = {executable: capture._compiled_encoders(executable) for executable in executables}
    nvenc_error = ""
    # Every FFmpeg is tried for a GPU encoder before settling for the processor.
    for encoder, executable in ((e, x) for e in candidates for x in executables):
        if encoder not in compiled[executable]:
            continue
        # NVIDIA and AMD can take Windows' captured frames without them leaving the card.
        gpu_frames = system == "windows" and encoder in {"nvenc", "amf"} and monitor["width"] <= settings.max_width
        for zero_copy in ([True, False] if gpu_frames else [False]):
            command = capture.direct_command(executable, encoder, monitor, settings, zero_copy, probe=True)
            try:
                result = subprocess.run(
                    command, capture_output=True, timeout=12, check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=capture._child_env(),
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            if result.returncode == 0:
                logger.info("Using %s with direct capture from %s (zero copy: %s)", encoder, executable, zero_copy)
                video = NativeVideo(executable, encoder, zero_copy, monitors, settings)
                if encoder == "software" and preferred == "auto" and (hint := capture.nvidia_hint(nvenc_error)):
                    video.encoder += f" ({hint})"
                return video
            error = result.stderr.decode(errors="replace")
            if encoder == "nvenc":
                nvenc_error = error
            logger.info("Direct capture with %s failed: %s", encoder, error[-300:])
    return None


class NativeChannel:
    def __init__(self, peer: NativePeer, label: str) -> None:
        self.peer = peer
        self.label = label
        self.readyState = "connecting"
        self.bufferedAmount = 0
        self.handlers: dict[str, Callable] = {}

    def on(self, event: str, handler: Callable | None = None):
        def register(function: Callable) -> Callable:
            self.handlers[event] = function
            return function

        return register(handler) if handler else register

    def send(self, text: str) -> None:
        self.peer.command(cmd="send", channel=self.label, text=text)

    def emit(self, event: str, *args: Any) -> None:
        handler = self.handlers.get(event)
        if handler:
            result = handler(*args)
            if asyncio.iscoroutine(result):
                self.peer.spawn(result)


class NativePeer:
    def __init__(self, binary: str, ice_servers: list[dict[str, Any]]) -> None:
        self.binary = binary
        self.ice_servers = ice_servers
        self.video: NativeVideo | None = None
        self.audio: Any = None
        self.channels: dict[str, NativeChannel] = {}
        self.connectionState = "new"
        self.localDescription: Any = None
        self.process: subprocess.Popen | None = None
        self._commands: queue.Queue[str | None] = queue.Queue()
        self._handlers: dict[str, Callable] = {}
        self._tasks: set[asyncio.Task] = set()
        self._offer: asyncio.Future | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._video_id = 0
        self._video_started = 0.0
        self._failures = 0
        self._closed = False

    # -- the RTCPeerConnection surface the host uses --------------------------------------
    def createDataChannel(self, label: str, **_options: Any) -> NativeChannel:
        self.channels[label] = NativeChannel(self, label)
        return self.channels[label]

    def on(self, event: str):
        def register(function: Callable) -> Callable:
            self._handlers[event] = function
            return function

        return register

    def getSenders(self) -> list:
        return []

    async def createOffer(self) -> Any:
        self._loop = asyncio.get_running_loop()
        self._offer = self._loop.create_future()
        self.process = subprocess.Popen(
            [self.binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=capture._child_env(),
        )
        threading.Thread(target=self._write, name="LumenSenderIn", daemon=True).start()
        threading.Thread(target=self._read, name="LumenSenderOut", daemon=True).start()
        self.command(
            cmd="start", ice_servers=self.ice_servers, audio=self.audio is not None,
            channels=list(self.channels),
        )
        sdp = await asyncio.wait_for(self._offer, 10)
        return SimpleNamespace(sdp=sdp, type="offer")

    async def setLocalDescription(self, description: Any) -> None:
        self.localDescription = description

    async def setRemoteDescription(self, description: Any) -> None:
        self.command(cmd="answer", sdp=description.sdp)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for task in list(self._tasks):
            task.cancel()
        if self.audio:
            self.audio.stop()
        for channel in self.channels.values():
            channel.readyState = "closed"
            channel.emit("close")
        self.command(cmd="close")
        self._commands.put(None)
        if self.process:
            try:
                await asyncio.to_thread(self.process.wait, 4)
            except subprocess.TimeoutExpired:
                self.process.kill()

    # -- talking to the sender ------------------------------------------------------------
    def command(self, **command: Any) -> None:
        self._commands.put(json.dumps(command, separators=(",", ":")))

    def spawn(self, coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _write(self) -> None:
        try:
            while (line := self._commands.get()) is not None:
                self.process.stdin.write((line + "\n").encode())
                self.process.stdin.flush()
            self.process.stdin.close()
        except (OSError, ValueError):
            pass

    def _read(self) -> None:
        try:
            for line in self.process.stdout:
                self._loop.call_soon_threadsafe(self._event, json.loads(line))
        except (OSError, ValueError, RuntimeError):
            pass
        try:
            self._loop.call_soon_threadsafe(self._event, {"event": "state", "state": "failed"})
        except RuntimeError:
            pass  # the loop has already closed

    def _event(self, event: dict[str, Any]) -> None:
        if self._closed:
            return
        kind = event.get("event")
        channel = self.channels.get(event.get("channel", ""))
        if kind == "offer" and self._offer and not self._offer.done():
            self._offer.set_result(event["sdp"])
        elif kind == "error":
            logger.warning("Video sender: %s", event.get("message"))
            if self._offer and not self._offer.done():
                self._offer.set_exception(RuntimeError(event.get("message")))
        elif kind == "state":
            self._state(event["state"])
        elif kind == "open" and channel:
            channel.readyState = "open"
            channel.emit("open")
        elif kind == "close" and channel:
            channel.readyState = "closed"
            channel.emit("close")
        elif kind == "message" and channel:
            channel.emit("message", event["text"] if "text" in event else base64.b64decode(event["data"]))
        elif kind == "video_ended" and event.get("id") == self._video_id:
            self._encoder_ended()

    def _state(self, state: str) -> None:
        if state == self.connectionState:
            return
        first = state == "connected" and not self._video_id
        self.connectionState = state
        if first and self.video:
            # Start encoding only now, so the first full frame is not thrown away.
            self.video.changed = self._start_encoder
            self._start_encoder()
            if self.audio:
                self.spawn(self._send_audio())
        handler = self._handlers.get("connectionstatechange")
        if handler:
            self.spawn(handler())

    def _start_encoder(self) -> None:
        self._video_id += 1
        self._video_started = time.monotonic()
        self.command(cmd="video", id=self._video_id, argv=self.video.command(), fps=self.video.settings.fps)

    def _encoder_ended(self) -> None:
        # Screen capture drops out when a game changes display mode; start it again.
        self._failures = self._failures + 1 if time.monotonic() - self._video_started < 5 else 1
        if self._failures > 8:
            logger.error("Screen capture keeps stopping")
            self._state("failed")
            return
        current = self._video_id

        async def restart() -> None:
            await asyncio.sleep(0.5)
            if current == self._video_id:
                self._start_encoder()

        self.spawn(restart())

    async def _send_audio(self) -> None:
        import av

        encoder = av.CodecContext.create("libopus", "w")
        encoder.sample_rate, encoder.layout, encoder.format = 48000, "stereo", "s16"
        encoder.bit_rate = 128000
        try:
            while not self._closed:
                for packet in encoder.encode(await self.audio.recv()):
                    self.command(cmd="audio", data=base64.b64encode(bytes(packet)).decode())
        except Exception:  # noqa: BLE001 - sound stopping must not end the session
            logger.warning("Audio stopped", exc_info=True)
