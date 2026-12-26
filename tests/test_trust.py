from lumen.trust import DeviceTrustStore


def test_pairing_issues_a_per_device_token_and_persists_digest(tmp_path):
    first = DeviceTrustStore(tmp_path)
    token = first.pair("device-123456", "Laptop")

    assert len(token) >= 32
    assert first.is_trusted("device-123456", token)
    assert not first.is_trusted("another-device", token)
    assert not first.is_trusted("device-123456", token + "wrong")

    reloaded = DeviceTrustStore(tmp_path)
    assert reloaded.is_trusted("device-123456", token)
    assert reloaded.list_devices() == [
        {
            "device_id": "device-123456",
            "name": "Laptop",
            "paired_at": reloaded.list_devices()[0]["paired_at"],
        }
    ]


def test_revoking_a_device_invalidates_its_token(tmp_path):
    store = DeviceTrustStore(tmp_path)
    token = store.pair("device-123456", "Laptop")

    assert store.revoke("device-123456")
    assert not store.is_trusted("device-123456", token)
    assert not store.revoke("device-123456")


def test_device_ids_are_validated(tmp_path):
    store = DeviceTrustStore(tmp_path)
    try:
        store.pair("../bad", "Bad device")
    except ValueError as exc:
        assert "device ID" in str(exc)
    else:
        raise AssertionError("invalid device ID should be rejected")
