from __future__ import annotations

import hashlib
import hmac
import re
import secrets

HOST_ID_RE = re.compile(r"^[a-z0-9]{6,20}$")
CODE_RE = re.compile(r"^[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{4}-[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{4}-[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{4}$")


def normalize_code(value: str) -> str:
    return value.strip().upper().replace(" ", "")


def valid_host_id(value: str) -> bool:
    return bool(HOST_ID_RE.fullmatch(value))


def valid_access_code(value: str) -> bool:
    return bool(CODE_RE.fullmatch(normalize_code(value)))


def code_digest(code: str, pepper: bytes) -> bytes:
    return hmac.new(pepper, normalize_code(code).encode("ascii"), hashlib.sha256).digest()


def secure_equal(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


def new_peer_id() -> str:
    return secrets.token_urlsafe(12)
