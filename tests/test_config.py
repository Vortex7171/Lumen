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
