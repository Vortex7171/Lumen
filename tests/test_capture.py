from types import SimpleNamespace

import numpy as np
import pytest

from lumen import capture


def test_available_video_encoders_reports_supported_ffmpeg_codecs(monkeypatch):
    monkeypatch.setattr(capture, "_ffmpeg_executable", lambda: "ffmpeg")
    monkeypatch.setattr(
        capture.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=" V....D h264_nvenc\n V....D h264_qsv\n",
            stderr="",
        ),
    )
    assert capture.available_video_encoders() == {"nvenc", "qsv"}


def test_automatic_encoder_falls_back_to_software(monkeypatch):
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    software_track = object()
    monkeypatch.setattr(capture, "_ffmpeg_executable", lambda: "ffmpeg")
    monkeypatch.setattr(capture, "_grab_screen", lambda _width: frame)
    monkeypatch.setattr(capture, "available_video_encoders", lambda: set())
    monkeypatch.setattr(capture.DesktopVideoTrack, "create", lambda _width: software_track)

    assert capture.create_video_track(preferred_encoder="auto") is software_track


def test_explicit_hardware_encoder_reports_missing_ffmpeg_codec(monkeypatch):
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    monkeypatch.setattr(capture, "_ffmpeg_executable", lambda: "ffmpeg")
    monkeypatch.setattr(capture, "_grab_screen", lambda _width: frame)
    monkeypatch.setattr(capture, "available_video_encoders", lambda: set())

    with pytest.raises(RuntimeError, match="h264_nvenc"):
        capture.create_video_track(preferred_encoder="nvenc")


def test_annex_b_start_code_parser_handles_three_and_four_byte_prefixes():
    data = bytearray(b"\x00\x00\x01\x67abc\x00\x00\x00\x01\x68def")
    assert capture._start_codes(data) == [(0, 3), (7, 4)]



def test_hardware_encoder_writes_all_partial_pipe_writes():
    class PartialPipe:
        def __init__(self):
            self.data = bytearray()
            self.flush_count = 0

        def write(self, data):
            amount = min(3, len(data))
            self.data.extend(data[:amount])
            return amount

        def flush(self):
            self.flush_count += 1

    track = object.__new__(capture.FFmpegH264Track)
    pipe = PartialPipe()
    track._process = SimpleNamespace(stdin=pipe)

    track._write_frame(b"abcdefghij")

    assert pipe.data == b"abcdefghij"
    assert pipe.flush_count == 1



def test_media_capabilities_reports_ffmpeg_and_audio_backend(monkeypatch):
    monkeypatch.setattr(capture, "_ffmpeg_executable", lambda: "/usr/bin/ffmpeg")
    monkeypatch.setattr(capture, "available_video_encoders", lambda: {"nvenc", "qsv"})

    class Speaker:
        name = "Test speakers"

    class FakeSoundCard:
        @staticmethod
        def default_speaker():
            return Speaker()

    import sys

    monkeypatch.setitem(sys.modules, "soundcard", FakeSoundCard)
    result = capture.media_capabilities()

    assert result["ffmpeg"] == "/usr/bin/ffmpeg"
    assert result["hardware_encoders"] == ["nvenc", "qsv"]
    assert result["audio_output"] == "Test speakers"
    assert result["audio_error"] == ""
