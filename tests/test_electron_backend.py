from __future__ import annotations

from fastapi.testclient import TestClient

from lumen.electron_backend import create_app


def client(monkeypatch, tmp_path):
    monkeypatch.setenv("LUMEN_BRIDGE_TOKEN", "test-token-" + "x" * 40)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return TestClient(create_app())


def test_bridge_requires_authentication(monkeypatch, tmp_path):
    test_client = client(monkeypatch, tmp_path)
    response = test_client.get("/api/v1/status")
    assert response.status_code == 401


def test_device_library_crud(monkeypatch, tmp_path):
    test_client = client(monkeypatch, tmp_path)
    headers = {"Authorization": "Bearer test-token-" + "x" * 40}

    created = test_client.post(
        "/api/v1/devices",
        headers=headers,
        json={
            "name": "Gaming PC",
            "address": "http://192.168.1.20:47821",
            "host_id": "",
        },
    )
    assert created.status_code == 200
    device = created.json()["device"]
    assert device["name"] == "Gaming PC"

    listed = test_client.get("/api/v1/devices", headers=headers)
    assert listed.json()["devices"] == [device]

    removed = test_client.delete(
        f"/api/v1/devices/{device['device_id']}",
        headers=headers,
    )
    assert removed.status_code == 200
    assert test_client.get("/api/v1/devices", headers=headers).json()["devices"] == []


def test_settings_are_validated_and_persisted(monkeypatch, tmp_path):
    test_client = client(monkeypatch, tmp_path)
    headers = {"Authorization": "Bearer test-token-" + "x" * 40}

    invalid = test_client.put(
        "/api/v1/settings",
        headers=headers,
        json={"port": 80},
    )
    assert invalid.status_code == 400

    saved = test_client.put(
        "/api/v1/settings",
        headers=headers,
        json={"port": 47822, "allow_input": True},
    )
    assert saved.status_code == 200
    assert saved.json()["port"] == 47822
    assert test_client.get("/api/v1/settings", headers=headers).json()["allow_input"] is True
