import time

from fastapi.testclient import TestClient

from lumen.config import RelayConfig
from lumen.relay import RelayRuntime, create_relay_app


CODE = "ABCD-EFGH-JKLM"
HOST_ID = "a1b2c3d4e5f6"


def relay_config():
    return RelayConfig(
        stun_urls=("stun:stun.example.test:3478",),
        turn_urls=("turn:turn.example.test:3478?transport=udp",),
        turn_realm="test",
        turn_shared_secret="test-secret",
        turn_ttl=600,
        max_hosts=10,
        max_message_bytes=16384,
    )


def test_health_and_static_client_are_served():
    with TestClient(create_relay_app(relay_config())) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        health = response.json()
        assert health["ok"] is True
        assert health["online_hosts"] == 0
        assert health["active_sessions"] == 0
        assert health["turn_available"] is True
        assert health["media_policy"] == "direct-first"
        assert health["stun_servers"] == 1
        assert "Lumen" in client.get("/").text


def test_host_and_client_exchange_offer_answer_messages():
    app = create_relay_app(relay_config())
    with TestClient(app) as client:
        with client.websocket_connect("/v1/signal/host") as host:
            host.send_json({"op": "register", "host_id": HOST_ID, "name": "Test PC", "access_code": CODE})
            assert host.receive_json() == {"type": "registered", "host_id": HOST_ID}
            with client.websocket_connect("/v1/signal/client") as viewer:
                viewer.send_json({
                    "op": "join",
                    "host_id": HOST_ID,
                    "access_code": CODE,
                    "device_id": "viewer-device-01",
                    "device_name": "Test Viewer",
                })
                joined = viewer.receive_json()
                assert joined["type"] == "joined"
                assert joined["host_name"] == "Test PC"
                assert joined["ice_servers"][0]["urls"] == ["stun:stun.example.test:3478"]
                peer_joined = host.receive_json()
                assert peer_joined["type"] == "peer_joined"
                assert peer_joined["peer_id"] == joined["peer_id"]
                assert peer_joined["device_id"] == "viewer-device-01"
                assert peer_joined["device_name"] == "Test Viewer"
                host.send_json({
                    "type": "device_trusted",
                    "peer_id": joined["peer_id"],
                    "device_id": "viewer-device-01",
                    "token": "trusted-token-for-test-device",
                })
                assert viewer.receive_json()["type"] == "device_trusted"
                host.send_json({"type": "offer", "peer_id": joined["peer_id"], "sdp": "test-offer", "sdp_type": "offer"})
                assert viewer.receive_json()["sdp"] == "test-offer"
                viewer.send_json({"type": "answer", "sdp": "test-answer"})
                answer = host.receive_json()
                assert answer["type"] == "answer"
                assert answer["peer_id"] == joined["peer_id"]
                assert answer["sdp"] == "test-answer"


def test_wrong_access_code_is_rejected():
    with TestClient(create_relay_app(relay_config())) as client:
        with client.websocket_connect("/v1/signal/host") as host:
            host.send_json({"op": "register", "host_id": HOST_ID, "name": "Test PC", "access_code": CODE})
            assert host.receive_json()["type"] == "registered"
            with client.websocket_connect("/v1/signal/client") as viewer:
                viewer.send_json({"op": "join", "host_id": HOST_ID, "access_code": "WXYZ-QRST-UVWX"})
                assert viewer.receive_json()["type"] == "error"


def test_turn_credentials_are_ephemeral_and_stun_is_preserved():
    import base64
    import hashlib
    import hmac

    from lumen.ice import ice_server_payload

    config = relay_config()
    payload = ice_server_payload(config, "host-peer")
    assert payload[0]["urls"] == ["stun:stun.example.test:3478"]
    turn = payload[1]
    username = turn["username"]
    expected = base64.b64encode(hmac.new(b"test-secret", username.encode(), hashlib.sha1).digest()).decode()
    assert turn["credential"] == expected
    assert turn["urls"] == ["turn:turn.example.test:3478?transport=udp"]



def test_turn_media_relay_can_be_forced_for_internet_sessions():
    from dataclasses import replace

    config = replace(relay_config(), force_media_relay=True)
    with TestClient(create_relay_app(config)) as client:
        with client.websocket_connect("/v1/signal/host") as host:
            host.send_json({"op": "register", "host_id": HOST_ID, "name": "Test PC", "access_code": CODE})
            assert host.receive_json()["type"] == "registered"
            with client.websocket_connect("/v1/signal/client") as viewer:
                viewer.send_json({
                    "op": "join",
                    "host_id": HOST_ID,
                    "access_code": CODE,
                    "device_id": "viewer-device-01",
                    "device_name": "Test Viewer",
                })
                joined = viewer.receive_json()
                assert joined["type"] == "joined"
                assert joined["force_media_relay"] is True
                assert any(
                    str(url).startswith("turn:")
                    for server in joined["ice_servers"]
                    for url in (server["urls"] if isinstance(server["urls"], list) else [server["urls"]])
                )
                assert host.receive_json()["type"] == "peer_joined"



def test_failed_join_rate_limit_table_discards_expired_addresses():
    runtime = RelayRuntime(relay_config())
    now = time.monotonic()
    runtime.failed_joins = {
        f"expired-{index}": [now - 120]
        for index in range(2050)
    }
    runtime.failed_joins["recent"] = [now - 5]

    assert runtime._allowed_join_attempt("new-address") is True
    assert "recent" in runtime.failed_joins
    assert "expired-0" not in runtime.failed_joins
    assert len(runtime.failed_joins) <= 3
