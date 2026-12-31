from lumen.remote_input import InputController


class Pointer:
    def __init__(self):
        self.calls = []

    def button(self, number, down):
        self.calls.append((number, down))


def test_clicks_and_scroll_never_move_the_pointer(monkeypatch):
    # The X11 path, on every CI runner: on Windows this would send real input instead.
    monkeypatch.setattr("sys.platform", "linux")

    class Gui:  # any pyautogui mouse call would fail the test
        pass

    controller = InputController(backend=Gui())
    pointer = Pointer()
    controller._x11_pointer = lambda: pointer
    controller.apply({"event": "button", "button": "left", "down": True})
    controller.apply({"event": "button", "button": "right", "down": True})
    controller.apply_release(button="left")
    controller.apply({"event": "wheel", "dx": 0, "dy": -1})
    assert pointer.calls == [(1, True), (3, True), (1, False), (5, True), (5, False)]
    controller.close()
