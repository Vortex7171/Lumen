from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

from .config import RelayConfig


def ice_server_payload(config: RelayConfig, subject: str) -> list[dict[str, Any]]:
    """Build WebRTC ICE server config, including time-limited coturn REST credentials."""
    servers: list[dict[str, Any]] = []
    if config.stun_urls:
        servers.append({"urls": list(config.stun_urls)})
    if config.turn_urls and config.external_turn_username and config.external_turn_credential:
        servers.append({
            "urls": list(config.turn_urls),
            "username": config.external_turn_username,
            "credential": config.external_turn_credential,
        })
    elif config.turn_urls and config.turn_shared_secret:
        username = f"{int(time.time()) + config.turn_ttl}:{subject[:64]}"
        digest = hmac.new(
            config.turn_shared_secret.encode("utf-8"), username.encode("utf-8"), hashlib.sha1
        ).digest()
        credential = base64.b64encode(digest).decode("ascii")
        servers.append({"urls": list(config.turn_urls), "username": username, "credential": credential})
    return servers
