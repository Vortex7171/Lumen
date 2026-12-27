from lumen.config import RelayConfig
from lumen.ice import ice_server_payload


def test_external_turn_credentials_are_forwarded():
    config = RelayConfig(
        stun_urls=("stun:stun.example.test:3478",),
        turn_urls=("turn:turn.example.test:443?transport=tcp",),
        turn_realm="lumen",
        turn_shared_secret=None,
        external_turn_username="short-lived-user",
        external_turn_credential="short-lived-secret",
    )

    payload = ice_server_payload(config, "client-1")

    assert payload == [
        {"urls": ["stun:stun.example.test:3478"]},
        {
            "urls": ["turn:turn.example.test:443?transport=tcp"],
            "username": "short-lived-user",
            "credential": "short-lived-secret",
        },
    ]


def test_coturn_rest_credentials_still_work():
    config = RelayConfig(
        stun_urls=(),
        turn_urls=("turn:turn.example.test:3478?transport=udp",),
        turn_realm="lumen",
        turn_shared_secret="test-secret",
    )

    payload = ice_server_payload(config, "client-1")

    assert len(payload) == 1
    assert payload[0]["urls"] == ["turn:turn.example.test:3478?transport=udp"]
    assert payload[0]["username"].endswith(":client-1")
    assert payload[0]["credential"]
