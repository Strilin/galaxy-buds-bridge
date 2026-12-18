"""What the Galaxy Buds app offers: pages, and the settings on each page.

Automation ids come from the Samsung app (7.1.8.0). They do not depend on its
display language. Run tools/probe_pages.py to look them up after an app update.

Earbud models differ. Whatever a model lacks is left out of the window, and
everything not listed here can still be reached through explorer.py.
"""

from dataclasses import dataclass, field

TOGGLE = "toggle"
CHOICE = "choice"
NUMBER = "number"

# Noise control modes, as the earbuds number them.
OFF, ANC, AMBIENT, ADAPTIVE = 0, 1, 2, 3
NOISE_BUTTONS = {ANC: "ANCButton", ADAPTIVE: "ADPButton", AMBIENT: "ASButton", OFF: "NCOffButton"}
NOISE_ORDER = list(NOISE_BUTTONS)


@dataclass(frozen=True)
class Setting:
    key: str  # also the translation key: "setting.<key>"
    kind: str
    aid: str = ""  # toggle: button that contains the switch, empty = the page's own switch
    options: tuple = ()  # choice: (option key, automation id) pairs
    offset: int = 0  # number: shown value = app value - offset


@dataclass(frozen=True)
class Page:
    path: tuple  # cells to press, starting from the home page
    settings: tuple


@dataclass(frozen=True)
class Tab:
    key: str  # translation key: "tab.<key>"
    pages: tuple = field(default_factory=tuple)


def _page(path: str, *settings: Setting) -> Page:
    return Page(tuple(path.split()), settings)


def _toggle(key: str, aid: str = "") -> Setting:
    return Setting(key, TOGGLE, aid)


def _cycle(side: str, prefix: str) -> tuple:
    return tuple(_toggle(f"{side}_cycle_{mode}", f"{prefix}{aid}ChecKBtn")  # the typo is Samsung's
                 for mode, aid in (("anc", "ANC"), ("adaptive", "ADP"), ("ambient", "AS"), ("off", "Off")))


EQ_PRESET = "eq_preset"
EQ_BANDS = ("63", "125", "250", "500", "1k", "2k", "4k", "8k", "16k")

TABS = (
    Tab("main", (
        # Only there while the matching mode is active.
        _page("", Setting("anc_level", NUMBER, "ANCLevelSlider"),
              Setting("ambient_level", NUMBER, "AmbientLevelSlider")),
    )),
    Tab("ambient", (
        _page("AutoSwitchASButton",
              _toggle("voice_detection", "VoiceDetectionButton"),
              _toggle("siren_detection", "SirenDetectionButton"),
              _toggle("ambient_in_calls", "UseAmbientDuringCallButton")),
        _page("AccessibilityCell CustomizeAsBorder",
              _toggle("hearing_help"),
              Setting("hearing_left", NUMBER, "Level5LeftSliderParan"),
              Setting("hearing_right", NUMBER, "Level5RightSliderParan"),
              _toggle("boost_front", "BoostSoundButton")),
    )),
    Tab("controls", (
        _page("EarbudsControlsCell",
              _toggle("media_controls", "MediaControlsButton"),
              _toggle("answer_call", "AnswerCallButton"),
              _toggle("decline_call", "DeclineCallButton"),
              _toggle("left_hold", "LeftButtonParan"),
              _toggle("right_hold", "RightButtonParan")),
        _page("EarbudsControlsCell LeftButtonParan", *_cycle("left", "L")),
        _page("EarbudsControlsCell RightButtonParan", *_cycle("right", "R")),
        _page("EarbudsControlsCell EarbudLightsButton",
              Setting("lights", CHOICE, options=(
                  ("blinking", "BlinkingRadioBtn"),
                  ("fade", "FadeInAndOutRadioBtn"),
                  ("steady", "SteadyRadioBtn")))),
    )),
    Tab("sound", (
        _page("SoundQualityCell EqualizerCell",
              Setting(EQ_PRESET, CHOICE, options=(
                  ("balanced", "BalancedButton"), ("bass", "BassBoostButton"),
                  ("smooth", "SmoothButton"), ("dynamic", "DynamicButton"),
                  ("clear", "ClearButton"), ("treble", "TrebleBoostButton"),
                  ("custom", "CustomButton"))),
              *(Setting(f"eq_{band}", NUMBER, f"Slider{band}", offset=10) for band in EQ_BANDS)),
        _page("SoundQualityCell", _toggle("adjust_sound", "AdjustSoundButton")),
        _page("AccessibilityCell", Setting("balance", NUMBER, "LrBalanceSlider", offset=16)),
    )),
    Tab("other", (
        _page("InEarDetectionCell",
              _toggle("pause_media", "PauseMediaButton"),
              _toggle("switch_calls", "SwitchCallsButton")),
        _page("AccessibilityCell", _toggle("single_earbud_nc", "SingeBudNCBorder")),
        _page("ManageConnectionsCell SeamlessConnButton", _toggle("seamless")),
        _page("VoiceControlsCell", _toggle("voice_commands", "VoiceCommandsButton")),
    )),
)

# Automation id -> setting key, for naming controls in the explorer
KEY_BY_AID = {s.aid: s.key for tab in TABS for page in tab.pages for s in page.settings if s.aid}
