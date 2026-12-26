from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


class DesktopVideoTrack:
    """Factory for the optional aiortc screen track (lazy imports keep relay installs light)."""

    @staticmethod
    def create(max_width: int = 1920):
        try:
            import mss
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

            @staticmethod
            def _grab(maximum_width: int):
                # Create MSS inside the worker thread; an MSS instance is not shared across threads.
                with mss.mss() as sct:
                    monitors = sct.monitors
                    if not monitors:
                        raise RuntimeError("No display was found")
                    monitor = monitors[1] if len(monitors) > 1 else monitors[0]
                    image = np.asarray(sct.grab(monitor), dtype=np.uint8)
                # MSS pixels are BGRA. aiortc's encoder path accepts RGB frames.
                rgb = image[:, :, :3][:, :, ::-1].copy()
                height, width = rgb.shape[:2]
                if width > maximum_width:
                    new_height = max(1, round(height * maximum_width / width))
                    try:
                        from PIL import Image

                        rgb = np.asarray(
                            Image.fromarray(rgb).resize((maximum_width, new_height), Image.Resampling.LANCZOS)
                        )
                    except Exception:
                        rgb = rgb[::2, ::2]
                return rgb

            async def recv(self):
                if self.readyState == "ended":
                    raise RuntimeError("Screen capture has stopped")
                pts, time_base = await self.next_timestamp()
                try:
                    rgb = await asyncio.to_thread(self._grab, self.max_width)
                except Exception:
                    logger.exception("Screen capture failed")
                    await asyncio.sleep(0.25)
                    rgb = np.zeros((720, 1280, 3), dtype=np.uint8)
                frame = VideoFrame.from_ndarray(rgb, format="rgb24")
                frame.pts = pts
                frame.time_base = time_base
                return frame

        return _Track()
