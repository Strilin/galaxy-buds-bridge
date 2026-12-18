"""Developer tool: change settings through the running bridge and put them back.

Expects the Hungarian interface and stops at the first value that is not as expected.
"""

import sys
import time

import uiautomation as auto
import win32con
import win32gui

from try_gui_lib import hotkey, log, status_bar, tabs, wait_for, walk, window


def find(kind, name):
    for c in walk(window()):
        if c.ControlTypeName == kind and c.Name == name:
            return c
    sys.exit(f"not found: {kind} {name}")


def open_tab(name):
    next(t for t in tabs() if t.Name == name).GetSelectionItemPattern().Select()
    time.sleep(0.7)
    wait_for("Betöltve", "Mentve")
    time.sleep(0.4)


def expect(what, got, wanted):
    print(f"{what}: {got} {'ok' if got == wanted else 'WRONG, wanted ' + str(wanted)}", flush=True)


def flip(name):
    def state():
        return find("CheckBoxControl", name).GetTogglePattern().ToggleState
    before = state()
    for wanted in (1 - before, before):
        find("CheckBoxControl", name).GetTogglePattern().Toggle()
        time.sleep(0.2)
        wait_for("Mentve", "nem fogadta")
        time.sleep(1)
        expect(f"{name} [{status_bar()}]", state(), wanted)


def number(name, value):
    edit = find("EditControl", name)
    before = edit.GetValuePattern().Value
    for wanted in (str(value), before):
        find("EditControl", name).GetValuePattern().SetValue(wanted)
        time.sleep(0.8)
        wait_for("Mentve", "nem fogadta")
        time.sleep(0.8)
        expect(f"{name} [{status_bar()}]", find("EditControl", name).GetValuePattern().Value, wanted)


def key(control, *codes):
    for code in codes:
        win32gui.PostMessage(control.NativeWindowHandle, win32con.WM_KEYDOWN, code, 0)
        win32gui.PostMessage(control.NativeWindowHandle, win32con.WM_KEYUP, code, 0)
        time.sleep(0.2)


def choose(name, steps):
    """Move the selection with the arrow keys."""
    box = find("ComboBoxControl", name)
    for _ in range(abs(steps)):
        key(box, win32con.VK_DOWN if steps > 0 else win32con.VK_UP)
        time.sleep(0.3)
        wait_for("Mentve", "nem fogadta")
        time.sleep(0.8)


open_tab("Egyéb")
flip("Média szüneteltetése, ha kiveszem a fülhallgatót")
open_tab("Hang")
expect("preset", find("ComboBoxControl", "Ekvalizer").GetValuePattern().Value, "Dinamikus")
number("Bal-jobb hangbalansz (a negatív a bal)", -2)
choose("Ekvalizer", 3)
expect("custom band enabled", bool(find("EditControl", "63 Hz").IsEnabled), True)
number("63 Hz", 1)
choose("Ekvalizer", -3)
expect("dynamic 63 Hz", find("EditControl", "63 Hz").GetValuePattern().Value, "2")
expect("dynamic band enabled", bool(find("EditControl", "63 Hz").IsEnabled), False)

open_tab("Minden beállítás")
box = next(c for c in walk(window()) if c.ControlTypeName == "ListControl")
key(box, 0x08, 0x08)
time.sleep(2.5)
print("explorer:", box.Name, [c.Name for c in box.GetChildren()][:4])
open_tab("Zajszűrés és töltöttség")

for _ in range(6):  # in quick succession, on purpose
    before = log.read().noise
    hotkey("N")
    started = time.time()
    while log.read().noise == before and time.time() - started < 8:
        time.sleep(0.05)
    print(f"mode {before} -> {log.read().noise} in {time.time() - started:.1f} s")
    time.sleep(0.7)
while log.read().noise != 1:
    hotkey("N")
    time.sleep(4)
print("final mode", log.read().noise)
