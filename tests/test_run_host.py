from run_host import build_host_argv


def test_bundled_host_starts_without_subcommand():
    assert build_host_argv(["Lumen.exe"]) == ["Lumen.exe", "host"]


def test_bundled_host_accepts_optional_host_subcommand():
    assert build_host_argv(["Lumen.exe", "host"]) == ["Lumen.exe", "host"]


def test_bundled_host_preserves_options_without_subcommand():
    assert build_host_argv(["Lumen.exe", "--port", "47822"]) == [
        "Lumen.exe",
        "host",
        "--port",
        "47822",
    ]


def test_bundled_host_preserves_options_after_optional_subcommand():
    assert build_host_argv(["Lumen.exe", "host", "--port", "47822"]) == [
        "Lumen.exe",
        "host",
        "--port",
        "47822",
    ]
