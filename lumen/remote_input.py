"""Apply viewer keyboard, mouse and clipboard events. Only used when the host allows input."""

from __future__ import annotations

import asyncio
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

logger = logging.getLogger("lumen.input")

# DOM KeyboardEvent.code -> pyautogui key name (physical keys, so shortcuts behave normally).
KEYS = {
    **{f"Key{c}": c.lower() for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"},
    **{f"Digit{n}": str(n) for n in range(10)},
    **{f"Numpad{n}": f"num{n}" for n in range(10)},
    **{f"F{n}": f"f{n}" for n in range(1, 25)},
    "Enter": "enter", "NumpadEnter": "enter", "Escape": "esc", "Tab": "tab",
    "Backspace": "backspace", "Delete": "delete", "Insert": "insert", "Space": "space",
    "ArrowUp": "up", "ArrowDown": "down", "ArrowLeft": "left", "ArrowRight": "right",
    "Home": "home", "End": "end", "PageUp": "pageup", "PageDown": "pagedown",
    "ShiftLeft": "shiftleft", "ShiftRight": "shiftright",
    "ControlLeft": "ctrlleft", "ControlRight": "ctrlright",
    "AltLeft": "altleft", "AltRight": "altright",
    "MetaLeft": "winleft", "MetaRight": "winright", "ContextMenu": "apps",
    "CapsLock": "capslock", "NumLock": "numlock", "ScrollLock": "scrolllock",
    "PrintScreen": "printscreen", "Pause": "pause",
    "Minus": "-", "Equal": "=", "BracketLeft": "[", "BracketRight": "]", "Backslash": "\\",
    "Semicolon": ";", "Quote": "'", "Comma": ",", "Period": ".", "Slash": "/", "Backquote": "`",
    "NumpadAdd": "add", "NumpadSubtract": "subtract", "NumpadMultiply": "multiply",
    "NumpadDivide": "divide", "NumpadDecimal": "decimal",
}
BUTTONS = {"left", "middle", "right"}
X11_BUTTONS = {"left": 1, "middle": 2, "right": 3}
# Windows keys that need the "extended" flag, or games take them for their numpad twins.
EXTENDED_KEYS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90, 0xA3, 0xA5}


def _unit(value: Any) -> float:
    return max(0.0, min(1.0, float(value)))


def _delta(value: Any, limit: int) -> int:
    return max(-limit, min(limit, int(value)))


