"""The window: native controls only, so screen readers need no help with it."""

import logging
import sys
import time

import win32gui
import wx

from . import __version__, i18n, model, settings
from .explorer import RISKY_AIDS, SLIDER, TEXT, Explorer
from .i18n import tr
from .samsung_app import (SamsungApp, bring_to_front, close_window, unhide_window,
                          window_exists)
from .speech import Speech
from .status_log import CASE_PLACES, IDLE, WEARING, StatusLog
from .worker import Worker

log = logging.getLogger(__name__)

STATUS_INTERVAL = 500  # ms
# ms without a new change before speaking. Touching an earbud also looks like wearing it,
# mostly while it is put in the case or taken out of it.
WEARING_DELAY = 900
CASE_DELAY = 2000
NUMBER_DELAY = 500  # ms after the last key press before a number is sent
NOISE_RETRY = 1500  # ms, the earbuds refuse a mode that follows the last one too soon
NOISE_TRIES = 4
SKIPPED = object()  # a background read that was left out
# Earbud announcements that also give the battery level
WITH_PERCENT = ("in_case", "charging", "not_charging", "out_of_case")
GONE_AFTER = 2.0  # s the Samsung window must be missing before we call it stopped
RESTART_LIMIT = 3  # automatic restarts of the Samsung app ...
RESTART_PERIOD = 600  # ... within this many seconds; after that only F5 restarts it

# Ctrl+Alt alone is AltGr, which types characters on many keyboard layouts.
HOTKEY_MODIFIERS = wx.MOD_CONTROL | wx.MOD_ALT | wx.MOD_SHIFT
HOTKEYS = (("N", "next_noise_mode"), ("B", "speak_battery"), ("G", "show_window"))


class Row:
    """One setting and its control."""

    def __init__(self, panel, page, setting):
        self.panel, self.page, self.setting = panel, page, setting
        self.reading = None  # last known state, see SamsungApp.read_page
        self.change = 0  # number of the latest change the user made
        self.pending = False  # the latest change is not confirmed yet
        self.sent = None  # its value
        self._timer = None
        self._updating = False
        name = tr(f"setting.{setting.key}")
        self.label = None
        if setting.kind == model.TOGGLE:
            self.widget = wx.CheckBox(panel, label=name)
            self.widget.Bind(wx.EVT_CHECKBOX, lambda e: self._send(self.widget.GetValue()))
        elif setting.kind == model.CHOICE:
            self.label = wx.StaticText(panel, label=name)
            self.widget = wx.Choice(panel, choices=[tr(f"{setting.key}.{key}")
                                                    for key, _ in setting.options])
            self.widget.Bind(wx.EVT_CHOICE, lambda e: self._send(self.widget.GetSelection()))
        else:
            self.label = wx.StaticText(panel, label=name)
            self.widget = wx.SpinCtrl(panel)
            self.widget.Bind(wx.EVT_SPINCTRL, self._on_number)
            self.widget.Bind(wx.EVT_TEXT, self._on_number)
        self.widget.SetName(name)
        self.widget.Disable()
        # Hidden until read: a setting this model lacks would otherwise show up for a moment.
        self.widget.Hide()
        if self.label:
            self.label.Hide()

    def _on_number(self, _event):
        if self._updating:  # SetValue causes events too
            return
        if self._timer:
            self._timer.Stop()
        self._timer = wx.CallLater(NUMBER_DELAY, self._send_number)

    def _send_number(self):
        self._timer = None
        known = self.sent if self.pending else self.reading and self.reading[0]
        if self.widget.GetValue() != known:
            self._send(self.widget.GetValue())

    def _send(self, value):
        self.change += 1
        self.pending, self.sent = True, value
        self.panel.frame.change_setting(self, value)

    def show(self, reading) -> None:
        """reading: what SamsungApp.read_page gave, or None if this model lacks the setting."""
        self.reading = reading
        visible = reading is not None
        self.widget.Show(visible)
        if self.label:
            self.label.Show(visible)
        if not visible or self.pending or self._timer:
            return  # the user has already moved on from this value
        value, enabled, *limits = reading
        self._updating = True
        if self.setting.kind == model.TOGGLE:
            self.widget.SetValue(value)
        elif self.setting.kind == model.CHOICE:
            self.widget.SetSelection(wx.NOT_FOUND if value is None else value)
        else:
            if self.widget.GetRange() != tuple(limits):
                self.widget.SetRange(*limits)
            if self.widget.GetValue() != value:
                self.widget.SetValue(value)
        self._updating = False
        if self.widget.IsEnabled() != enabled:
            self.widget.Enable(enabled)

    def stop(self):
        if self._timer:
            self._timer.Stop()


