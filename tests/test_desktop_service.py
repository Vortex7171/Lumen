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
