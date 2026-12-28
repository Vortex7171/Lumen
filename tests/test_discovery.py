import asyncio

from lumen.discovery import discover, start_responder


def test_hosts_are_found_on_the_network():
    async def scenario():
        transport = await start_responder("abc123def456", "Desk", 47821, listen_port=47999)
        try:
            return await asyncio.to_thread(discover, 0.5, 47999, {"127.0.0.1"})
        finally:
            transport.close()

    assert asyncio.run(scenario()) == [
        {"host_id": "abc123def456", "name": "Desk", "address": "http://127.0.0.1:47821"}
    ]