class SettingsPanel(wx.ScrolledWindow):
    def __init__(self, parent, frame, tab):
        super().__init__(parent, style=wx.VSCROLL | wx.TAB_TRAVERSAL)
        self.SetScrollRate(0, 20)
        self.frame, self.tab = frame, tab
        self.loaded = False
        self.waiting = False  # queued to be read in the background
        self.sizer = wx.BoxSizer(wx.VERTICAL)
        self.add_top()
        self.rows = [Row(self, page, setting) for page in tab.pages for setting in page.settings]
        for row in self.rows:
            if row.label:
                self.sizer.Add(row.label, 0, wx.LEFT | wx.TOP, 8)
            self.sizer.Add(row.widget, 0, wx.ALL, 8)
        self.SetSizer(self.sizer)

    def add_top(self):
        """For subclasses."""

    def show_page(self, page, values: dict) -> None:
        focused = self._focused_row()
        for row in self.rows:
            if row.page is page:
                row.show(values.get(row.setting.key))
        self.Layout()
        self.FitInside()
        if focused and not (focused.widget.IsShown() and focused.widget.IsEnabled()):
            self._leave(focused)

    def _focused_row(self):
        window = wx.Window.FindFocus()
        while window and window is not self:  # the focus may be on an inner part of a control
            for row in self.rows:
                if row.widget is window:
                    return row
            window = window.GetParent()
        return None

    def _leave(self, gone) -> None:
        """The focused control went away. Without this, the focus would be nowhere."""
        index = self.rows.index(gone)
        nearest = self.rows[:index][::-1] + self.rows[index + 1:]
        target = next((row.widget for row in nearest
                       if row.widget.IsShown() and row.widget.IsEnabled()), self.fallback_focus())
        target.SetFocus()
        text = tr("msg.gone", name=tr(f"setting.{gone.setting.key}"))
        self.frame.set_message(text)
        # Later, or the screen reader drops it when it reads the new focus.
        wx.CallLater(700, self.frame.speech.speak, text, False)

    def fallback_focus(self):
        return self.GetParent()  # the tabs

    def has_settings(self) -> bool:
        return any(row.widget.IsShown() for row in self.rows)

    def stop(self):
        for row in self.rows:
            row.stop()


class MainPanel(SettingsPanel):
    def add_top(self):
        self.noise = wx.RadioBox(self, label=tr("group.noise"), majorDimension=1,
                                 choices=[tr(f"noise.{mode}") for mode in model.NOISE_ORDER])
        self.noise.Bind(wx.EVT_RADIOBOX, lambda e: self.frame.set_noise_mode(
            model.NOISE_ORDER[self.noise.GetSelection()]))
        self.sizer.Add(self.noise, 0, wx.ALL, 8)
        label = wx.StaticText(self, label=tr("group.status"))
        self.status = wx.ListBox(self, size=(380, 100))
        self.status.SetName(tr("group.status"))
        self.sizer.Add(label, 0, wx.LEFT | wx.TOP, 8)
        self.sizer.Add(self.status, 0, wx.ALL, 8)

    def fallback_focus(self):
        return self.noise

    def show_modes(self, modes: list) -> None:
        for index, mode in enumerate(model.NOISE_ORDER):
            self.noise.ShowItem(index, mode in modes)

    def show_status(self, status) -> None:
        if status.noise in model.NOISE_ORDER:
            index = model.NOISE_ORDER.index(status.noise)
            if self.noise.GetSelection() != index:
                self.noise.SetSelection(index)
        lines = status_lines(status, self.frame.samsung_up)
        # Touch only what changed, so that a screen reader keeps its place.
        while self.status.GetCount() > len(lines):
            self.status.Delete(self.status.GetCount() - 1)
        for index, line in enumerate(lines):
            if index >= self.status.GetCount():
                self.status.Append(line)
            elif self.status.GetString(index) != line:
                self.status.SetString(index, line)
        if self.status.GetSelection() == wx.NOT_FOUND:
            self.status.SetSelection(0)


