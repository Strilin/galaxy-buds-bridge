"""Helpers for the tools that drive the running bridge window."""

import ctypes
import sys
import time
from pathlib import Path

import uiautomation as auto
import win32gui

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from galaxy_buds_bridge.status_log import StatusLog

sys.stdout.reconfigure(encoding="utf-8")
auto.SetGlobalSearchTimeout(3)
log = StatusLog()


def window():
    found = []
    win32gui.EnumWindows(lambda h, _: found.append(h) if win32gui.GetWindowText(h) in
                         ("Galaxy Buds híd", "Galaxy Buds Bridge") else None, None)
    if not found:
        sys.exit("The bridge is not running")
    return auto.ControlFromHandle(found[0])


def walk(control):
    yield control
    for child in control.GetChildren():
        yield from walk(child)


def show():
    for c in walk(window()):
        kind = c.ControlTypeName
        state = ""
        if kind == "CheckBoxControl":
            state = c.GetTogglePattern().ToggleState
        elif kind == "RadioButtonControl":
            state = c.GetSelectionItemPattern().IsSelected
        elif kind in ("EditControl", "ComboBoxControl", "SpinnerControl"):
            pattern = c.GetPattern(auto.PatternId.ValuePattern)
            state = pattern.Value if pattern else ""
        elif kind != "ListItemControl" and kind != "ListControl":
            continue
        print(f"   {kind[:-7]} {c.Name!r} {state} focusable={c.IsKeyboardFocusable} enabled={c.IsEnabled}")


def status_bar():
    for c in walk(window()):
        if c.ControlTypeName == "StatusBarControl":
            return " ".join(filter(None, [c.Name] + [x.Name for x in c.GetChildren()]))
    return ""


def wait_for(*texts, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if any(t in status_bar() for t in texts):
            return True
        time.sleep(0.2)
    print("   TIMEOUT, status bar:", status_bar())
    return False


def hotkey(letter):
    send = ctypes.windll.user32.keybd_event
    keys = (0x11, 0x12, 0x10, ord(letter))
    for key in keys:
        send(key, 0, 0, 0)
    for key in reversed(keys):
        send(key, 0, 2, 0)


def tabs():
    return [c for c in walk(window()) if c.ControlTypeName == "TabItemControl"]
