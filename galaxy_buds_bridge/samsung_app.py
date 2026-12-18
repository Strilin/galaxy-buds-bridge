"""Drives the Samsung Galaxy Buds window through UI Automation.

The Samsung window is kept minimized and hidden. If it were open, it would take
the focus on every press. All UI Automation calls must come from one thread, see worker.py.
"""

import ctypes
import logging
import subprocess
import time

import uiautomation as auto
import win32con
import win32gui
from comtypes import COMError

from . import model

log = logging.getLogger(__name__)

APP_ID = r"shell:AppsFolder\SAMSUNGELECTRONICSCO.LTD.GalaxyBuds_3c1yjt4zspk6g!App"
WINDOW_TITLE = "Galaxy Buds"
CORE_CLASS = "Windows.UI.Core.CoreWindow"
FRAME_CLASS = "ApplicationFrameWindow"
BACK = "GoBackButton"
HOME_MARK = "EarbudsControlsCell"  # only on the home page, and only when connected
ELEMENT_NOT_ENABLED = -2147220992  # UIA_E_ELEMENTNOTENABLED
SETTLE = 0.4  # a page fills in its values shortly after it appears

auto.SetGlobalSearchTimeout(2)


class BridgeError(Exception):
    """key is a translation key under "error."."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


def _windows():
    """(frame, core) handles. While minimized, core is a separate top-level window."""
    frames, cores = [], []

    def look(hwnd, _):
        if win32gui.GetWindowText(hwnd) == WINDOW_TITLE:
            cls = win32gui.GetClassName(hwnd)
            if cls == CORE_CLASS:
                cores.append(hwnd)
            elif cls == FRAME_CLASS:
                frames.append(hwnd)
        return True

    win32gui.EnumWindows(look, None)
    for frame in list(frames):
        try:
            win32gui.EnumChildWindows(frame, look, None)
        except win32gui.error:
            pass  # the window went away
    return (frames[0] if frames else None), (cores[0] if cores else None)


def window_exists() -> bool:
    """Safe on any thread, it uses no UI Automation.

    After a close request the app may come back in the background, without a window and
    without talking to the earbuds, so the process alone proves nothing.
    """
    return _windows()[1] is not None


def hide_window() -> None:
    """Minimize and hide the Samsung window. It can still be controlled then."""
    frame, _ = _windows()
    if frame is None or not win32gui.IsWindowVisible(frame):
        return
    had_focus = win32gui.GetForegroundWindow() == frame
    if not win32gui.IsIconic(frame):
        win32gui.ShowWindow(frame, win32con.SW_MINIMIZE if had_focus
                            else win32con.SW_SHOWMINNOACTIVE)
        deadline = time.time() + 2
        while not win32gui.IsIconic(frame) and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.3)  # the content moves to its own window
    win32gui.ShowWindow(frame, win32con.SW_HIDE)


def unhide_window() -> None:
    """Put the Samsung window back on the taskbar, minimized."""
    frame, _ = _windows()
    if frame and not win32gui.IsWindowVisible(frame):
        win32gui.ShowWindow(frame, win32con.SW_SHOWMINNOACTIVE)


def bring_to_front(hwnd: int) -> None:
    """Windows grants this only to the program that got the last input, so send an empty one."""
    ctypes.windll.user32.keybd_event(0, 0, win32con.KEYEVENTF_KEYUP, 0)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except win32gui.error:
        log.warning("could not take the focus back")


def close_window() -> None:
    """Ask the Samsung app to close, the same way Alt+F4 does."""
    unhide_window()  # it ignores the request while hidden
    frame, _ = _windows()
    if frame is None:
        return
    time.sleep(0.3)
    # WM_CLOSE only brings the window to the front.
    win32gui.PostMessage(frame, win32con.WM_SYSCOMMAND, win32con.SC_CLOSE, 0)


class SamsungApp:
    def __init__(self):
        self._path = None  # page we navigated to last, None = unknown
        self._eq_name = None  # active equalizer preset, as the app calls it
        self._marks = []  # for each step of the path: id of that page's title

    # --- window -----------------------------------------------------------

    def is_open(self) -> bool:
        return window_exists()

    def launch(self, timeout: float = 20) -> None:
        """Start the app, then hide it. It takes the focus meanwhile."""
        subprocess.Popen(["explorer.exe", APP_ID])
        deadline = time.time() + timeout
        while not self.is_open():
            if time.time() > deadline:
                raise BridgeError("not_running")
            time.sleep(0.3)
        deadline = time.time() + 8
        while time.time() < deadline:  # hiding it too early could disturb the start
            _, core = _windows()
            if core and auto.ControlFromHandle(core).Control(AutomationId=HOME_MARK).Exists(0):
                break
            time.sleep(0.3)
        hide_window()
        self._path = None

    def core(self):
        hide_window()
        _, core = _windows()
        if core is None:
            self._path = None
            raise BridgeError("not_running")
        return auto.ControlFromHandle(core)

    def find(self, aid: str, timeout: float = 0, parent=None):
        control = (parent or self.core()).Control(AutomationId=aid)
        if not control.Exists(timeout, 0.1):
            return None
        # The generic class has no pattern methods, the specific one does.
        return auto.Control.CreateControlFromElement(control.Element)

    def _need(self, aid: str, timeout: float = 2, parent=None):
        control = self.find(aid, timeout, parent)
        if control is None:
            raise BridgeError("missing")
        return control

    # --- navigation -------------------------------------------------------

    def is_connected(self) -> bool:
        return self.find(BACK) is not None or self.find(HOME_MARK, 1) is not None

    def go_home(self) -> None:
        self._path = None
        for _ in range(6):
            if self.find(HOME_MARK):
                self._path = ()
                return
            back = self.find(BACK)
            if back:
                back.GetInvokePattern().Invoke()
            time.sleep(0.5)
        raise BridgeError("not_connected")

    def forget_page(self) -> None:
        """Call after something else has moved the app to another page."""
        self._path = None

    def page_title(self):
        """The first text below the Back button, or None on the home page."""
        if self.find(BACK) is None:
            return None
        for child in self.core().GetChildren():
            if child.ControlTypeName == "TextControl" and child.AutomationId:
                return child
        return None

    def _is_at(self, path: tuple) -> bool:
        if self._path != path:
            return False
        return self.find(self._marks[-1] if path else HOME_MARK) is not None

    def open(self, path: tuple) -> None:
        if self._is_at(path):
            return
        here = self._path
        if here is None or not self._is_at(here):
            self.go_home()
            here = ()
        while path[:len(here)] != here:  # go up to the page both paths share
            here = here[:-1]
            self._path = None
            self._need(BACK, 1).GetInvokePattern().Invoke()
            self._need(self._marks[len(here) - 1] if here else HOME_MARK, 3)
            time.sleep(0.2)
            self._path, self._marks = here, self._marks[:len(here)]
        for cell in path[len(here):]:
            # The home page is complete at once, a missing cell will not turn up later.
            self._need(cell, 0.5).GetInvokePattern().Invoke()
            self._path = None
            deadline = time.time() + 4
            while self.find(cell) or not (title := self.page_title()):
                if time.time() > deadline:
                    raise BridgeError("missing")
                time.sleep(0.1)
            time.sleep(SETTLE)
            here += (cell,)
            self._path = here
            self._marks = self._marks[:len(here) - 1] + [title.AutomationId]

    # --- settings ---------------------------------------------------------

    def _switch(self, setting):
        """The element that has the toggle pattern."""
        if not setting.aid:
            return self._need("ToggleSwitch")
        holder = self._need(setting.aid, 0.5)
        if holder.ControlTypeName == "CheckBoxControl":
            return holder
        return self._need("ToggleSwitch", 0.5, parent=holder)

    def _read_one(self, setting, eq_name):
        """(value, enabled), for numbers (value, enabled, lowest, highest)"""
        if setting.kind == model.TOGGLE:
            switch = self._switch(setting)
            return switch.GetTogglePattern().ToggleState == 1, switch.IsEnabled
        if setting.kind == model.NUMBER:
            slider = self._need(setting.aid, 0.5)
            pattern = slider.GetRangeValuePattern()
            value, low, high = (int(round(number)) - setting.offset
                                for number in (pattern.Value, pattern.Minimum, pattern.Maximum))
            return value, slider.IsEnabled, low, high
        for index, (_, aid) in enumerate(setting.options):
            option = self._need(aid, 0.5)
            if setting.key == model.EQ_PRESET:
                # These are plain buttons. The parent page names the active one.
                if option.Name == eq_name:
                    return index, True
            elif option.GetSelectionItemPattern().IsSelected:
                return index, True
        return None, True

    def read_page(self, page, after=None) -> dict:
        """Setting key -> what _read_one returns. Settings the app does not show are left out.

        after: the setting that was just written, if any.
        """
        try:
            return self._read_page(page, after)
        except BridgeError as error:
            if error.key != "missing":
                raise
            log.info("this model has no page %s", "/".join(page.path))
            return {}

    def _read_page(self, page, after) -> dict:
        eq_name = None
        if any(s.key == model.EQ_PRESET for s in page.settings):
            # Moving a band does not change the preset, which saves the trip up.
            if after is None or after.key == model.EQ_PRESET or self._eq_name is None:
                self.open(page.path[:-1])
                self._eq_name = self._need("EqualizerTypeTB").Name
            eq_name = self._eq_name
        self.open(page.path)
        values = {}
        for setting in page.settings:
            try:
                values[setting.key] = self._read_one(setting, eq_name)
            except BridgeError as error:
                if error.key != "missing":
                    raise
                log.warning("not found in the app: %s", setting.key)
        if eq_name is not None and model.EQ_PRESET in values:
            is_custom = values[model.EQ_PRESET][0] == self._custom_index(page)
            for key, (value, enabled, *limits) in values.items():
                if key != model.EQ_PRESET:
                    values[key] = (value, enabled and is_custom, *limits)
        return values

    @staticmethod
    def _custom_index(page) -> int:
        preset = next(s for s in page.settings if s.key == model.EQ_PRESET)
        return [key for key, _ in preset.options].index("custom")

    def write(self, page, setting, value) -> None:
        self.open(page.path)
        if setting.kind == model.TOGGLE:
            switch = self._switch(setting)
            if not switch.IsEnabled:
                raise BridgeError("disabled")
            pattern = switch.GetTogglePattern()
            if (pattern.ToggleState == 1) != bool(value):
                pattern.Toggle()
        elif setting.kind == model.NUMBER:
            slider = self._need(setting.aid)
            if not slider.IsEnabled:
                raise BridgeError("disabled")
            slider.GetRangeValuePattern().SetValue(value + setting.offset)
        else:
            option = self._need(setting.options[value][1])
            if setting.key == model.EQ_PRESET:
                option.GetInvokePattern().Invoke()
            else:
                option.GetSelectionItemPattern().Select()
        time.sleep(SETTLE)

    def noise_modes(self) -> list:
        """The noise control modes this model has."""
        self.open(())
        return [mode for mode, aid in model.NOISE_BUTTONS.items() if self.find(aid)]

    def set_noise_mode(self, mode: int) -> None:
        self.open(())
        button = self._need(model.NOISE_BUTTONS[mode])
        if not button.IsEnabled:
            raise BridgeError("disabled")
        try:
            button.GetInvokePattern().Invoke()
        except COMError as error:
            if error.hresult == ELEMENT_NOT_ENABLED:
                raise BridgeError("disabled") from error
            raise
