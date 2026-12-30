"""The two things pyautogui cannot do on X11: move the mouse relatively, and tell if a game hid it."""

from __future__ import annotations

import ctypes
import ctypes.util
from ctypes import POINTER, c_char_p, c_int, c_short, c_uint, c_ulong, c_ushort, c_void_p


class _CursorImage(ctypes.Structure):
    _fields_ = [
        ("x", c_short), ("y", c_short), ("width", c_ushort), ("height", c_ushort),
        ("xhot", c_ushort), ("yhot", c_ushort), ("serial", c_ulong),
        ("pixels", POINTER(c_ulong)), ("atom", c_ulong), ("name", c_char_p),
    ]


def _load(name: str) -> ctypes.CDLL:
    found = ctypes.util.find_library(name)
    if not found:
        raise OSError(f"lib{name} is not installed")
    return ctypes.CDLL(found)


class X11Pointer:
    """One connection, used from one thread."""

    def __init__(self) -> None:
        self.x11 = _load("X11")
        self.xtst = _load("Xtst")
        self.x11.XOpenDisplay.restype = c_void_p
        self.x11.XOpenDisplay.argtypes = [c_char_p]
        self.x11.XFlush.argtypes = [c_void_p]
        self.x11.XFree.argtypes = [c_void_p]
        self.xtst.XTestFakeRelativeMotionEvent.argtypes = [c_void_p, c_int, c_int, c_ulong]
        self.xtst.XTestFakeButtonEvent.argtypes = [c_void_p, c_uint, c_int, c_ulong]
        self.display = self.x11.XOpenDisplay(None)
        if not self.display:
            raise OSError("No X11 display")
        try:
            self.xfixes = _load("Xfixes")
            self.xfixes.XFixesGetCursorImage.restype = POINTER(_CursorImage)
            self.xfixes.XFixesGetCursorImage.argtypes = [c_void_p]
            self.xfixes.XFixesQueryVersion.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
            major, minor = c_int(), c_int()
            self.xfixes.XFixesQueryVersion(self.display, ctypes.byref(major), ctypes.byref(minor))
        except OSError:
            self.xfixes = None

    def move(self, dx: int, dy: int) -> None:
        """Real relative motion, which is what games reading the mouse expect."""
        self.xtst.XTestFakeRelativeMotionEvent(self.display, dx, dy, 0)
        self.x11.XFlush(self.display)

    def button(self, number: int, down: bool) -> None:
        """Press or release without moving: a positioned click reads as a wild swing in games."""
        self.xtst.XTestFakeButtonEvent(self.display, number, int(down), 0)
        self.x11.XFlush(self.display)

    def cursor_hidden(self) -> bool:
        if self.xfixes is None:
            return False
        image = self.xfixes.XFixesGetCursorImage(self.display)
        if not image:
            return False
        try:
            data = image.contents
            return not any(data.pixels[i] >> 24 & 0xFF for i in range(data.width * data.height))
        finally:
            self.x11.XFree(image)
