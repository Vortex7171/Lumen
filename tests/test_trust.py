import pytest

from lumen.trust import DeviceTrustStore

KEY = bytes(range(32))


def test_paired_device_keys_persist_and_can_be_revoked(tmp_path):
    DeviceTrustStore(tmp_path).add("device-123456", "Laptop", KEY)
    store = DeviceTrustStore(tmp_path)
    assert store.key_for("device-123456") == KEY
    assert store.key_for("another-device") is None
    assert [item["name"] for item in store.list_devices()] == ["Laptop"]
    assert "key" not in store.list_devices()[0]
    assert store.revoke("device-123456")
    assert store.key_for("device-123456") is None
    assert not store.revoke("device-123456")


def test_device_ids_are_validated(tmp_path):
    with pytest.raises(ValueError, match="device ID"):
        DeviceTrustStore(tmp_path).add("../bad", "Bad device", KEY)
