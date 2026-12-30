"""Screen and system-audio capture.

Video goes screen -> FFmpeg (GPU or x264) -> H.264 access units -> WebRTC. FFmpeg is fed
raw BGRA so scaling and colour conversion happen natively, and its FLV output is used
because every frame is length-prefixed and can be forwarded the moment it is encoded.
"""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from aiortc import VideoStreamTrack
from av import Packet

logger = logging.getLogger("lumen.capture")

HARDWARE_ENCODERS = {
    "nvenc": "h264_nvenc",
    "qsv": "h264_qsv",
    "vaapi": "h264_vaapi",
    "amf": "h264_amf",
    "videotoolbox": "h264_videotoolbox",
}
ENCODERS = {**HARDWARE_ENCODERS, "software": "libx264"}
START_CODE = b"\x00\x00\x00\x01"


@dataclass(frozen=True)
class StreamSettings:
    monitor: int = 1
    max_width: int = 1920
    fps: int = 60
    bitrate_kbps: int = 15000

    def clamped(self) -> StreamSettings:
        return StreamSettings(
            monitor=max(1, int(self.monitor)),
            max_width=max(640, min(int(self.max_width), 7680)),
            fps=max(15, min(int(self.fps), 144)),
            bitrate_kbps=max(1000, min(int(self.bitrate_kbps), 100_000)),
        )


def list_monitors() -> list[dict[str, int]]:
    import mss

    with mss.mss() as sct:
        return [
            {"id": index, **{key: int(mon[key]) for key in ("left", "top", "width", "height")}}
            for index, mon in enumerate(sct.monitors[1:], start=1)
        ]


class ScreenGrabber:
    """One capture handle, owned by a single thread (mss handles are not shareable)."""

    def __init__(self) -> None:
        import mss

        self._sct = mss.mss()

    def grab(self, monitor: int) -> tuple[bytes, int, int]:
        monitors = self._sct.monitors
        if len(monitors) < 2:
            raise RuntimeError("No desktop display was found.")
        shot = self._sct.grab(monitors[monitor if monitor < len(monitors) else 1])
        return bytes(shot.raw), shot.width, shot.height

    def close(self) -> None:
        self._sct.close()


def output_size(width: int, height: int, max_width: int) -> tuple[int, int]:
    """Fit inside max_width, keeping aspect ratio and the even sizes H.264 4:2:0 needs."""
    if width > max_width:
        height = round(height * max_width / width)
        width = max_width
    return max(2, width - width % 2), max(2, height - height % 2)


def _child_env() -> dict[str, str] | None:
    """PyInstaller points LD_LIBRARY_PATH at its own libraries; undo that for FFmpeg."""
    if not getattr(sys, "frozen", False) or os.name == "nt":
        return None
    env = dict(os.environ)
    original = env.pop("LD_LIBRARY_PATH_ORIG", None)
    env.pop("LD_LIBRARY_PATH", None)
    if original:
        env["LD_LIBRARY_PATH"] = original
    return env


def ffmpeg_executables() -> list[str]:
    """Every FFmpeg here, the system's first: it is the one built for this computer's GPU."""
    found = [shutil.which("ffmpeg")]
    try:
        import imageio_ffmpeg

        candidate = imageio_ffmpeg.get_ffmpeg_exe()
        found.append(candidate if Path(candidate).is_file() else None)
    except (ImportError, OSError, RuntimeError):
        pass
    return list(dict.fromkeys(path for path in found if path))


def _ffmpeg_executable() -> str | None:
    return next(iter(ffmpeg_executables()), None)


def nvidia_hint(error: str) -> str:
    """Why an NVIDIA card on Linux is not being used, in words the owner can act on."""
    if not sys.platform.startswith("linux"):
        return ""
    vendors = Path("/sys/class/drm").glob("card*/device/vendor")
    if not any(path.read_text().strip() == "0x10de" for path in vendors):
        return ""
    if not Path("/proc/driver/nvidia/version").exists():
        return "install the NVIDIA driver to use your graphics card"
    if not shutil.which("ffmpeg"):
        return "run 'sudo apt install ffmpeg' to use your graphics card"
    reason = error.strip().splitlines()
    return f"NVIDIA encoder failed: {reason[0][-140:]}" if reason else "NVIDIA encoder failed"


