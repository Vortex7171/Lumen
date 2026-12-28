from fastapi.testclient import TestClient

from lumen import e2e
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


def local_join(code):
    nonce = "ab" * 16
    key = e2e.pairing_key(code, nonce)
    proof = e2e.sign(key, "join", "viewer-device-01", nonce)
    auth = {"mode": "pair", "nonce": nonce, "proof": proof}
    return key, nonce, {"device_id": "viewer-device-01", "device_name": "Test Viewer", "auth": auth}


def test_local_pairing_rejects_wrong_code(tmp_path):
    app = create_host_app(make_config(), trust_store=DeviceTrustStore(tmp_path))
    with TestClient(app) as client, client.websocket_connect("/ws/local") as socket:
        socket.send_json(local_join("WXYZ-QRST-UVWX")[2])
        assert socket.receive_json()["type"] == "error"


def test_local_pairing_signs_the_offer_and_checks_the_answer(monkeypatch, tmp_path):
    app = create_host_app(make_config(), trust_store=DeviceTrustStore(tmp_path))
    runtime = app.state.runtime

    async def fake_start_peer(peer_id, send, ice_servers=None):
        await send({"type": "offer", "peer_id": peer_id, "sdp": "fake-offer", "sdp_type": "offer"})

    async def fake_accept_answer(peer_id, sdp, sdp_type="answer"):
        assert (peer_id, sdp) == ("local", "fake-answer")

    monkeypatch.setattr(runtime, "start_peer", fake_start_peer)
    monkeypatch.setattr(runtime, "accept_answer", fake_accept_answer)
    key, nonce, join = local_join("abcd-efgh-jklm")
    with TestClient(app) as client, client.websocket_connect("/ws/local") as socket:
        socket.send_json(join)
        assert socket.receive_json()["type"] == "joined"
        offer = socket.receive_json()
        assert e2e.verify(key, offer["mac"], "offer", nonce, offer["nonce"], "fake-offer")
        mac = e2e.sign(key, "answer", nonce, offer["nonce"], "fake-offer", "fake-answer")
        socket.send_json({"type": "answer", "sdp": "fake-answer", "mac": mac})
        socket.send_json({"type": "close"})
    assert runtime.trust_store.key_for("viewer-device-01") == e2e.device_key(key, "viewer-device-01", nonce)
