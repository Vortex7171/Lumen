from types import SimpleNamespace

from lumen.remote_input import InputController


def recorder():
    calls = []
    names = ("moveTo", "keyDown", "keyUp", "mouseDown", "mouseUp")
    backend = SimpleNamespace(
        **{n: (lambda *a, _n=n, **k: calls.append((_n, a, k))) for n in names}
    )
    return InputController(backend), calls


def test_move_maps_into_the_selected_monitor():
    controller, calls = recorder()
    monitor = {"id": 2, "left": 1920, "top": 0, "width": 1280, "height": 720}
    controller.apply({"event": "move", "x": 1, "y": 0.5}, monitor)
    assert calls == [("moveTo", (3199, 359), {})]


def test_held_keys_and_buttons_are_released():
    controller, calls = recorder()
    controller.apply({"event": "key", "code": "ShiftLeft", "down": True})
    controller.apply({"event": "button", "button": "left", "down": True})
    controller.release_all()
    controller._pool.shutdown(wait=True)
    assert ("keyUp", ("shiftleft",), {}) in calls
    assert ("mouseUp", (), {"button": "left"}) in calls
