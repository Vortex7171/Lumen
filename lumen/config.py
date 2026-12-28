from __future__ import annotations

import os
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Lumen"
DEFAULT_HOST_PORT = 47821
DEFAULT_RELAY_PATH = "/v1/signal"
# The free shared relay every install uses by default. Change this before building a
# release if the relay moves. An https:// address is strongly preferred once it has a domain.
OFFICIAL_RELAY_URL = "http://150.241.230.233:8787"


def official_relay_url() -> str:
    return os.getenv("LUMEN_OFFICIAL_RELAY_URL", OFFICIAL_RELAY_URL).strip().rstrip("/")


def user_config_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys_platform() == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    path = base / "Lumen"
    path.mkdir(parents=True, exist_ok=True)
    return path


def sys_platform() -> str:
    import sys

    return sys.platform


def machine_name() -> str:
    return socket.gethostname()[:64] or "Desktop"


def new_host_id() -> str:
    return secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:12].lower()


def persisted_host_id() -> str:
    path = user_config_dir() / "host-id"
    try:
        value = path.read_text(encoding="utf-8").strip()
        if value.isalnum() and 6 <= len(value) <= 20:
            return value
    except OSError:
        pass
    value = new_host_id()
    try:
        path.write_text(value + "\n", encoding="utf-8")
        if os.name != "nt":
            path.chmod(0o600)
    except OSError:
        pass
    return value


def new_access_code() -> str:
    # 12 characters from an unambiguous alphabet; not a numeric PIN.
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


def persisted_access_code() -> str:
    configured = os.getenv("LUMEN_ACCESS_CODE", "").strip().upper()
    if configured and _valid_pairing_code(configured):
        return configured
    path = user_config_dir() / "pairing-code"
    try:
        value = path.read_text(encoding="utf-8").strip().upper()
        if _valid_pairing_code(value):
            return value
    except OSError:
        pass
    value = new_access_code()
    try:
        path.write_text(value + "\n", encoding="utf-8")
        if os.name != "nt":
            path.chmod(0o600)
    except OSError:
        pass
    return value


def _valid_pairing_code(value: str) -> bool:
    if len(value) != 14 or value[4] != "-" or value[9] != "-":
        return False
    alphabet = set("23456789ABCDEFGHJKLMNPQRSTUVWXYZ")
    return all(char in alphabet for char in value if char != "-")


@dataclass(frozen=True)
class HostConfig:
    bind: str = "0.0.0.0"
    port: int = DEFAULT_HOST_PORT
    name: str = machine_name()
    host_id: str = ""
    access_code: str = ""
    relay_url: str | None = None
    allow_input: bool = False
    max_width: int = 1920
    capture_audio: bool = False
    video_encoder: str = "auto"
    fps: int = 60
    bitrate_kbps: int = 15000

    @classmethod
    def from_env(cls, **overrides: object) -> HostConfig:
        values: dict[str, object] = {
            "bind": os.getenv("LUMEN_BIND", "0.0.0.0"),
            "port": int(os.getenv("LUMEN_PORT", str(DEFAULT_HOST_PORT))),
            "name": os.getenv("LUMEN_NAME", machine_name()),
            "host_id": os.getenv("LUMEN_HOST_ID", persisted_host_id()),
            "access_code": persisted_access_code(),
            "relay_url": os.getenv("LUMEN_RELAY_URL") or official_relay_url() or None,
            "allow_input": os.getenv("LUMEN_ALLOW_INPUT", "0").lower() in {"1", "true", "yes"},
            "max_width": int(os.getenv("LUMEN_MAX_WIDTH", "1920")),
            "capture_audio": os.getenv("LUMEN_CAPTURE_AUDIO", "0").lower() in {"1", "true", "yes"},
            "video_encoder": os.getenv("LUMEN_VIDEO_ENCODER", "auto").strip().lower(),
            "fps": int(os.getenv("LUMEN_FPS", "60")),
            "bitrate_kbps": int(os.getenv("LUMEN_BITRATE_KBPS", "15000")),
        }
        values.update(overrides)
        return cls(**values)  # type: ignore[arg-type]


@dataclass(frozen=True)
class RelayConfig:
    stun_urls: tuple[str, ...]
    turn_urls: tuple[str, ...]
    turn_realm: str
    turn_shared_secret: str | None
    external_turn_username: str | None = None
    external_turn_credential: str | None = None
    turn_ttl: int = 3600
    max_hosts: int = 10000
    max_message_bytes: int = 256 * 1024
    force_media_relay: bool = False

    @classmethod
    def from_env(cls) -> RelayConfig:
        stun = tuple(
            x.strip()
            for x in os.getenv(
                "STUN_URLS",
                "stun:stun.cloudflare.com:3478,stun:stun.l.google.com:19302",
            ).split(",")
            if x.strip()
        )
        turn_host = os.getenv("TURN_HOST", "").strip()
        turn_port = os.getenv("TURN_PORT", "3478")
        configured_turn_urls = os.getenv("TURN_URLS", "").strip()
        turn_urls: tuple[str, ...] = tuple(
            x.strip() for x in configured_turn_urls.split(",") if x.strip()
        )
        if not turn_urls and turn_host:
            turn_urls = (
                f"turn:{turn_host}:{turn_port}?transport=udp",
                f"turn:{turn_host}:{turn_port}?transport=tcp",
            )
        turn_secret = os.getenv("TURN_SHARED_SECRET") or None
        if turn_host:
            # coturn answers STUN too, so hole punching can run entirely on your own server.
            stun = (f"stun:{turn_host}:{turn_port}", *stun)
        external_turn_username = os.getenv("TURN_USERNAME") or None
        external_turn_credential = os.getenv("TURN_CREDENTIAL") or None
        has_turn_auth = bool(turn_secret or (external_turn_username and external_turn_credential))
        force_media_relay = (
            bool(turn_urls and has_turn_auth)
            and os.getenv("FORCE_MEDIA_RELAY", "0").lower() in {"1", "true", "yes"}
        )
        return cls(
            stun_urls=stun,
            turn_urls=turn_urls,
            turn_realm=os.getenv("TURN_REALM", "lumen"),
            turn_shared_secret=turn_secret,
            external_turn_username=external_turn_username,
            external_turn_credential=external_turn_credential,
            turn_ttl=max(300, int(os.getenv("TURN_CREDENTIAL_TTL", "3600"))),
            max_hosts=max(1, int(os.getenv("MAX_HOSTS", "10000"))),
            max_message_bytes=max(4096, int(os.getenv("MAX_SIGNAL_MESSAGE_BYTES", str(256 * 1024)))),
            force_media_relay=force_media_relay,
        )
