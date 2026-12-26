from fastapi.testclient import TestClient

from lumen.config import HostConfig
from lumen.host import create_host_app
from lumen.trust import DeviceTrustStore


def make_config():
    return HostConfig(
        bind="127.0.0.1",
        port=47821,
        name="Test Desktop",
        host_id="a1b2c3d4e5f6",
        access_code="ABCD-EFGH-JKLM",
        relay_url=None,
        allow_input=False,
        max_width=1280,
    )


def test_host_info_and_client_assets():
    with TestClient(create_host_app(make_config())) as client:
        info = client.get("/api/info").json()
        assert info["name"] == "Test Desktop"
        assert info["host_id"] == "a1b2c3d4e5f6"
        assert info["allow_input"] is False
        assert "Lumen" in client.get("/").text
        assert client.get("/static/app.js").status_code == 200


def test_local_pairing_rejects_wrong_code():
    with TestClient(create_host_app(make_config())) as client:
        with client.websocket_connect("/ws/local") as socket:
            socket.send_json({"access_code": "WXYZ-QRST-UVWX"})
            assert socket.receive_json()["type"] == "error"


def test_local_pairing_accepts_code_and_sends_offer(monkeypatch, tmp_path):
    app = create_host_app(make_config(), trust_store=DeviceTrustStore(tmp_path))
    runtime = app.state.runtime

    async def fake_start_peer(peer_id, send, ice_servers=None):
        await send({"type": "offer", "peer_id": peer_id, "sdp": "fake-offer", "sdp_type": "offer"})

    async def fake_accept_answer(peer_id, sdp, sdp_type="answer"):
        assert peer_id == "local"
        assert sdp == "fake-answer"

    monkeypatch.setattr(runtime, "start_peer", fake_start_peer)
    monkeypatch.setattr(runtime, "accept_answer", fake_accept_answer)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/local") as socket:
            socket.send_json({
                "access_code": "abcd-efgh-jklm",
                "device_id": "viewer-device-01",
                "device_name": "Test Viewer",
            })
            paired = socket.receive_json()
            assert paired["type"] == "device_trusted"
            assert len(paired["token"]) >= 32
            joined = socket.receive_json()
            assert joined["type"] == "joined"
            offer = socket.receive_json()
            assert offer["type"] == "offer"
            socket.send_json({"type": "answer", "sdp": "fake-answer"})
            socket.send_json({"type": "close"})
