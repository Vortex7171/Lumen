from __future__ import annotations

import asyncio
import logging
import os
import platform
import queue
import shutil
import subprocess
import threading
import time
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


def _grab_screen(maximum_width: int):
    try:
        import mss
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("Screen capture dependencies are missing. Reinstall Lumen.") from exc

    with mss.mss() as sct:
        monitors = sct.monitors
        if len(monitors) < 2:
            raise RuntimeError("No desktop display was found.")
        image = np.asarray(sct.grab(monitors[1]), dtype=np.uint8)
    rgb = image[:, :, :3][:, :, ::-1].copy()
    height, width = rgb.shape[:2]
    if width > maximum_width:
        new_height = max(1, round(height * maximum_width / width))
        from PIL import Image

        rgb = np.asarray(
            Image.fromarray(rgb).resize((maximum_width, new_height), Image.Resampling.LANCZOS)
        )
    return rgb


def _ffmpeg_executable() -> str | None:
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg

        candidate = imageio_ffmpeg.get_ffmpeg_exe()
        if Path(candidate).is_file():
            return candidate
    except (ImportError, OSError, RuntimeError):
        pass
    return None


def available_video_encoders() -> set[str]:
    """Return hardware H.264 encoders compiled into the available FFmpeg binary."""
    executable = _ffmpeg_executable()
    if not executable:
        return set()
    try:
        result = subprocess.run(
            [executable, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    output = result.stdout + result.stderr
    return {
        key
        for key, codec in HARDWARE_ENCODERS.items()
        if codec in output
    }


def _encoder_options(encoder: str) -> list[str]:
    codec = HARDWARE_ENCODERS[encoder]
    if encoder == "vaapi":
        return [
            "-filter_hw_device", "va",
            "-vf", "format=nv12,hwupload",
            "-c:v", codec,
        ]
    if encoder == "qsv":
        return [
            "-filter_hw_device", "hw",
            "-vf", "format=nv12,hwupload=extra_hw_frames=64",
            "-c:v", codec, "-preset", "veryfast", "-look_ahead", "0",
        ]
    if encoder == "nvenc":
        return ["-c:v", codec, "-preset", "p1", "-tune", "ll", "-rc", "cbr"]
    if encoder == "amf":
        return ["-c:v", codec, "-usage", "ultralowlatency", "-quality", "speed", "-rc", "cbr"]
    return ["-c:v", codec, "-realtime", "1", "-allow_sw", "0"]


def _ffmpeg_command(
    executable: str,
    encoder: str,
    width: int,
    height: int,
    fps: int,
    *,
    probe: bool,
) -> list[str]:
    command = [executable, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if encoder == "vaapi":
        device = os.getenv("LUMEN_VAAPI_DEVICE", "/dev/dri/renderD128")
        command.extend(["-init_hw_device", f"vaapi=va:{device}"])
    elif encoder == "qsv":
        command.extend(["-init_hw_device", "qsv=hw"])
    command.extend([
        "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{width}x{height}", "-framerate", str(fps),
        "-i", "pipe:0", "-an",
    ])
    command.extend(_encoder_options(encoder))
    if encoder not in {"vaapi", "qsv"}:
        command.extend(["-pix_fmt", "yuv420p"])
    command.extend([
        "-profile:v", "baseline",
        "-b:v", "6M", "-maxrate", "6M", "-bufsize", "12M",
        "-g", str(fps * 2), "-bf", "0", "-flags", "low_delay",
    ])
    if probe:
        command.extend(["-frames:v", "1", "-f", "null", "-"])
    else:
        command.extend([
            "-bsf:v", "h264_metadata=aud=insert",
            "-flush_packets", "1", "-f", "h264", "pipe:1",
        ])
    return command


def _probe_encoder(executable: str, encoder: str, frame) -> bool:
    height, width = frame.shape[:2]
    command = _ffmpeg_command(executable, encoder, width, height, 30, probe=True)
    try:
        result = subprocess.run(
            command,
            input=frame.tobytes(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=12,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if result.returncode:
        logger.info(
            "Hardware encoder %s did not initialise: %s",
            encoder,
            result.stderr.decode("utf-8", errors="replace")[-500:],
        )
        return False
    return True


def _start_codes(data: bytearray) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    index = 0
    length = len(data)
    while index + 3 < length:
        if data[index:index + 4] == b"\x00\x00\x00\x01":
            found.append((index, 4))
            index += 4
        elif data[index:index + 3] == b"\x00\x00\x01":
            found.append((index, 3))
            index += 3
        else:
            index += 1
    return found


class DesktopVideoTrack:
    """Factory for the software aiortc screen track (kept as the safe fallback)."""

    @staticmethod
    def create(max_width: int = 1920):
        try:
            import numpy as np
            from aiortc import VideoStreamTrack
            from av import VideoFrame
        except ImportError as exc:  # pragma: no cover - depends on release extras
            raise RuntimeError(
                "Screen streaming dependencies are missing. Install Lumen with its full dependencies."
            ) from exc

        class _Track(VideoStreamTrack):
            def __init__(self) -> None:
                super().__init__()
                self.max_width = max(640, min(max_width, 3840))

            async def recv(self):
                if self.readyState == "ended":
                    raise RuntimeError("Screen capture has stopped")
                pts, time_base = await self.next_timestamp()
                try:
                    rgb = await asyncio.to_thread(_grab_screen, self.max_width)
                except Exception:
                    logger.exception("Screen capture failed")
                    await asyncio.sleep(0.25)
                    rgb = np.zeros((720, 1280, 3), dtype=np.uint8)
                frame = VideoFrame.from_ndarray(rgb, format="rgb24")
                frame.pts = pts
                frame.time_base = time_base
                return frame

        return _Track()


class FFmpegH264Track(VideoStreamTrack):
    """Low-latency H.264 packet track backed by FFmpeg's platform hardware encoder."""

    def __init__(self, encoder: str, max_width: int, initial_frame) -> None:
        super().__init__()
        self._packet_type = Packet
        self._encoder = encoder
        self._max_width = max_width
        self._fps = 30
        self._pts = 0
        self._frames: queue.Queue[bytes | None] = queue.Queue(maxsize=4)
        self._access_unit = bytearray()
        self._has_vcl = False
        self._reader_error: str | None = None
        self._stopped = False
        self._stop_event = threading.Event()
        executable = _ffmpeg_executable()
        if not executable:
            raise RuntimeError("FFmpeg was not found. Install FFmpeg or use Automatic/Software encoding.")
        height, width = initial_frame.shape[:2]
        command = _ffmpeg_command(executable, encoder, width, height, self._fps, probe=False)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                creationflags=creationflags,
            )
        except OSError as exc:
            raise RuntimeError(f"Could not start FFmpeg's {HARDWARE_ENCODERS[encoder]} encoder: {exc}") from exc
        self._reader = threading.Thread(target=self._read_output, name="LumenEncoderOutput", daemon=True)
        self._producer = threading.Thread(
            target=self._capture_loop,
            args=(initial_frame,),
            name="LumenEncoderCapture",
            daemon=True,
        )
        self._reader.start()
        self._producer.start()

    @property
    def kind(self) -> str:
        return "video"

    @property
    def hardware_encoder(self) -> str:
        return self._encoder

    def _enqueue_access_unit(self) -> None:
        if not self._has_vcl or not self._access_unit:
            self._access_unit.clear()
            self._has_vcl = False
            return
        payload = bytes(self._access_unit)
        self._access_unit.clear()
        self._has_vcl = False
        try:
            self._frames.put_nowait(payload)
        except queue.Full:
            try:
                self._frames.get_nowait()
            except queue.Empty:
                pass
            try:
                self._frames.put_nowait(payload)
            except queue.Full:
                pass

    def _consume_nal(self, nal: bytes) -> None:
        starts = _start_codes(bytearray(nal))
        if not starts:
            return
        start, prefix = starts[0]
        if len(nal) <= start + prefix:
            return
        nal_type = nal[start + prefix] & 0x1F
        if nal_type == 9:  # Access Unit Delimiter
            if self._has_vcl:
                self._enqueue_access_unit()
            self._access_unit.extend(nal)
            return
        self._access_unit.extend(nal)
        if 1 <= nal_type <= 5:
            self._has_vcl = True

    def _read_output(self) -> None:
        assert self._process.stdout is not None
        buffer = bytearray()
        try:
            while True:
                chunk = self._process.stdout.read(65536)
                if not chunk:
                    break
                buffer.extend(chunk)
                starts = _start_codes(buffer)
                if len(starts) < 2:
                    continue
                for index in range(len(starts) - 1):
                    start = starts[index][0]
                    end = starts[index + 1][0]
                    self._consume_nal(bytes(buffer[start:end]))
                buffer = buffer[starts[-1][0]:]
            if buffer:
                self._consume_nal(bytes(buffer))
            self._enqueue_access_unit()
        except Exception as exc:
            self._reader_error = str(exc)
            logger.exception("FFmpeg output reader failed")
        finally:
            try:
                self._frames.put_nowait(None)
            except queue.Full:
                try:
                    self._frames.get_nowait()
                    self._frames.put_nowait(None)
                except queue.Empty:
                    pass

    def _write_frame(self, data: bytes) -> None:
        assert self._process.stdin is not None
        remaining = memoryview(data)
        while remaining:
            written = self._process.stdin.write(remaining)
            if written is None or written <= 0:
                raise BrokenPipeError("FFmpeg input pipe stopped accepting frame data")
            remaining = remaining[written:]
        self._process.stdin.flush()

    def _capture_loop(self, initial_frame) -> None:
        frame = initial_frame
        try:
            while not self._stop_event.is_set():
                started = time.monotonic()
                if frame is None:
                    frame = _grab_screen(self._max_width)
                self._write_frame(frame.tobytes())
                frame = None
                delay = (1 / self._fps) - (time.monotonic() - started)
                if delay > 0:
                    self._stop_event.wait(delay)
        except (BrokenPipeError, OSError) as exc:
            self._reader_error = f"FFmpeg stopped accepting frames: {exc}"
        except Exception as exc:
            self._reader_error = str(exc)
            logger.exception("Hardware encoder capture loop failed")
        finally:
            try:
                if self._process.stdin:
                    self._process.stdin.close()
            except OSError:
                pass

    async def recv(self):
        if self._stopped:
            raise RuntimeError("Video capture has stopped")
        try:
            encoded = await asyncio.to_thread(self._frames.get, True, 3.0)
            if encoded is None:
                detail = self._reader_error or "FFmpeg stopped producing frames."
                raise RuntimeError(detail)
            if self._process.poll() is not None and not encoded:
                detail = self._reader_error or "FFmpeg exited while encoding."
                raise RuntimeError(f"The {self._encoder} encoder stopped: {detail}")
            packet = self._packet_type(encoded)
            packet.pts = self._pts
            packet.time_base = Fraction(1, self._fps)
            self._pts += 1
            return packet
        except queue.Empty as exc:
            detail = self._reader_error or "No encoded video frame arrived before the timeout."
            raise RuntimeError(f"The {self._encoder} encoder timed out: {detail}") from exc

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._stop_event.set()
        if self._producer.is_alive():
            self._producer.join(timeout=1.5)
        try:
            self._process.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=1.0)
        if self._process.stdout:
            self._process.stdout.close()
        if self._reader.is_alive():
            self._reader.join(timeout=0.5)
        super().stop()


def create_video_track(max_width: int = 1920, preferred_encoder: str = "auto"):
    """Choose a working platform encoder, then fall back to aiortc software encoding."""
    preferred = (preferred_encoder or "auto").lower()
    if preferred == "software":
        return DesktopVideoTrack.create(max_width)

    executable = _ffmpeg_executable()
    if not executable:
        if preferred != "auto":
            raise RuntimeError("FFmpeg was not found. Install FFmpeg or select Automatic encoding.")
        return DesktopVideoTrack.create(max_width)

    try:
        initial = _grab_screen(max_width)
    except (OSError, RuntimeError, ImportError):
        logger.info("Could not probe the display for hardware encoding; using software capture.")
        return DesktopVideoTrack.create(max_width)
    compiled = available_video_encoders()
    order = {
        "windows": ["nvenc", "qsv", "amf", "vaapi"],
        "linux": ["nvenc", "qsv", "vaapi", "amf"],
        "darwin": ["videotoolbox"],
    }.get(platform.system().lower(), list(HARDWARE_ENCODERS))
    candidates = order if preferred == "auto" else [preferred]
    if any(item not in HARDWARE_ENCODERS for item in candidates):
        raise ValueError(f"Unknown video encoder: {preferred}")

    for candidate in candidates:
        if candidate not in compiled:
            continue
        if _probe_encoder(executable, candidate, initial):
            try:
                track = FFmpegH264Track(candidate, max_width, initial)
            except Exception:
                if preferred != "auto":
                    raise
                logger.exception("Could not start %s after its probe succeeded; trying software encoding.", candidate)
                continue
            logger.info("Using hardware video encoder: %s", HARDWARE_ENCODERS[candidate])
            return track

    if preferred != "auto":
        codec = HARDWARE_ENCODERS[preferred]
        raise RuntimeError(
            f"{codec} is not available or could not initialise. Check FFmpeg, the graphics driver, "
            "and OS permissions, or select Automatic encoding."
        )
    logger.info("No usable hardware H.264 encoder found; using software encoding.")
    return DesktopVideoTrack.create(max_width)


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
                speaker = sc.default_speaker()
                self.recorder = speaker.recorder(samplerate=48000, channels=2)
                self.recorder.__enter__()
                self.timestamp = 0

            async def recv(self):
                if self.readyState == "ended":
                    raise RuntimeError("System audio capture has stopped")
                samples = await asyncio.to_thread(self.recorder.record, numframes=960)
                samples = np.asarray(samples, dtype=np.float32)
                if samples.ndim == 1:
                    samples = np.column_stack((samples, samples))
                if samples.shape[1] == 1:
                    samples = np.repeat(samples, 2, axis=1)
                samples = samples[:960, :2]
                if samples.shape[0] < 960:
                    padding = np.zeros((960 - samples.shape[0], 2), dtype=np.float32)
                    samples = np.concatenate((samples, padding), axis=0)
                pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
                frame = AudioFrame(format="s16", layout="stereo", samples=960)
                frame.planes[0].update(pcm.tobytes())
                frame.sample_rate = 48000
                frame.pts = self.timestamp
                frame.time_base = Fraction(1, 48000)
                self.timestamp += 960
                return frame

            def stop(self) -> None:
                if self.readyState == "ended":
                    return
                try:
                    self.recorder.__exit__(None, None, None)
                finally:
                    super().stop()

        return _Track()



def media_capabilities() -> dict[str, object]:
    """Describe the FFmpeg and system-output audio features available on this computer."""
    executable = _ffmpeg_executable()
    encoders = sorted(available_video_encoders())
    audio_name = ""
    audio_error = ""
    try:
        import soundcard as sc

        speaker = sc.default_speaker()
        audio_name = str(getattr(speaker, "name", "") or "Default output device")
    except (ImportError, OSError, RuntimeError) as exc:
        audio_error = str(exc)[:180]
    return {
        "ffmpeg": executable or "",
        "hardware_encoders": encoders,
        "audio_output": audio_name,
        "audio_error": audio_error,
    }
