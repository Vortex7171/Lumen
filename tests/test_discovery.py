import asyncio

from lumen.config import HostConfig
from lumen.discovery import discover, start_responder
from lumen.host import HostRuntime
from lumen.trust import DeviceTrustStore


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


def test_pairing_code_works_once(tmp_path, monkeypatch):
    monkeypatch.delenv("LUMEN_ACCESS_CODE", raising=False)
    code = "ABCD-EFGH-JKLM"
    runtime = HostRuntime(
        HostConfig(host_id="abc123def456", access_code=code), DeviceTrustStore(tmp_path)
    )
    paired, token = runtime.authorize_device("device-one-1", "Laptop", access_code=code)
    assert paired and token
    assert runtime.access_code != code
    assert (tmp_path / "pairing-code").read_text().strip() == runtime.access_code
    assert runtime.authorize_device("device-two-2", "Other", access_code=code) == (False, None)
    assert runtime.authorize_device("device-one-1", "Laptop", token)[0]