class InputController:
    def __init__(self, backend: Any = None) -> None:
        self._backend = backend
        self._native = backend is None  # talk to the OS directly where pyautogui falls short
        self._x11: Any = None
        self._hidden_ticks = 0
        # One worker keeps events in order (a release must never overtake its press).
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="LumenInput")
        self.held_keys: set[str] = set()
        self.held_buttons: set[str] = set()

    def _gui(self):
        if self._backend is None:
            # pyautogui's unused mouseinfo helper calls sys.exit() on Linux without tkinter,
            # which packaged builds leave out. Marking it missing makes pyautogui skip it.
            sys.modules.setdefault("mouseinfo", None)
            import pyautogui

            pyautogui.PAUSE = 0
            pyautogui.FAILSAFE = False
            self._backend = pyautogui
        return self._backend

    def _x11_pointer(self) -> Any:
        if self._x11 is None and self._native and sys.platform.startswith("linux"):
            try:
                from .x11 import X11Pointer

                self._x11 = X11Pointer()
            except (OSError, AttributeError):
                logger.warning("Direct X11 mouse access is unavailable", exc_info=True)
                self._x11 = False
        return self._x11 or None

    def cursor_hidden(self) -> bool:
        """True while a game or app on this computer has hidden the pointer."""
        if not self._native:
            return False
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Info(ctypes.Structure):
                _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD),
                            ("cursor", wintypes.HANDLE), ("point", wintypes.POINT)]

            info = Info(size=ctypes.sizeof(Info))
            return bool(ctypes.windll.user32.GetCursorInfo(ctypes.byref(info))) and info.flags == 0
        pointer = self._x11_pointer()
        return bool(pointer and pointer.cursor_hidden())

    def position(self) -> tuple[int, int]:
        if sys.platform == "win32" and self._native:
            import ctypes
            from ctypes import wintypes

            point = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
            return point.x, point.y
        point = self._gui().position()
        return int(point[0]), int(point[1])

    async def cursor(self, monitor: dict[str, int]) -> dict[str, Any]:
        """Pointer position as fractions of the streamed display (read on the input thread)."""
        def read() -> tuple[int, int, bool]:
            # Only report a capture once it lasts, so a flicker does not grab the viewer's mouse.
            self._hidden_ticks = self._hidden_ticks + 1 if self.cursor_hidden() else 0
            return (*self.position(), self._hidden_ticks >= 4)

        x, y, captured = await asyncio.get_running_loop().run_in_executor(self._pool, read)
        x = (x - monitor["left"]) / max(1, monitor["width"] - 1)
        y = (y - monitor["top"]) / max(1, monitor["height"] - 1)
        visible = 0 <= x <= 1 and 0 <= y <= 1
        return {"type": "cursor", "x": round(x, 4), "y": round(y, 4), "visible": visible, "captured": captured}

    def submit(self, payload: dict[str, Any], monitor: dict[str, int] | None) -> None:
        self._pool.submit(self.apply, payload, monitor)

    def apply(self, payload: dict[str, Any], monitor: dict[str, int] | None = None) -> None:
        try:
            self._apply(payload, monitor)
        except Exception:
            logger.debug("Remote input could not be applied", exc_info=True)

    def _apply(self, payload: dict[str, Any], monitor: dict[str, int] | None) -> None:
        gui = self._gui()
        event = payload.get("event")
        if event == "move" and monitor:
            gui.moveTo(
                monitor["left"] + int(_unit(payload["x"]) * (monitor["width"] - 1)),
                monitor["top"] + int(_unit(payload["y"]) * (monitor["height"] - 1)),
            )
        elif event == "rel":
            dx, dy = _delta(payload["dx"], 2000), _delta(payload["dy"], 2000)
            if sys.platform == "win32":  # games read raw input, which SetCursorPos skips
                import ctypes

                ctypes.windll.user32.mouse_event(0x0001, dx, dy, 0, 0)
            elif pointer := self._x11_pointer():
                pointer.move(dx, dy)
            else:
                gui.moveRel(dx, dy)
        elif event == "button" and payload.get("button") in BUTTONS:
            button = payload["button"]
            if payload.get("down"):
                self.held_buttons.add(button)
                self._button(button, True)
            else:
                self.held_buttons.discard(button)
                self._button(button, False)
        elif event == "wheel":
            dx, dy = _delta(payload.get("dx", 0), 10), _delta(payload.get("dy", 0), 10)
            if sys.platform == "win32":
                import ctypes

                if dy:
                    ctypes.windll.user32.mouse_event(0x0800, 0, 0, dy * 120, 0)
                if dx:
                    ctypes.windll.user32.mouse_event(0x1000, 0, 0, dx * 120, 0)
            elif pointer := self._x11_pointer():
                # X11 scrolls with buttons 4/5 (up/down) and 6/7 (left/right).
                for amount, positive, negative in ((dy, 4, 5), (dx, 7, 6)):
                    for _ in range(abs(amount)):
                        number = positive if amount > 0 else negative
                        pointer.button(number, True)
                        pointer.button(number, False)
            else:
                if dy:
                    gui.scroll(dy)
                if dx:
                    gui.hscroll(dx)
        elif event == "key" and payload.get("code") in KEYS:
            key = KEYS[payload["code"]]
            if payload.get("down"):
                self.held_keys.add(key)
                self._key(key, True)
            else:
                self.held_keys.discard(key)
                self._key(key, False)

    def _button(self, button: str, down: bool) -> None:
        # pyautogui moves the pointer before every click on Linux, so go to XTest directly there.
        if pointer := self._x11_pointer():
            pointer.button(X11_BUTTONS[button], down)
            return
        gui = self._gui()
        (gui.mouseDown if down else gui.mouseUp)(button=button)

    def _key(self, key: str, down: bool) -> None:
        if sys.platform == "win32" and self._native:
            import ctypes

            from pyautogui import _pyautogui_win

            code = _pyautogui_win.keyboardMapping.get(key)
            if code is not None:
                code &= 0xFF
                # Games read the hardware scan code, which pyautogui leaves empty.
                scan = ctypes.windll.user32.MapVirtualKeyW(code, 0)
                flags = (1 if code in EXTENDED_KEYS else 0) | (0 if down else 2)
                ctypes.windll.user32.keybd_event(code, scan, flags, 0)
                return
        gui = self._gui()
        (gui.keyDown if down else gui.keyUp)(key)

    def release_all(self) -> None:
        def release() -> None:
            for key in list(self.held_keys):
                self.apply_release(key=key)
            for button in list(self.held_buttons):
                self.apply_release(button=button)

        self._pool.submit(release)

    def apply_release(self, key: str = "", button: str = "") -> None:
        try:
            if key:
                self._key(key, False)
                self.held_keys.discard(key)
            if button:
                self._button(button, False)
                self.held_buttons.discard(button)
        except Exception:
            logger.debug("Could not release input", exc_info=True)

    def close(self) -> None:
        self.release_all()
        self._pool.shutdown(wait=False)


def read_clipboard() -> str:
    import pyperclip

    return str(pyperclip.paste())[:20000]


def write_clipboard(value: str) -> None:
    import pyperclip

    pyperclip.copy(value[:20000])
