"""Developer tool: visit every tab of the running bridge and report each focus change."""

import threading
import time

import win32gui
from try_gui_lib import log, tabs, wait_for, walk, window

stop = False
events = []


def describe(hwnd):
    return f"{win32gui.GetWindowText(hwnd)!r} ({win32gui.GetClassName(hwnd)})" if hwnd else "nothing"


def watch():
    last = None
    while not stop:
        now = win32gui.GetForegroundWindow()
        frame = win32gui.FindWindow("ApplicationFrameWindow", "Galaxy Buds")
        state = (now, bool(frame and win32gui.IsIconic(frame)))
        if state != last:
            last = state
            line = f"{time.strftime('%H:%M:%S')} front: {describe(now)}, Samsung minimized: {state[1]}"
            events.append(line)
            print("   ", line, flush=True)
        time.sleep(0.02)


threading.Thread(target=watch, daemon=True).start()
bridge = window()
win32gui.ShowWindow(bridge.NativeWindowHandle, 9)
bridge.SetActive()
time.sleep(1)
for index in (1, 2, 5, 0):
    tab = tabs()[index]
    print(time.strftime("%H:%M:%S"), "tab", tab.Name, flush=True)
    tab.GetSelectionItemPattern().Select()
    time.sleep(0.6)
    wait_for("Betöltve", "Loaded")
    time.sleep(0.5)
for name in ("Adaptív", "Aktív zajkioltás"):
    print(time.strftime("%H:%M:%S"), "noise", name, flush=True)
    next(c for c in walk(window()) if c.ControlTypeName == "RadioButtonControl"
         and c.Name == name).GetSelectionItemPattern().Select()
    time.sleep(3)
stop = True
print("mode", log.read().noise)
