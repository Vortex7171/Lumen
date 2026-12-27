from fastapi.testclient import TestClient

from lumen.desktop_service import create_app

TOKEN = "test-token-with-more-than-thirty-two-characters"


def client_for(tmp_path):
    app = create_app(token=TOKEN, config_dir=tmp_path)
    return TestClient(app, headers={"x-lumen-token": TOKEN})


def test_desktop_service_requires_private_token(tmp_path):
    app = create_app(token=TOKEN, config_dir=tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/desktop/health").status_code == 401


def test_device_library_add_update_and_remove(tmp_path):
    with client_for(tmp_path) as client:
        created = client.post(
            "/api/desktop/devices",
            json={
                "name": "Gaming PC",
                "address": "http://192.168.1.20:47821",
                "host_id": "",
            },
        )
        assert created.status_code == 201
        device = created.json()
        assert device["name"] == "Gaming PC"

        updated = client.post(
            "/api/desktop/devices",
            json={
                "name": "Main PC",
                "address": "http://192.168.1.20:47821",
                "host_id": "",
            },
        )
        assert updated.status_code == 201
        assert updated.json()["device_id"] == device["device_id"]
        assert len(client.get("/api/desktop/devices").json()) == 1

        removed = client.delete(f"/api/desktop/devices/{device['device_id']}")
        assert removed.json() == {"removed": True}
        assert client.get("/api/desktop/devices").json() == []


def test_device_addresses_reject_credentials_and_unknown_schemes(tmp_path):
    with client_for(tmp_path) as client:
        bad_scheme = client.post(
            "/api/desktop/devices",
            json={"name": "Bad", "address": "file:///etc/passwd"},
        )
        credentials = client.post(
            "/api/desktop/devices",
            json={"name": "Bad", "address": "https://user:pass@example.com"},
        )
        assert bad_scheme.status_code == 400
        assert credentials.status_code == 400


def test_settings_are_validated_and_persisted(tmp_path):
    with client_for(tmp_path) as client:
        payload = {
            "host_port": 47822,
            "relay_url": "https://relay.example.com/",
            "allow_input": True,
            "capture_audio": False,
            "video_encoder": "auto",
            "max_width": 2560,
        }
        response = client.put("/api/desktop/settings", json=payload)
        assert response.status_code == 200
        assert response.json()["relay_url"] == "https://relay.example.com"
        assert client.get("/api/desktop/settings").json()["host_port"] == 47822

        invalid = dict(payload, host_port=22)
        assert client.put("/api/desktop/settings", json=invalid).status_code == 422


def test_host_starts_stopped_and_trust_requires_running_host(tmp_path):
    with client_for(tmp_path) as client:
        assert client.get("/api/desktop/host").json()["running"] is False
        response = client.delete("/api/desktop/host/trusted/device-123456")
        assert response.status_code == 400



def test_malformed_device_library_returns_clear_error(tmp_path):
    (tmp_path / "devices.json").write_text(
        '{"version": 1, "devices": {}}',
        encoding="utf-8",
    )
    with client_for(tmp_path) as client:
        response = client.get("/api/desktop/devices")
        assert response.status_code == 500
        assert "invalid devices list" in response.json()["detail"]


def test_relay_urls_reject_credentials_invalid_ports_and_fragments(tmp_path):
    with client_for(tmp_path) as client:
        payload = {
            "host_port": 47822,
            "relay_url": "https://user:secret@relay.example.com",
            "allow_input": False,
            "capture_audio": False,
            "video_encoder": "auto",
            "max_width": 1920,
        }
        for invalid in (
            payload["relay_url"],
            "https://relay.example.com:not-a-port",
            "https://relay.example.com/#unexpected",
            "https:///missing-host",
        ):
            response = client.put(
                "/api/desktop/settings",
                json=dict(payload, relay_url=invalid),
            )
            assert response.status_code == 400

        valid = client.put(
            "/api/desktop/settings",
            json=dict(payload, relay_url="wss://relay.example.com/"),
        )
        assert valid.status_code == 200
        assert valid.json()["relay_url"] == "wss://relay.example.com"


def test_audio_default_is_consistent_and_health_reports_package_version(tmp_path):
    from lumen import __version__

    with client_for(tmp_path) as client:
        settings = client.get("/api/desktop/settings").json()
        health = client.get("/api/desktop/health").json()
    assert settings["capture_audio"] is False
    assert health["version"] == __version__
