"""End-to-end authentication between a viewer and a host.

WebRTC already encrypts the stream (DTLS-SRTP), but only as safely as the two ends learn each
other's certificate fingerprints, and those travel in the SDP through the relay. So both ends
MAC the SDP with a secret the relay never sees: the pairing code the first time, then a device
key derived from it. A relay or anyone on the path cannot read, change or join a session.
"""

from __future__ import annotations

import hashlib
import hmac
import re

from .security import normalize_code

PROTOCOL = 2
ITERATIONS = 200_000
_NONCE = re.compile(r"^[0-9a-f]{32}$")


def pairing_key(code: str, client_nonce: str) -> bytes:
    """Deliberately slow, so a recorded handshake cannot be used to guess the code."""
    salt = f"lumen-pair-v1|{client_nonce}".encode()
    return hashlib.pbkdf2_hmac("sha256", normalize_code(code).encode(), salt, ITERATIONS)


def sign(key: bytes, *parts: str) -> str:
    # Length prefixes keep one field from bleeding into the next.
    message = "".join(f"{len(part.encode())}:{part}" for part in parts)
    return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()


def verify(key: bytes, mac: object, *parts: str) -> bool:
    return isinstance(mac, str) and mac.isascii() and hmac.compare_digest(mac, sign(key, *parts))


def device_key(pairing: bytes, device_id: str, client_nonce: str) -> bytes:
    """The long-term secret for a paired device. Both ends compute it; it is never sent."""
    return bytes.fromhex(sign(pairing, "device", device_id, client_nonce))


def valid_nonce(value: object) -> bool:
    return isinstance(value, str) and bool(_NONCE.fullmatch(value))
