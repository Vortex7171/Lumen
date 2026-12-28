import asyncio

from lumen import e2e
from lumen.config import HostConfig
from lumen.files import FileReceiver, safe_name
from lumen.gamepad import controls
from lumen.host import HostRuntime
from lumen.trust import DeviceTrustStore

CODE = "ABCD-EFGH-JKLM"
NONCE = "0123456789abcdef" * 2
DEVICE = "device-one-1"


def make_runtime(tmp_path):
    return HostRuntime(HostConfig(host_id="abc123def456", access_code=CODE), DeviceTrustStore(tmp_path))


def join(key, mode):
    return {"mode": mode, "nonce": NONCE, "proof": e2e.sign(key, "join", DEVICE, NONCE)}


async def pair(runtime, code, offer="offer-sdp", answer="answer-sdp"):
    key = e2e.pairing_key(code, NONCE)
    session = await runtime.authenticate(DEVICE, "Laptop", join(key, "pair"))
    if isinstance(session, str):
        return session

    async def send(_payload):
        pass

    signed = runtime.signed_sender("peer", session, send)
    await signed({"type": "offer", "sdp": offer})
    mac = e2e.sign(key, "answer", NONCE, session["host_nonce"], offer, answer)
    runtime.confirm_answer("peer", answer, mac)
    return e2e.device_key(key, DEVICE, NONCE)


def test_pairing_once_then_the_device_key(tmp_path, monkeypatch):
    monkeypatch.delenv("LUMEN_ACCESS_CODE", raising=False)
    runtime = make_runtime(tmp_path)

    async def scenario():
        key = await pair(runtime, CODE)
        assert runtime.access_code != CODE
        entry = runtime.history.entries()[0]
        assert (entry["name"], entry["how"], entry["ended"]) == ("Laptop", "Paired with code", None)
        await runtime.drop_peer("peer")
        assert runtime.history.entries()[0]["ended"] >= entry["started"]
        assert "incorrect" in await pair(runtime, CODE)
        assert not isinstance(await runtime.authenticate(DEVICE, "Laptop", join(key, "device")), str)
        assert "not paired" in await runtime.authenticate(DEVICE, "Laptop", join(b"x" * 32, "device"))

    asyncio.run(scenario())


def test_a_tampered_answer_pairs_nothing(tmp_path):
    runtime = make_runtime(tmp_path)

    async def scenario():
        key = e2e.pairing_key(CODE, NONCE)
        session = await runtime.authenticate(DEVICE, "Laptop", join(key, "pair"))

        async def send(_payload):
            pass

        await runtime.signed_sender("peer", session, send)({"type": "offer", "sdp": "offer"})
        mac = e2e.sign(key, "answer", NONCE, session["host_nonce"], "offer", "real")
        try:
            runtime.confirm_answer("peer", "swapped-by-relay", mac)
        except ValueError:
            return True
        return False

    assert asyncio.run(scenario())
    assert runtime.trust_store.list_devices() == []
    assert runtime.access_code == CODE


def test_files_stay_in_the_folder_and_never_overwrite(tmp_path):
    assert safe_name("../../.bashrc") == "bashrc"
    assert safe_name("C:\\Windows\\con.txt") == "_con.txt"
    receiver = FileReceiver(tmp_path)
    for expected in ("notes.txt", "notes (2).txt"):
        assert receiver.message('{"event": "start", "name": "../notes.txt", "size": 4}') is None
        assert receiver.message(b"data")["name"] == expected
    receiver.message('{"event": "start", "name": "half.bin", "size": 9}')
    receiver.message(b"abc")
    receiver.close()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["notes (2).txt", "notes.txt"]


def test_gamepad_mapping():
    values = {code: value for _, code, value in controls([1] + [0] * 5 + [0.5] + [0] * 7 + [1], [1, -1, 0, 0])}
    assert values["BTN_A"] == 1 and values["ABS_X"] == 32767 and values["ABS_Y"] == -32767
    assert values["ABS_Z"] == 127 and values["ABS_HAT0X"] == -1
