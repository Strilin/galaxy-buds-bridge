"""Developer tool: print the UI Automation contents of Galaxy Buds pages.

usage: probe_pages.py [AutomationId ...]   each id is pressed in turn, the page
is printed after every step, then Back is pressed until the home page is back.
Only pass ids of navigation cells, pressing anything else changes a setting.
"""
import sys
import time

import uiautomation as auto
import win32gui

sys.stdout.reconfigure(encoding="utf-8")
CORE_CLASS = "Windows.UI.Core.CoreWindow"
auto.SetGlobalSearchTimeout(3)
PATTERNS = {"Inv": auto.PatternId.InvokePattern, "Tog": auto.PatternId.TogglePattern,
            "Rng": auto.PatternId.RangeValuePattern, "Sel": auto.PatternId.SelectionItemPattern,
            "Exp": auto.PatternId.ExpandCollapsePattern}


def core():
    """The app content window; it is a separate top-level window while minimized."""
    found = []

    def check(hwnd, _):
        if win32gui.GetClassName(hwnd) == CORE_CLASS and win32gui.GetWindowText(hwnd) == "Galaxy Buds":
            found.append(hwnd)
        return True

    def top(hwnd, _):
        check(hwnd, None)
        if win32gui.GetClassName(hwnd) == "ApplicationFrameWindow":
            win32gui.EnumChildWindows(hwnd, check, None)
        return True

    win32gui.EnumWindows(top, None)
    if not found:
        sys.exit("Galaxy Buds is not running")
    return auto.ControlFromHandle(found[0])


def walk(c, depth=0):
    yield c, depth
    if c.ControlTypeName != "ScrollBarControl":
        for child in c.GetChildren():
            yield from walk(child, depth + 1)


def show():
    for c, depth in walk(core()):
        if c.ControlTypeName == "ScrollBarControl":
            continue
        found = []
        for name, pid in PATTERNS.items():
            p = c.GetPattern(pid)
            if p:
                value = {"Tog": "ToggleState", "Rng": "Value", "Sel": "IsSelected"}.get(name)
                found.append(f"{name}={getattr(p, value)}" if value else name)
        extra = f" help={c.HelpText!r} status={c.ItemStatus!r}" if c.HelpText or c.ItemStatus else ""
        print(f"{'  ' * depth}{c.ControlTypeName[:-7]} {c.Name!r} id={c.AutomationId} "
              f"en={c.IsEnabled} off={c.IsOffscreen} {found}{extra}")


def back_button():
    b = core().ButtonControl(AutomationId="GoBackButton")
    return b if b.Exists(1, 0.2) else None


if __name__ == "__main__":
    show()
    for aid in sys.argv[1:]:
        print("=====", aid)
        b = core().ButtonControl(AutomationId=aid)
        if not b.Exists(2, 0.2):
            print("not found")
            break
        b.GetInvokePattern().Invoke()
        time.sleep(1.5)
        show()
    for _ in range(5):
        b = back_button()
        if not b:
            break
        b.GetInvokePattern().Invoke()
        time.sleep(1.2)
