"""Developer tool: list every Win32 window that belongs to Galaxy Buds."""
import ctypes
import sys
from ctypes import wintypes

import win32gui
import win32process

sys.stdout.reconfigure(encoding="utf-8")


def cloaked(hwnd):
    value = wintypes.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(value), 4)
    return value.value


def show(hwnd, level=0):
    if "Galaxy Buds" in win32gui.GetWindowText(hwnd):
        print("  " * level, hex(hwnd), win32gui.GetClassName(hwnd), repr(win32gui.GetWindowText(hwnd)),
              "pid", win32process.GetWindowThreadProcessId(hwnd)[1], "visible", win32gui.IsWindowVisible(hwnd),
              "iconic", win32gui.IsIconic(hwnd), "cloaked", cloaked(hwnd))


def top(hwnd, _):
    show(hwnd)
    win32gui.EnumChildWindows(hwnd, lambda h, _: show(h, 1) or True, None) if win32gui.GetWindow(hwnd, 5) else None
    return True


win32gui.EnumWindows(top, None)
