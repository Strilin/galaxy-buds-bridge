"""Turns whatever page the Samsung app shows into a flat, named list.

Works without knowing the page, so it also covers earbud models and app
versions that model.py has no entry for.
"""

import re
import time
from dataclasses import dataclass, replace

from . import model
from .i18n import tr
from .samsung_app import BACK, BridgeError

TEXT, BUTTON, SWITCH, CHECK, RADIO, SLIDER = "text", "button", "switch", "check", "radio", "slider"

_NOISE_BY_AID = {aid: mode for mode, aid in model.NOISE_BUTTONS.items()}
_KNOWN_AIDS = {BACK: "explorer.back", "SearchImageButton": "explorer.search",
               "MoreOptionsImageButton": "explorer.more", "MoreOptionsBtn": "explorer.more"}

# Pressing these has consequences that cannot simply be switched back.
RISKY_AIDS = {"ResetButton", "StartOrUpdateButton", "update"}  # opening the update page is safe

# These open only on a real mouse click, which needs the Samsung window in front
# (seen in app 7.1.8.0). They are listed as text that says what is behind them.
CLICK_ONLY_AIDS = {"SearchImageButton": "explorer.click_only.search",
                   "MoreOptionsImageButton": "explorer.click_only.settings",
                   "MoreOptionsBtn": "explorer.click_only.tips"}

# Battery texts of the home page. Without a number they only say "Left". Some translations
# of the Samsung app say "to the left", so our own words are used.
# With the earbuds out of the case the app uses the "Separated" ids.
_BATTERY_AIDS = {"LeftBudBatteryCharge": "left", "RightBudBatteryCharge": "right",
                 "SeparatedLeftBudBatteryCharge": "left",
                 "SeparatedRightBudBatteryCharge": "right", "CaseCharge": "case"}
_EQ_LABEL = re.compile(r"\d+k?")  # the frequencies under the equalizer sliders


@dataclass
class Item:
    kind: str
    name: str
    aid: str = ""
    control: object = None  # press this
    switch: object = None  # element with the toggle pattern
    value: object = None
    enabled: bool = True
    shown: str = ""  # the value as the Samsung app writes it, when it differs from value

    def label(self) -> str:
        parts = [self.name]
        if self.kind == SLIDER:
            parts += [tr("explorer.slider"), self.shown or str(self.value)]
        elif self.kind in (SWITCH, CHECK):
            parts.append(tr("state.on" if self.value else "state.off"))
        elif self.kind == RADIO:
            parts.append(tr("state.selected" if self.value else "state.not_selected"))
        elif self.kind == BUTTON:
            parts.append(tr("explorer.button"))
        if not self.enabled:
            parts.append(tr("state.unavailable"))
        return ", ".join(parts)


def _readable(text: str) -> str:
    """The text, or "" when it is only icon characters."""
    text = " ".join((text or "").split())
    return text if any(ch.isalnum() for ch in text) else ""


def _texts(control, found=None) -> list:
    """Texts inside a control, except the on/off captions inside its switch."""
    found = [] if found is None else found
    for child in control.GetChildren():
        if child.AutomationId == "ToggleSwitch":
            continue
        if child.ControlTypeName == "TextControl" and _readable(child.Name):
            found.append(_readable(child.Name))
        _texts(child, found)
    return found


def _find_switch(control):
    for child in control.GetChildren():
        if child.AutomationId == "ToggleSwitch" and child.GetTogglePattern():
            return child
    return None


def _known_name(aid: str) -> str:
    if aid in _KNOWN_AIDS:
        return tr(_KNOWN_AIDS[aid])
    if aid in _NOISE_BY_AID:
        return tr(f"noise.{_NOISE_BY_AID[aid]}")
    if aid in model.KEY_BY_AID:
        return tr(f"setting.{model.KEY_BY_AID[aid]}")
    return ""


def _has_digit(text: str) -> bool:
    return any(ch.isdigit() for ch in text)


def _tidy(items: list, title: str) -> list:
    """Make the list read well: values next to their names, no empty or repeated parts."""
    # Equalizer: the value text of a band ("+2") goes into its slider, the captions under
    # the sliders ("63", "1k") are dropped, the slider names already say the frequency.
    values = {item.aid[len("Value"):]: item.name for item in items
              if item.kind == TEXT and item.aid.startswith("Value")}
    if values:
        tidy = []
        for item in items:
            if item.kind == TEXT and (item.aid.startswith("Value")
                                      or (not item.aid and _EQ_LABEL.fullmatch(item.name))):
                continue
            band = item.aid[len("Slider"):] if item.kind == SLIDER else None
            if band in values:
                item = replace(item, shown=f"{values[band]} dB")
            tidy.append(item)
        items = tidy
    # A short name followed by a value with a number: one line, "Model number: SM-R630".
    joined = []
    for item in items:
        before = joined[-1] if joined else None
        if (item.kind == TEXT and item.aid not in _BATTERY_AIDS
                and before is not None and before.kind == TEXT
                and len(before.name) <= 30 and not _has_digit(before.name)
                and len(item.name) <= 60 and _has_digit(item.name)
                and not before.name.endswith(":") and before.name != title):
            joined[-1] = replace(before, name=f"{before.name}: {item.name}")
            continue
        if item.kind == TEXT and item.aid in _BATTERY_AIDS:
            number = re.search(r"\d+", item.name)
            if not number:
                continue
            item = replace(item, name=tr(f"explorer.battery.{_BATTERY_AIDS[item.aid]}",
                                         value=number.group()))
        joined.append(item)
    return joined