class ExplorerPanel(wx.Panel):
    def __init__(self, parent, frame):
        super().__init__(parent)
        self.frame = frame
        self.loaded = False
        self.waiting = False  # queued to be read in the background
        self.items = []
        self.title = None
        self.busy = False
        self.quiet = False  # do not speak the next result
        self.heading = wx.StaticText(self, label=tr("tab.explorer"))
        self.list = wx.ListBox(self, style=wx.LB_SINGLE | wx.WANTS_CHARS)
        self.list.SetName(tr("tab.explorer"))
        hint = wx.StaticText(self, label=tr("explorer.hint"))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.heading, 0, wx.ALL, 8)
        sizer.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        sizer.Add(hint, 0, wx.ALL, 8)
        self.SetSizer(sizer)
        self.list.Bind(wx.EVT_KEY_DOWN, self._on_key)
        self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self._act("press"))

    def _on_key(self, event):
        key = event.GetKeyCode()
        if event.HasAnyModifiers():
            event.Skip()
        elif key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self._act("press")
        elif key == wx.WXK_SPACE:
            self._act("toggle")
        elif key == wx.WXK_BACK:
            self._run(self.frame.explorer.back)
        elif key in (wx.WXK_LEFT, wx.WXK_RIGHT):
            self._act("adjust", 1 if key == wx.WXK_RIGHT else -1)
        elif key == wx.WXK_TAB:
            self.Navigate(0 if event.ShiftDown() else wx.NavigationKeyEvent.IsForward)
        else:
            event.Skip()

    def _act(self, action, *args):
        index = self.list.GetSelection()
        if not 0 <= index < len(self.items):
            return
        item = self.items[index]
        if item.kind == TEXT or (action == "adjust") != (item.kind == SLIDER):
            return
        if item.aid in RISKY_AIDS and wx.MessageBox(
                tr("explorer.confirm", name=item.name), tr("explorer.confirm_title"),
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
            return
        method = getattr(self.frame.explorer, action)
        self._run(lambda: method(item, *args))

    def _run(self, job):
        if self.busy:  # the items on screen are about to be replaced
            return
        self.busy = True
        self.frame.worker.submit(job, self._show, self._failed)

    def _failed(self, key):
        if self:
            self.busy = False
            self.frame.show_error(key)
            if key == "moved":  # back on the page, show it as it is now
                self.quiet = True  # the message above is what the user needs to hear
                self.reload()

    def reload(self):
        if not self.loaded:
            self.list.Set([tr("msg.loading")])
        self._run(self.frame.explorer.reload)

    def _show(self, result):
        if not self:
            return
        self.busy = False
        title, self.items = result
        labels = [item.label() for item in self.items]
        same_page = title == self.title
        index = max(self.list.GetSelection(), 0)
        self.title, self.loaded = title, True
        self.heading.SetLabel(tr("explorer.list", title=title))
        if same_page and len(labels) == self.list.GetCount():
            for row, label in enumerate(labels):
                if self.list.GetString(row) != label:
                    self.list.SetString(row, label)
        else:
            self.list.Set(labels)
            index = min(index, len(labels) - 1) if same_page else 0
        if labels:
            self.list.SetSelection(index)
        self.frame.set_message(tr("msg.loaded"))
        if self.list.HasFocus() and not self.quiet:
            self.frame.speech.speak(labels[index] if same_page and labels else title)
        self.quiet = False

    def stop(self):
        pass


def _battery(value, charging=False) -> str:
    text = tr("status.no_data") if value is None else tr("status.percent", value=value)
    return f"{text}, {tr('status.charging')}" if charging else text


def _place(value) -> str:
    key = f"place.{value}"
    return tr(key if i18n.has(key) else "place.unknown")


def status_lines(status, samsung_up: bool = True) -> list:
    if not samsung_up:
        return [tr("status.samsung_closed")]
    if status.connected is None:
        return [tr("status.unknown")]
    if not status.connected:
        return [tr("status.disconnected")]
    return [tr("status.connected"),
            tr("status.left", battery=_battery(status.left, status.left_charging),
               place=_place(status.left_place)),
            tr("status.right", battery=_battery(status.right, status.right_charging),
               place=_place(status.right_place)),
            tr("status.case", battery=_battery(status.case, status.case_charging))]


def describe(key: str) -> str:
    """What a setting does."""
    if key.startswith("eq_") and key != model.EQ_PRESET:
        key = "eq_band"
    elif "_cycle_" in key:
        key = "cycle"
    return tr(f"describe.{key}")


def help_text() -> str:
    """The user guide, followed by what each setting does."""
    parts = [tr("help.text"), tr("help.settings"), f"{tr('group.noise')}: {tr('describe.noise')}"]
    seen = set()
    for tab in model.TABS:
        for page in tab.pages:
            for setting in page.settings:
                text = describe(setting.key)
                if text not in seen:  # bands and similar groups share one
                    seen.add(text)
                    parts.append(f"{tr(f'setting.{setting.key}')}: {text}")
    return "\n\n".join(parts)


class HelpDialog(wx.Dialog):
    """Read-only text that can be read line by line with the arrow keys."""

    def __init__(self, parent, title, content):
        super().__init__(parent, title=title, size=(640, 480),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        text = wx.TextCtrl(self, value=content, style=wx.TE_MULTILINE | wx.TE_READONLY)
        text.SetName(title)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(text, 1, wx.EXPAND | wx.ALL, 8)
        close = wx.Button(self, wx.ID_CLOSE, tr("help.close"))
        sizer.Add(close, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        self.SetSizer(sizer)
        self.SetEscapeId(wx.ID_CLOSE)
        text.SetInsertionPoint(0)
        text.SetFocus()


class MainFrame(wx.Frame):
    def __init__(self, app):
        super().__init__(None, title=tr("app.title"), size=(640, 620))
        self.app = app
        self.samsung, self.explorer = app.samsung, app.explorer
        self.worker, self.speech, self.status_log = app.worker, app.speech, app.status_log
        self.status = self.status_log.read()
        self._noise_target = None  # mode we are waiting for
        self._noise_wait = None
        self._noise_aloud = False
        self._places = self._places_of(self.status)  # last spoken positions
        self._places_wait = None
        self._places_next = self._places  # what is about to be spoken
        self._percents = {}  # "left"/"right"/"case" -> last real battery level
        self._note_percents(self.status)
        self.samsung_up = True  # False after its window went away, until it is back
        self._starting = False  # a start or restart is under way
        self._missing_since = None  # when the Samsung window was first found missing
        self._restarts = []  # times of automatic restarts
        self._restarting = False  # the restart was already announced
        self._explorer_open = False  # read on the worker thread too

        self._build_menu()
        self.CreateStatusBar()
        panel = wx.Panel(self)
        self.book = wx.Notebook(panel)
        self.panels = []
        for tab in model.TABS:
            cls = MainPanel if tab.key == "main" else SettingsPanel
            self._add_tab(cls(self.book, self, tab), f"tab.{tab.key}")
        self._add_tab(ExplorerPanel(self.book, self), "tab.explorer")
        self.main = self.panels[0]
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.book, 1, wx.EXPAND | wx.ALL, 6)
        panel.SetSizer(sizer)

        self.main.show_status(self.status)
        self.book.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._on_tab)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self._poll_status(), self.timer)
        self.timer.Start(STATUS_INTERVAL)
        self._register_hotkeys()
        wx.CallAfter(self._start)

    def _add_tab(self, panel, title_key):
        self.book.AddPage(panel, tr(title_key))
        self.panels.append(panel)

    def _build_menu(self):
        bar = wx.MenuBar()
        file_menu = wx.Menu()
        self._item(file_menu, "menu.refresh", self.reload)
        self._item(file_menu, "menu.exit", self.Close, wx.ID_EXIT)
        bar.Append(file_menu, tr("menu.file"))

        languages = wx.Menu()
        chosen = self.app.settings["language"]
        for code, name in [("auto", tr("menu.language_auto")), *i18n.available().items()]:
            item = languages.AppendRadioItem(wx.ID_ANY, name)
            item.Check(code == chosen)
            self.Bind(wx.EVT_MENU,
                      lambda e, code=code: wx.CallAfter(self.app.change_language, code), item)
        settings_menu = wx.Menu()
        settings_menu.AppendSubMenu(languages, tr("menu.language"))
        for key in ("announce_wearing", "close_samsung"):
            item = settings_menu.AppendCheckItem(wx.ID_ANY, tr(f"menu.{key}"))
            item.Check(self.app.settings[key])
            self.Bind(wx.EVT_MENU, lambda e, key=key: self.app.change_option(key, e.IsChecked()),
                      item)
        bar.Append(settings_menu, tr("menu.settings"))

        help_menu = wx.Menu()
        self._item(help_menu, "menu.help_item", self._show_help)
        self._item(help_menu, "menu.describe", self._describe_focused)
        self._item(help_menu, "menu.about", lambda: wx.MessageBox(
            tr("about.text", version=__version__), tr("app.title"), wx.OK, self))
        bar.Append(help_menu, tr("menu.help"))
        self.SetMenuBar(bar)

    def _item(self, menu, key, action, item_id=wx.ID_ANY):
        item = menu.Append(item_id, tr(key))
        self.Bind(wx.EVT_MENU, lambda e: action(), item)

    def _show_help(self):
        with HelpDialog(self, tr("help.title"), help_text()) as dialog:
            dialog.ShowModal()

    def _describe_focused(self):
        name, text = None, tr("describe.none")
        window = wx.Window.FindFocus()
        while window and name is None:  # the focus may be on an inner part of a control
            if window is self.main.noise:
                name, text = tr("group.noise"), tr("describe.noise")
            for panel in self.panels:
                for row in getattr(panel, "rows", ()):
                    if row.widget is window:
                        name, text = tr(f"setting.{row.setting.key}"), describe(row.setting.key)
            window = window.GetParent()
        with HelpDialog(self, name or tr("help.title"), text) as dialog:
            dialog.ShowModal()

    # --- messages ---------------------------------------------------------

    def set_message(self, text: str, aloud: bool = False) -> None:
        self.SetStatusText(text)
        if aloud:
            self.speech.speak(text)

    def show_error(self, key: str) -> None:
        if self:
            self.set_message(tr(f"error.{key}"), aloud=True)

    # --- loading ----------------------------------------------------------

    def _prepare(self):
        """Runs on the worker thread."""
        if not self.samsung.is_open():
            # The user may be working in another program, give the focus back to that one.
            previous = win32gui.GetForegroundWindow()
            wx.CallAfter(self._say_starting)
            try:
                self.samsung.launch()
            finally:
                wx.CallAfter(self._take_focus_back, previous)
        return self.samsung.noise_modes()

    def _start(self, restarting: bool = False):
        self._starting, self._restarting = True, restarting
        self.worker.submit(self._prepare, self._on_ready, self._start_failed)

    def _start_failed(self, key):
        if not self:
            return
        self._starting = False
        if not window_exists():
            self._mark_samsung_down()  # the error below says it all, the watch stays quiet
        self.show_error(key)

    def _say_starting(self):
        if self:
            self.set_message(tr("msg.starting"), aloud=not self._restarting)

    def _take_focus_back(self, previous):
        if self:
            bring_to_front(previous or self.GetHandle())

    def _on_ready(self, modes):
        if self:
            self._starting = False
            if not self.samsung_up:
                self.samsung_up = True
                self.main.show_status(self.status)
            self.main.show_modes(modes)
            self.load(self._current())
            self._read_ahead()

    def _read_ahead(self):
        """Reading a tab takes several seconds, so the others are read in the background."""
        for panel in self.panels:
            if (panel is not self._current() and not isinstance(panel, ExplorerPanel)
                    and not panel.loaded):
                self.load(panel, background=True)

    def _current(self):
        return self.panels[max(self.book.GetSelection(), 0)]

    def _on_tab(self, event):
        event.Skip()
        panel = self.panels[event.GetSelection()]
        # The explorer presses what it has shown, so nothing may move the app meanwhile.
        self._explorer_open = isinstance(panel, ExplorerPanel)
        left = self.panels[event.GetOldSelection()] if event.GetOldSelection() >= 0 else None
        if isinstance(left, ExplorerPanel):
            wx.CallAfter(self._read_ahead)
        # The explorer shows wherever the app is now, so it is always read again.
        # A tab that still waits for its turn in the background is read now.
        if not panel.loaded or panel.waiting or isinstance(panel, ExplorerPanel):
            self.load(panel)

    def reload(self):
        for panel in self.panels:
            panel.loaded = False
        self._start()

    def load(self, panel, background: bool = False):
        """Progress is shown in the status bar only. The user found it disturbing when spoken.

        background: read ahead, quietly, after everything the user asked for.
        """
        if isinstance(panel, ExplorerPanel):
            panel.reload()
            return
        panel.loaded, panel.waiting = True, background
        if not background:
            self.set_message(tr("msg.loading"))
        failed_before = []

        def failed(key):
            panel.loaded = False
            if not failed_before and not background:  # every page fails for the same reason
                self.show_error(key)
            failed_before.append(key)

        def finished(page, values):
            if not self:
                return
            if values is SKIPPED:
                panel.loaded = panel.waiting = False  # read when it is opened
                return
            panel.show_page(page, values)
            if page is not panel.tab.pages[-1]:
                return
            if background:
                panel.waiting = False
            elif not failed_before:
                empty = panel is not self.main and not panel.has_settings()
                self.set_message(tr("msg.empty" if empty else "msg.loaded"),
                                 aloud=empty and panel is self._current())

        def read(page):
            if background and self._explorer_open:
                return SKIPPED
            return self.samsung.read_page(page)

        for page in panel.tab.pages:
            self.worker.submit(lambda page=page: read(page),
                               lambda values, page=page: finished(page, values), failed,
                               background)

    def _reread(self, panel, page):
        self.worker.submit(lambda: self.samsung.read_page(page),
                           lambda values: self and panel.show_page(page, values))

    # --- changing ---------------------------------------------------------

    def change_setting(self, row, value):
        panel, page, setting = row.panel, row.page, row.setting
        change = row.change
        self.set_message(tr("msg.saving"))

        def job():
            if row.change != change:
                return None  # a newer value is waiting
            failed = False
            try:
                self.samsung.write(page, setting, value)
            except Exception:
                log.exception("write failed: %s", setting.key)
                failed = True
            if row.change != change:
                return None
            return self.samsung.read_page(page, after=setting), failed

        def done(result):
            if not self or row.change != change:
                return
            row.pending = False
            values, failed = result
            panel.show_page(page, values)
            accepted = not failed and row.reading is not None and row.reading[0] == value
            self.set_message(tr("msg.saved" if accepted else "msg.reverted"), aloud=not accepted)
            # A main switch also changes what the pages below it allow.
            for other in panel.tab.pages:
                if page.path and other is not page and other.path[:len(page.path)] == page.path:
                    self._reread(panel, other)

        def error(key):
            if self and row.change == change:
                row.pending = False
                row.show(row.reading)  # back to the last known value
                self.show_error(key)

        self.worker.submit(job, done, error)

    def set_noise_mode(self, mode: int, aloud: bool = False) -> None:
        self._end_noise_wait()
        self._noise_target, self._noise_aloud = mode, aloud
        self._try_noise_mode(NOISE_TRIES)

    def _try_noise_mode(self, tries: int) -> None:
        mode = self._noise_target
        if not self or mode is None:
            return
        if tries == 0:
            self._end_noise_wait()
            self.main.show_status(self.status)
            self.set_message(tr("msg.reverted"), aloud=True)
            return

        def sent(_):
            if self and self._noise_target == mode:
                for delay in (150, 350, 700):
                    wx.CallLater(delay, self._poll_status)
                self._noise_wait = wx.CallLater(NOISE_RETRY, self._try_noise_mode, tries - 1)

        def failed(key):
            if key == "disabled":  # the app locks the buttons briefly after a change
                sent(None)
            else:
                self._noise_failed(key)

        self.worker.submit(lambda: self.samsung.set_noise_mode(mode), sent, failed)

    def _noise_failed(self, key):
        if self:
            self._end_noise_wait()
            self.main.show_status(self.status)
            self.show_error(key)

    def _end_noise_wait(self):
        self._noise_target = None
        if self._noise_wait:
            self._noise_wait.Stop()
            self._noise_wait = None

    def _poll_status(self):
        if not self:
            return
        self._watch_samsung()
        if not self.samsung_up:
            return  # what the log says now is old, it is read again once the app is back
        new = self.status_log.read()
        self._note_percents(new)
        self._watch_places(new)
        if self._noise_target is not None:
            if new.noise != self._noise_target:
                return  # keep showing what the user picked until it is confirmed
            self._end_noise_wait()
            self.set_message(tr(f"noise.{new.noise}"), aloud=self._noise_aloud)
        old, self.status = self.status, new
        if new != old:
            self.main.show_status(new)
            if new.noise != old.noise and self._current() is self.main:
                self._reread(self.main, self.main.tab.pages[0])  # the levels belong to one mode

    # --- the Samsung app stopping -------------------------------------------

    def _watch_samsung(self) -> None:
        """Notice when the Samsung window goes away. The app may be closed by a request
        (seen on 2026-12-14) and come back in the background, without a window and
        without data from the earbuds, so the old status would stay on screen."""
        if self._starting or window_exists():
            self._missing_since = None
            if not self._starting and not self.samsung_up:
                log.info("Samsung app window is back")
                self._start()  # someone else started it, read everything again
            return
        if not self.samsung_up:
            return
        now = time.monotonic()
        if self._missing_since is None:
            self._missing_since = now
        elif now - self._missing_since >= GONE_AFTER:
            self._samsung_stopped()

    def _mark_samsung_down(self) -> None:
        """Forget everything that came from the app, it is no longer true."""
        self.samsung_up = False
        self._missing_since = None
        self._end_noise_wait()
        if self._places_wait:
            self._places_wait.Stop()
            self._places_wait = None
        # Nothing is spoken about the earbuds until fresh data arrives.
        self._places = self._places_next = (None, None, None)
        self._percents = {}
        self.status_log.forget()
        self.status = self.status_log.read()
        for panel in self.panels:
            panel.loaded = False
        self.worker.submit(self.samsung.forget_page)
        self.main.show_status(self.status)

    def _samsung_stopped(self) -> None:
        log.warning("Samsung app window gone")
        self._mark_samsung_down()
        now = time.monotonic()
        self._restarts = [t for t in self._restarts if now - t < RESTART_PERIOD]
        if len(self._restarts) >= RESTART_LIMIT:
            log.warning("not restarting it again, %d restarts already", len(self._restarts))
            self.set_message(tr("msg.samsung_stopped"), aloud=True)
            return
        self._restarts.append(now)
        self.set_message(tr("msg.samsung_restarting"), aloud=True)
        self._start(restarting=True)

    @staticmethod
    def _places_of(status, before=(None, None, None)) -> tuple:
        """What there is to speak about the left earbud, the right one and the case.

        Without news about one of them, for example while the link drops, it stays as before.
        """
        def earbud(place, charging):
            if place in CASE_PLACES:
                return "charging" if charging else "in_case"
            return {WEARING: "in", IDLE: "out"}.get(place)

        case = {True: "charging", False: "not_charging"}.get(status.case_charging)
        now = (earbud(status.left_place, status.left_charging),
               earbud(status.right_place, status.right_charging), case)
        return tuple(new or old for new, old in zip(now, before))

    def _watch_places(self, status) -> None:
        now = self._places_of(status, self._places)
        if now == self._places_next:
            return
        self._places_next = now
        if self._places_wait:
            self._places_wait.Stop()
            self._places_wait = None
        if now == self._places:  # back where it was, only a flicker
            return
        leaves_case = any(before in ("charging", "in_case") and after in ("in", "out")
                          for before, after in zip(self._places, now))
        self._places_wait = wx.CallLater(CASE_DELAY if leaves_case else WEARING_DELAY,
                                         self._speak_places)

    def _note_percents(self, status) -> None:
        """In a closed case an earbud drops the link and reports 0, which is not true.
        The last real level is kept for that case."""
        for part, value in (("left", status.left), ("right", status.right),
                            ("case", status.case)):
            if value is not None:
                self._percents[part] = value

    def _speak_places(self):
        self._places_wait = None
        if not self:
            return
        old, self._places = self._places, self._places_next
        log.info("places: %s -> %s", old, self._places)
        if not self.app.settings["announce_wearing"]:
            return
        parts = []
        for part, before, after in zip(("left", "right", "case"), old, self._places):
            if before is None or before == after:  # None: just learned, nothing has happened
                continue
            if (before, after) == ("charging", "in_case"):
                after = "not_charging"
            elif before in ("charging", "in_case") and after == "out":
                after = "out_of_case"
            text = tr(f"wearing.{part}_{after}")
            percent = self._percents.get(part)
            if after in WITH_PERCENT and percent is not None:
                text = f"{text}, {tr('status.percent', value=percent)}"
            parts.append(text)
        if parts:
            self.speech.speak(", ".join(parts), interrupt=False)

    # --- shortcuts --------------------------------------------------------

    def _register_hotkeys(self):
        self._hotkey_ids = []
        for letter, action in HOTKEYS:
            hotkey_id = wx.NewIdRef()
            if self.RegisterHotKey(hotkey_id, HOTKEY_MODIFIERS, ord(letter)):
                self._hotkey_ids.append(hotkey_id)
                self.Bind(wx.EVT_HOTKEY, lambda e, action=action: getattr(self, action)(),
                          id=hotkey_id)
            else:
                log.warning("hotkey taken: %s", letter)
                wx.CallAfter(self.set_message,
                             tr("msg.hotkey_taken", keys=f"Ctrl+Alt+Shift+{letter}"), True)

    def next_noise_mode(self):
        modes = [m for i, m in enumerate(model.NOISE_ORDER) if self.main.noise.IsItemShown(i)]
        now = self.status.noise if self._noise_target is None else self._noise_target
        index = modes.index(now) + 1 if now in modes else 0
        self.set_noise_mode(modes[index % len(modes)], aloud=True)

    def speak_battery(self):
        status = self.status_log.read()
        if not status.connected or not self.samsung_up:
            self.speech.speak(status_lines(status, self.samsung_up)[0])
            return
        self.speech.speak(tr("status.speak", left=_battery(status.left, status.left_charging),
                             right=_battery(status.right, status.right_charging),
                             case=_battery(status.case, status.case_charging)))

    def show_window(self):
        if self.IsIconized():
            self.Iconize(False)
        self.Show()
        self.Raise()

    # --- closing ----------------------------------------------------------

    def _on_close(self, event):
        self.timer.Stop()
        self._end_noise_wait()
        if self._places_wait:
            self._places_wait.Stop()
        for panel in self.panels:
            panel.stop()
        for hotkey_id in self._hotkey_ids:
            self.UnregisterHotKey(hotkey_id)
        event.Skip()


