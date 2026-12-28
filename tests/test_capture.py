from types import SimpleNamespace

from lumen import capture


def test_output_size_is_even_and_keeps_aspect():
    assert capture.output_size(2560, 1440, 1920) == (1920, 1080)
    assert capture.output_size(1367, 769, 7680) == (1366, 768)


def test_stream_settings_are_clamped():
    settings = capture.StreamSettings(monitor=0, fps=999, bitrate_kbps=1).clamped()
    assert (settings.monitor, settings.fps, settings.bitrate_kbps) == (1, 144, 1000)


def test_flv_parser_prepends_parameter_sets_to_keyframes():
    parser = capture.FlvH264Parser()
    record = bytes([1, 100, 0, 31, 0xFF, 0xE1, 0, 2]) + b"gS" + bytes([1, 0, 2]) + b"hP"
    assert parser.tag(bytes([0x17, 0, 0, 0, 0]) + record) is None
    nal = (3).to_bytes(4, "big") + b"abc"
    start = capture.START_CODE
    assert parser.tag(bytes([0x17, 1, 0, 0, 0]) + nal) == start + b"gS" + start + b"hP" + start + b"abc"
    assert parser.tag(bytes([0x27, 1, 0, 0, 0]) + nal) == start + b"abc"


def test_available_video_encoders_reports_supported_ffmpeg_codecs(monkeypatch):
    monkeypatch.setattr(capture, "_ffmpeg_executable", lambda: "ffmpeg")
    monkeypatch.setattr(
        capture.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout=" V....D libx264\n V....D h264_nvenc\n V....D h264_qsv\n", stderr=""
        ),
    )
    assert capture.available_video_encoders() == {"nvenc", "qsv"}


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