def _scan_children(parent, title: str, items: list) -> None:
    children = parent.GetChildren()
    for index, control in enumerate(children):
        kind, aid = control.ControlTypeName, control.AutomationId
        if kind in ("ScrollBarControl", "ImageControl", "ThumbControl"):
            continue
        if kind == "TextControl":
            text = _readable(control.Name)
            before = children[index - 1].AutomationId if index else ""
            if text and before not in _NOISE_BY_AID:  # that text is the button's caption
                items.append(Item(TEXT, text, aid))
            continue
        if aid in CLICK_ONLY_AIDS:
            items.append(Item(TEXT, tr(CLICK_ONLY_AIDS[aid]), aid))
            continue
        if kind not in ("ButtonControl", "CheckBoxControl", "RadioButtonControl", "SliderControl"):
            _scan_children(control, title, items)
            continue

        enabled = control.IsEnabled
        if kind == "SliderControl":
            value = int(round(control.GetRangeValuePattern().Value))
            items.append(Item(SLIDER, _known_name(aid) or _readable(control.Name) or aid,
                              aid, control, None, value, enabled))
            continue
        name = ", ".join(_texts(control)) or _readable(control.Name) or _known_name(aid)
        if kind == "RadioButtonControl":
            items.append(Item(RADIO, name or aid, aid, control, None,
                              control.GetSelectionItemPattern().IsSelected, enabled))
        elif kind == "CheckBoxControl":
            items.append(Item(CHECK, name or aid, aid, control, control,
                              control.GetTogglePattern().ToggleState == 1, enabled))
        else:
            switch = _find_switch(control)
            if switch:
                # A nameless button that only holds a switch is the page's main switch.
                items.append(Item(SWITCH, name or title or aid, aid, control, switch,
                                  switch.GetTogglePattern().ToggleState == 1, switch.IsEnabled))
            else:
                items.append(Item(BUTTON, name or aid or tr("explorer.unnamed"), aid, control,
                                  enabled=enabled))


class Explorer:
    def __init__(self, app):
        self._app = app
        # Cells pressed in the explorer from the home page. The other tabs move the app
        # to their own pages, and the explorer has to come back to where the user was.
        self.path = []
        self._shown = None  # title of the page the user sees in the list

    def reload(self) -> tuple:
        """Go back to the explorer's page, then scan it."""
        try:
            self._app.open(tuple(self.path))
        except BridgeError as error:
            if error.key != "missing" or not self.path:
                raise
            self.path = []  # that page is gone, for example after an update
            self._app.open(())
        return self.scan()

    def scan(self) -> tuple:
        """(page title, items)"""
        heading = self._app.page_title()
        title = _readable(heading.Name) if heading else tr("explorer.home")
        items = []
        _scan_children(self._app.core(), title, items)
        self._shown = title
        return title, _tidy(items, title)

    def _after_change(self, wait: float) -> tuple:
        self._app.forget_page()
        time.sleep(wait)
        return self.scan()

    def _check_page(self) -> None:
        """Something else, such as the noise control shortcut, may have moved the app since
        the list was read. Its items would then be gone, or be other ones."""
        if self._shown is not None and self._title() == self._shown:
            return
        self.reload()
        raise BridgeError("moved")

    def press(self, item: Item) -> tuple:
        """Open or press an item."""
        self._check_page()
        if item.kind == TEXT:
            return self.scan()
        if not item.enabled:
            raise BridgeError("disabled")
        if item.kind == CHECK:
            item.switch.GetTogglePattern().Toggle()
        elif item.kind == RADIO:
            item.control.GetSelectionItemPattern().Select()
        elif item.kind != SLIDER:
            before = self._title()
            item.control.GetInvokePattern().Invoke()
            result = self._after_change(1.0)
            if item.aid and result[0] != before:  # it opened a page
                self.path.append(item.aid)
            return result
        return self._after_change(1.0)

    def toggle(self, item: Item) -> tuple:
        """Flip the switch of an item without opening its page."""
        self._check_page()
        if item.switch is None:
            return self.press(item)
        if not item.enabled:
            raise BridgeError("disabled")
        item.switch.GetTogglePattern().Toggle()
        return self._after_change(0.7)

    def adjust(self, item: Item, step: int) -> tuple:
        self._check_page()
        if not item.enabled:
            raise BridgeError("disabled")
        pattern = item.control.GetRangeValuePattern()
        pattern.SetValue(max(pattern.Minimum, min(pattern.Maximum, pattern.Value + step)))
        return self._after_change(0.4)

    def back(self) -> tuple:
        self._check_page()
        back = self._app.find(BACK)
        if back:
            back.GetInvokePattern().Invoke()
            if self.path:
                self.path.pop()
        return self._after_change(0.8)

    def _title(self) -> str:
        heading = self._app.page_title()
        return _readable(heading.Name) if heading else tr("explorer.home")