def _compiled_encoders(executable: str) -> set[str]:
    try:
        result = subprocess.run(
            [executable, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=_child_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    output = result.stdout + result.stderr
    return {key for key, codec in ENCODERS.items() if codec in output}


def available_video_encoders() -> set[str]:
    """Return hardware H.264 encoders compiled into the available FFmpeg binary."""
    executable = _ffmpeg_executable()
    return _compiled_encoders(executable) - {"software"} if executable else set()


def _encoder_options(encoder: str) -> list[str]:
    options = {
        "software": ["-preset", "superfast", "-tune", "zerolatency"],
        "nvenc": ["-preset", "p4", "-tune", "ull", "-rc", "cbr", "-zerolatency", "1", "-delay", "0"],
        "qsv": ["-preset", "veryfast", "-look_ahead", "0", "-async_depth", "1"],
        "amf": ["-usage", "ultralowlatency", "-quality", "balanced", "-rc", "cbr"],
        "videotoolbox": ["-realtime", "1", "-allow_sw", "0"],
        "vaapi": [],
    }[encoder]
    return ["-c:v", ENCODERS[encoder], *options]


def _ffmpeg_command(
    executable: str,
    encoder: str,
    size: tuple[int, int],
    target: tuple[int, int],
    settings: StreamSettings,
    *,
    probe: bool,
) -> list[str]:
    command = [executable, "-hide_banner", "-loglevel", "error", "-nostdin"]
    filters = (
        f"scale={target[0]}:{target[1]}:flags=bilinear:out_color_matrix=bt709:out_range=tv"
    )
    if encoder == "vaapi":
        device = os.getenv("LUMEN_VAAPI_DEVICE", "/dev/dri/renderD128")
        command += ["-init_hw_device", f"vaapi=va:{device}", "-filter_hw_device", "va"]
        filters += ",format=nv12,hwupload"
    else:
        filters += ",format=nv12" if encoder == "qsv" else ",format=yuv420p"
    command += [
        "-probesize", "32", "-analyzeduration", "0",
        "-f", "rawvideo", "-pixel_format", "bgr0",
        "-video_size", f"{size[0]}x{size[1]}", "-framerate", str(settings.fps),
        "-i", "pipe:0", "-an", "-vf", filters,
    ]
    return [*command, *_output_options(encoder, settings, probe)]


def _output_options(encoder: str, settings: StreamSettings, probe: bool) -> list[str]:
    rate = f"{settings.bitrate_kbps}k"
    command = _encoder_options(encoder)
    command += [
        "-profile:v", "high",
        "-b:v", rate, "-maxrate", rate,
        # A small buffer keeps keyframes small, which matters more than peak quality.
        "-bufsize", f"{max(500, settings.bitrate_kbps // 4)}k",
        "-g", str(settings.fps), "-bf", "0", "-flags", "+low_delay+global_header",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
    ]
    if probe:
        return [*command, "-frames:v", "1", "-f", "null", "-"]
    return [*command, "-flush_packets", "1", "-f", "flv", "-flvflags", "no_duration_filesize", "pipe:1"]


def direct_command(
    executable: str,
    encoder: str,
    monitor: dict[str, int],
    settings: StreamSettings,
    zero_copy: bool,
    *,
    probe: bool = False,
) -> list[str]:
    """FFmpeg captures the screen itself: Desktop Duplication on Windows, X11 on Linux."""
    command = [executable, "-hide_banner", "-loglevel", "error", "-nostdin"]
    target = output_size(monitor["width"], monitor["height"], settings.max_width)
    filters = []
    if encoder == "vaapi":
        device = os.getenv("LUMEN_VAAPI_DEVICE", "/dev/dri/renderD128")
        command += ["-init_hw_device", f"vaapi=va:{device}", "-filter_hw_device", "va"]
    if os.name == "nt":
        source = f"ddagrab=output_idx={monitor['id'] - 1}:framerate={settings.fps}:draw_mouse=0"
        command += ["-f", "lavfi", "-i", source]
        if not zero_copy:
            filters += ["hwdownload", "format=bgra"]
    else:
        command += [
            "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(settings.fps),
            "-video_size", f"{monitor['width']}x{monitor['height']}",
            "-i", f"{os.getenv('DISPLAY', ':0')}+{monitor['left']},{monitor['top']}",
        ]
    if not zero_copy:
        filters.append(f"scale={target[0]}:{target[1]}:flags=bilinear:out_color_matrix=bt709:out_range=tv")
        filters.append({"vaapi": "format=nv12,hwupload", "qsv": "format=nv12"}.get(encoder, "format=yuv420p"))
        command += ["-vf", ",".join(filters)]
    return [*command, "-an", *_output_options(encoder, settings, probe)]


def _probe_encoder(
    executable: str, encoder: str, frame: tuple[bytes, int, int], settings: StreamSettings
) -> bool:
    data, width, height = frame
    target = output_size(width, height, settings.max_width)
    command = _ffmpeg_command(executable, encoder, (width, height), target, settings, probe=True)
    try:
        result = subprocess.run(
            command,
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=12,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=_child_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if result.returncode:
        logger.info(
            "Encoder %s did not initialise: %s",
            encoder,
            result.stderr.decode("utf-8", errors="replace")[-500:],
        )
    return result.returncode == 0


class FlvH264Parser:
    """Turn FLV video tags into Annex B access units."""

    def __init__(self) -> None:
        self.parameter_sets = b""
        self.length_size = 4

    def tag(self, data: bytes) -> bytes | None:
        if len(data) < 5 or data[0] & 0x0F != 7:
            return None
        if data[1] == 0:
            self._configure(data[5:])
            return None
        if data[1] != 1:
            return None
        out = bytearray(self.parameter_sets if data[0] >> 4 == 1 else b"")
        index = 5
        while index + self.length_size <= len(data):
            size = int.from_bytes(data[index : index + self.length_size], "big")
            index += self.length_size
            out += START_CODE + data[index : index + size]
            index += size
        return bytes(out) or None

    def _configure(self, record: bytes) -> None:
        self.length_size = (record[4] & 3) + 1
        out = bytearray()
        index = 5
        for mask in (0x1F, 0xFF):  # SPS list, then PPS list
            count = record[index] & mask
            index += 1
            for _ in range(count):
                size = int.from_bytes(record[index : index + 2], "big")
                index += 2
                out += START_CODE + record[index : index + size]
                index += size
        self.parameter_sets = bytes(out)


class LiveVideoTrack(VideoStreamTrack):
    """H.264 screen track whose display, size, frame rate and bitrate can change live."""

    def __init__(self, executable: str, encoder: str, settings: StreamSettings) -> None:
        super().__init__()
        self.encoder = encoder
        self.settings = settings.clamped()
        self._executable = executable
        self._frames: queue.Queue[bytes | None] = queue.Queue(maxsize=1)
        self._halt = threading.Event()
        self._process: subprocess.Popen | None = None
        self._error = ""
        self._started = time.monotonic()
        self._last_pts = -1
        self._thread = threading.Thread(target=self._capture_loop, name="LumenCapture", daemon=True)
        self._thread.start()

    def configure(self, **changes: int) -> None:
        self.settings = replace(self.settings, **changes).clamped()

    def _spawn(self, size: tuple[int, int], settings: StreamSettings) -> None:
        target = output_size(*size, settings.max_width)
        command = _ffmpeg_command(
            self._executable, self.encoder, size, target, settings, probe=False
        )
        self._process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=_child_env(),
        )
        threading.Thread(
            target=self._read_output, args=(self._process,), name="LumenEncoder", daemon=True
        ).start()

    def _read_output(self, process: subprocess.Popen) -> None:
        parser = FlvH264Parser()
        stream = process.stdout
        try:
            stream.read(13)  # FLV header + first PreviousTagSize
            while not self._halt.is_set() and process is self._process:
                header = stream.read(11)
                if len(header) < 11:
                    break
                size = int.from_bytes(header[1:4], "big")
                body = stream.read(size + 4)
                if len(body) < size + 4:
                    break
                unit = parser.tag(body[:size]) if header[0] == 9 else None
                # Waiting here (not dropping) keeps the H.264 reference chain intact.
                while unit and not self._halt.is_set() and process is self._process:
                    try:
                        self._frames.put(unit, timeout=0.1)
                        unit = None
                    except queue.Full:
                        pass
        except (OSError, ValueError, IndexError) as exc:
            logger.debug("Encoder output ended: %s", exc)

    def _retire(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        process.kill()
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            logger.warning("FFmpeg did not exit")

    def _capture_loop(self) -> None:
        grabber = None
        active = None
        deadline = time.monotonic()
        try:
            grabber = ScreenGrabber()
            while not self._halt.is_set():
                settings = self.settings
                data, width, height = grabber.grab(settings.monitor)
                wanted = (settings, width, height)
                if wanted != active:
                    self._retire()
                    self._spawn((width, height), settings)
                    active = wanted
                self._process.stdin.write(data)
                self._process.stdin.flush()
                deadline = max(deadline + 1 / settings.fps, time.monotonic())
                self._halt.wait(deadline - time.monotonic())
        except Exception as exc:
            if not self._halt.is_set():
                self._error = str(exc)
                logger.exception("Screen capture stopped")
        finally:
            self._retire()
            if grabber:
                grabber.close()
            if not self._halt.is_set():
                self._frames.put(None)

    async def recv(self) -> Packet:
        while True:
            if self._halt.is_set():
                raise RuntimeError("Video capture has stopped")
            try:
                unit = await asyncio.to_thread(self._frames.get, True, 0.5)
                break
            except queue.Empty:
                continue
        if unit is None:
            self.stop()
            raise RuntimeError(self._error or "Screen capture stopped.")
        packet = Packet(unit)
        self._last_pts = max(self._last_pts + 1, int((time.monotonic() - self._started) * 90000))
        packet.pts = self._last_pts
        packet.time_base = Fraction(1, 90000)
        return packet

    def stop(self) -> None:
        if not self._halt.is_set():
            self._halt.set()
            if self._process:
                self._process.kill()  # unblock a pending write
            self._thread.join(timeout=3)
        super().stop()


def create_video_track(settings: StreamSettings, preferred_encoder: str = "auto") -> LiveVideoTrack:
    """Pick the first encoder that really works here; x264 is the last resort."""
    preferred = (preferred_encoder or "auto").lower()
    if preferred != "auto" and preferred not in ENCODERS:
        raise ValueError(f"Unknown video encoder: {preferred}")
    executable = _ffmpeg_executable()
    if not executable:
        raise RuntimeError("FFmpeg was not found. Install FFmpeg and try again.")
    order = {
        "windows": ["nvenc", "qsv", "amf"],
        "linux": ["nvenc", "qsv", "vaapi", "amf"],
        "darwin": ["videotoolbox"],
    }.get(platform.system().lower(), list(HARDWARE_ENCODERS))
    candidates = [*order, "software"] if preferred == "auto" else [preferred]
    compiled = _compiled_encoders(executable)
    settings = settings.clamped()
    grabber = ScreenGrabber()
    try:
        frame = grabber.grab(settings.monitor)
    finally:
        grabber.close()
    for candidate in candidates:
        if candidate in compiled and _probe_encoder(executable, candidate, frame, settings):
            logger.info("Using video encoder: %s", ENCODERS[candidate])
            return LiveVideoTrack(executable, candidate, settings)
    raise RuntimeError(
        f"{ENCODERS.get(preferred, 'No H.264 encoder')} could not start. "
        "Check FFmpeg and the graphics driver, or select Automatic encoding."
    )


class DesktopAudioTrack:
    """Factory for optional system-output loopback audio capture."""

    @staticmethod
    def create():
        try:
            import numpy as np
            import soundcard as sc
            from aiortc import AudioStreamTrack
            from av import AudioFrame
        except ImportError as exc:
            raise RuntimeError(
                "System audio capture is unavailable. Reinstall Lumen with its desktop audio dependencies."
            ) from exc

        class _Track(AudioStreamTrack):
            def __init__(self) -> None:
                super().__init__()
                # Audio backends are thread-affine, so one thread owns the recorder.
                self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="LumenAudio")
                self._recorder = self._pool.submit(self._open).result(timeout=5)
                self._timestamp = 0

            @staticmethod
            def _open():
                speaker = sc.default_speaker()
                loopback = sc.get_microphone(str(speaker.id), include_loopback=True)
                recorder = loopback.recorder(samplerate=48000, channels=2, blocksize=480)
                recorder.__enter__()
                return recorder

            async def recv(self):
                if self.readyState == "ended":
                    raise RuntimeError("System audio capture has stopped")
                loop = asyncio.get_running_loop()
                samples = await loop.run_in_executor(self._pool, self._recorder.record, 960)
                pcm = np.zeros((960, 2), dtype=np.int16)
                samples = np.atleast_2d(np.asarray(samples, dtype=np.float32))[:960]
                pcm[: len(samples)] = np.clip(samples[:, [0, -1]], -1.0, 1.0) * 32767
                frame = AudioFrame(format="s16", layout="stereo", samples=960)
                frame.planes[0].update(pcm.tobytes())
                frame.sample_rate = 48000
                frame.pts = self._timestamp
                frame.time_base = Fraction(1, 48000)
                self._timestamp += 960
                return frame

            def stop(self) -> None:
                if self.readyState == "ended":
                    return
                self._pool.submit(self._recorder.__exit__, None, None, None)
                self._pool.shutdown(wait=False)
                super().stop()

        return _Track()


def media_capabilities() -> dict[str, object]:
    """Describe the FFmpeg and system-output audio features available on this computer."""
    executable = _ffmpeg_executable()
    audio_name = ""
    audio_error = ""
    try:
        import soundcard as sc

        speaker = sc.default_speaker()
        audio_name = str(getattr(speaker, "name", "") or "Default output device")
    except Exception as exc:  # noqa: BLE001 - audio backends raise many types
        audio_error = str(exc)[:180]
    return {
        "ffmpeg": executable or "",
        "hardware_encoders": sorted(available_video_encoders()),
        "audio_output": audio_name,
        "audio_error": audio_error,
    }