class BridgeApp(wx.App):
    def OnInit(self):
        self.settings = settings.load()
        i18n.set_language(self.settings["language"])
        self.instance = wx.SingleInstanceChecker("GalaxyBudsBridge-" + wx.GetUserId())
        self.speech = Speech()
        if self.instance.IsAnotherRunning():
            self.speech.speak(tr("msg.already_running"))
            return False
        self.samsung = SamsungApp()
        self.explorer = Explorer(self.samsung)
        self.status_log = StatusLog()
        self.worker = Worker(wx.CallAfter)
        self.open_window()
        return True

    def OnExit(self):
        if hasattr(self, "samsung"):  # not when another copy was already running
            if self.settings["close_samsung"]:
                close_window()
            else:
                unhide_window()
        return 0

    def open_window(self):
        self.frame = MainFrame(self)
        self.SetTopWindow(self.frame)
        self.frame.Show()

    def change_option(self, key: str, value: bool) -> None:
        self.settings[key] = value
        settings.save(self.settings)

    def change_language(self, code: str) -> None:
        self.settings["language"] = code
        settings.save(self.settings)
        i18n.set_language(code)
        self.SetExitOnFrameDelete(False)
        self.frame.Close()  # first, it holds the shortcuts
        self.open_window()
        self.SetExitOnFrameDelete(True)


def main():
    folder = settings.settings_path().parent
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=folder / "bridge.log", filemode="w", encoding="utf-8",
                        level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    BridgeApp(False).MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
