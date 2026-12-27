"""Find computers that are hosting on the same network.

A viewer broadcasts a short question and every host answers with its name, Host ID and port.
Knowing these grants nothing: connecting still takes a pairing code or a paired device.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import socket
import time
from contextlib import suppress

logger = logging.getLogger("lumen.discovery")
DISCOVERY_PORT = 47820
QUERY = b"LUMEN-DISCOVER-1"


def _is_local(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.is_private or ip.is_link_local


class _Responder(asyncio.DatagramProtocol):
    def __init__(self, reply: bytes) -> None:
        self.reply = reply
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        # Never answer the public internet.
        if data == QUERY and self.transport and _is_local(addr[0]):
            self.transport.sendto(self.reply, addr)


async def start_responder(
    host_id: str, name: str, port: int, listen_port: int = DISCOVERY_PORT
) -> asyncio.DatagramTransport | None:
    reply = json.dumps({"lumen": 1, "host_id": host_id, "name": name[:64], "port": port}).encode()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", listen_port))
        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: _Responder(reply), sock=sock
        )
    except OSError as exc:
        sock.close()
        logger.warning("Other computers will not find this one automatically: %s", exc)
        return None
    return transport


def _broadcast_targets() -> set[str]:
    targets = {"255.255.255.255"}
    addresses: set[str] = set()
    with suppress(OSError):
        addresses.update(
            item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        )
    with suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        addresses.add(probe.getsockname()[0])
    for address in addresses:
        if _is_local(address) and not address.startswith("127."):
            # Home networks are almost always /24.
            targets.add(address.rsplit(".", 1)[0] + ".255")
    return targets


def discover(
    timeout: float = 0.7, port: int = DISCOVERY_PORT, targets: set[str] | None = None
) -> list[dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in targets or _broadcast_targets():
            with suppress(OSError):
                sock.sendto(QUERY, (target, port))
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                data, addr = sock.recvfrom(1024)
                item = json.loads(data)
                host_id = str(item["host_id"])
                service_port = int(item["port"])
                if item.get("lumen") != 1 or not host_id.isalnum() or not 6 <= len(host_id) <= 20:
                    continue
                if not _is_local(addr[0]) or not 0 < service_port < 65536:
                    continue
                found[host_id] = {
                    "host_id": host_id,
                    "name": str(item.get("name", "Computer"))[:64],
                    "address": f"http://{addr[0]}:{service_port}",
                }
            except TimeoutError:
                break
            except (OSError, ValueError, KeyError, TypeError):
                continue
    return sorted(found.values(), key=lambda item: item["name"].casefold())
