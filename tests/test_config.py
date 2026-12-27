from lumen.config import RelayConfig


def test_turn_is_fallback_by_default(monkeypatch):
    monkeypatch.setenv("TURN_HOST", "turn.example.test")
    monkeypatch.setenv("TURN_SHARED_SECRET", "test-shared-secret")
    monkeypatch.delenv("FORCE_MEDIA_RELAY", raising=False)

    config = RelayConfig.from_env()

    assert config.turn_urls
    assert config.force_media_relay is False


def test_force_media_relay_requires_turn_and_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("TURN_HOST", "turn.example.test")
    monkeypatch.setenv("TURN_SHARED_SECRET", "test-shared-secret")
    monkeypatch.setenv("FORCE_MEDIA_RELAY", "1")

    assert RelayConfig.from_env().force_media_relay is True

    monkeypatch.delenv("TURN_SHARED_SECRET")
    assert RelayConfig.from_env().force_media_relay is False


def test_external_turn_provider_credentials(monkeypatch):
    monkeypatch.setenv(\n        "TURN_URLS",\n        "turn:relay.example.test:443?transport=tcp,turns:relay.example.test:443?transport=tcp",\n    )
    monkeypatch.setenv("TURN_USERNAME", "temporary-user")
    monkeypatch.setenv("TURN_CREDENTIAL", "temporary-secret")
    monkeypatch.setenv("FORCE_MEDIA_RELAY", "1")
    monkeypatch.delenv("TURN_HOST", raising=False)
    monkeypatch.delenv("TURN_SHARED_SECRET", raising=False)

    config = RelayConfig.from_env()

    assert config.turn_urls == (
        "turn:relay.example.test:443?transport=tcp",
        "turns:relay.example.test:443?transport=tcp",
    )
    assert config.external_turn_username == "temporary-user"
    assert config.external_turn_credential == "temporary-secret"
    assert config.force_media_relay is True


def test_external_turn_requires_both_credentials_for_relay_only(monkeypatch):
    monkeypatch.setenv("TURN_URLS", "turn:relay.example.test:443?transport=tcp")
    monkeypatch.setenv("TURN_USERNAME", "temporary-user")
    monkeypatch.delenv("TURN_CREDENTIAL", raising=False)
    monkeypatch.setenv("FORCE_MEDIA_RELAY", "1")
    monkeypatch.delenv("TURN_SHARED_SECRET", raising=False)

    assert RelayConfig.from_env().force_media_relay is False
