"""Play a viewer's gamepad on this computer as a virtual Xbox 360 pad (Linux only so far)."""

from __future__ import annotations

import logging
import sys
from typing import Any

logger = logging.getLogger("lumen.gamepad")

SETUP_HINT = (
    "Gamepads need permission on the other computer. Run there: "
    """echo 'KERNEL=="uinput", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/60-lumen.rules """
    "and then restart it."
)

# Indexes of the browser's "standard" gamepad layout.
BUTTONS = {
    0: "BTN_A", 1: "BTN_B", 2: "BTN_X", 3: "BTN_Y", 4: "BTN_TL", 5: "BTN_TR",
    8: "BTN_SELECT", 9: "BTN_START", 10: "BTN_THUMBL", 11: "BTN_THUMBR", 16: "BTN_MODE",
}


def controls(buttons: list[float], axes: list[float]) -> list[tuple[str, str, int]]:
    """Turn a browser gamepad reading into (event type, code, value) for the virtual pad."""
    pressed = [float(buttons[i]) if i < len(buttons) else 0.0 for i in range(17)]
    sticks = [float(axes[i]) if i < len(axes) else 0.0 for i in range(4)]

    def stick(value: float) -> int:
        return int(max(-1.0, min(1.0, value)) * 32767)

    def trigger(value: float) -> int:
        return int(max(0.0, min(1.0, value)) * 255)

    events = [("EV_KEY", code, int(pressed[index] > 0.5)) for index, code in BUTTONS.items()]
    events += [("EV_ABS", code, stick(value)) for code, value in zip(("ABS_X", "ABS_Y", "ABS_RX", "ABS_RY"), sticks, strict=True)]
    events += [("EV_ABS", "ABS_Z", trigger(pressed[6])), ("EV_ABS", "ABS_RZ", trigger(pressed[7]))]
    events += [
        ("EV_ABS", "ABS_HAT0X", int(pressed[15] > 0.5) - int(pressed[14] > 0.5)),
        ("EV_ABS", "ABS_HAT0Y", int(pressed[13] > 0.5) - int(pressed[12] > 0.5)),
    ]
    return events


def _create_device() -> Any:
    from evdev import AbsInfo, UInput
    from evdev import ecodes as e

    stick = AbsInfo(0, -32768, 32767, 16, 128, 0)
    trigger = AbsInfo(0, 0, 255, 0, 0, 0)
    hat = AbsInfo(0, -1, 1, 0, 0, 0)
    capabilities = {
        e.EV_KEY: [getattr(e, code) for code in BUTTONS.values()],
        e.EV_ABS: [
            (e.ABS_X, stick), (e.ABS_Y, stick), (e.ABS_RX, stick), (e.ABS_RY, stick),
            (e.ABS_Z, trigger), (e.ABS_RZ, trigger), (e.ABS_HAT0X, hat), (e.ABS_HAT0Y, hat),
        ],
    }
    # Xbox 360 IDs, so games recognise the pad without any mapping.
    return UInput(capabilities, name="Microsoft X-Box 360 pad", vendor=0x045E, product=0x028E, version=0x110)


class VirtualGamepad:
    def __init__(self, device: Any = None) -> None:
        self.device = device
        self.error = ""

    def update(self, buttons: list[float], axes: list[float]) -> str:
        """Apply a reading. Returns an explanation the first time gamepads turn out not to work."""
        if self.error:
            return ""
        try:
            if self.device is None:
                if not sys.platform.startswith("linux"):
                    raise OSError("This computer cannot receive gamepads yet; only Linux hosts can.")
                self.device = _create_device()
            from_name = self._codes()
            for kind, code, value in controls(buttons, axes):
                self.device.write(from_name(kind), from_name(code), value)
            self.device.syn()
        except ImportError:
            self.error = "Gamepad support is not available on the other computer."
        except PermissionError:
            self.error = SETUP_HINT
        except OSError as exc:
            self.error = str(exc) if "Linux hosts" in str(exc) else SETUP_HINT
        except Exception:  # noqa: BLE001 - evdev raises its own type when /dev/uinput is closed to us
            logger.warning("Virtual gamepad failed", exc_info=True)
            self.error = SETUP_HINT
        return self.error

    @staticmethod
    def _codes():
        from evdev import ecodes

        return lambda name: getattr(ecodes, name)

    def close(self) -> None:
        if self.device is not None:
            try:
                self.device.close()
            except OSError:
                pass
            self.device = None
