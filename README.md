# Galaxy Buds Bridge

A screen reader friendly window for the Samsung **Galaxy Buds** app on Windows.

The Samsung app works with a keyboard, but nearly all of its buttons and switches have no name, so
a screen reader only says "button". This program reads that app through Windows UI Automation and
offers the same settings as ordinary, labelled Windows controls.

It is not affiliated with Samsung.

## What it can do

- Noise control: active noise canceling, adaptive, ambient sound, off
- Battery level, position and charging state of both earbuds and the case, spoken when they change,
  for example "Left earbud in the case, charging, 64%"
- Ambient sound options, earbud controls, lights, equalizer with nine custom bands, left-right
  balance, wearing detection, seamless connection, voice commands
- An **All settings** tab that turns any page of the Samsung app into a readable list, for
  everything that has no place on the other tabs
- Earbud software updates, on the All settings tab through the update page of the Samsung app; the bridge asks before
  the update starts
- If the Samsung app stops, the bridge says so and starts it again
- English and Hungarian interface

The window of the Samsung app is hidden while the bridge runs, and returns to the taskbar when the
bridge exits. The mouse and the focus are left alone.

## Shortcuts

These work in every program while the bridge is running:

| Shortcut | Action |
|---|---|
| Ctrl+Alt+Shift+N | Next noise control mode, and speak it |
| Ctrl+Alt+Shift+B | Speak the battery levels |
| Ctrl+Alt+Shift+G | Show the window |

In the window: Ctrl+Tab for the next tab, F5 to read the settings again, F1 for the user guide.

## Language

The bridge follows the display language of Windows, and uses English when there is no translation
for it. To choose another one, open the **Settings** menu (Alt+S in English, Alt+B in Hungarian)
and then **Language**. Texts that come from the Samsung app itself, on the All settings tab, are in
the language of the Samsung app.

## Good to know

- The earbuds report the charging of the case only while the lid is open and an earbud is inside.
  With the lid closed the earbuds drop the link, so nothing comes from the case. The report may
  take about ten seconds.
- Three parts of the Samsung app open only with a mouse click while its window is in front: Search,
  the app's own settings (dark mode, connecting other earbuds) and the gesture tips. They hold no
  earbud settings, and the All settings tab lists what they are.
- An earbud update from the PC may stop as soon as the copying starts, because the earbuds drop
  the link. Updating from the phone, in the Galaxy Wearable app, worked in that case.
- Finding lost earbuds and head tracking are features of the Galaxy Wearable app on the phone. The
  Windows app does not have them, so neither does the bridge.

## Requirements

- Windows 10 or 11
- The [Galaxy Buds app](https://apps.microsoft.com/search?query=Galaxy%20Buds) from the Microsoft Store
- Earbuds that are paired with the computer and work in that app

## Supported earbuds

Developed and tested with **Galaxy Buds3 Pro** and version 7.1.8.0 of the Samsung app. Other models
that the app supports should work too, because settings a model lacks are left out, and the All
settings tab does not depend on the model. They have not been tested. Reports are welcome.

## Download

Get `GalaxyBudsBridge.zip` from the [Releases](../../releases) page, unpack it anywhere and run
`GalaxyBudsBridge.exe`. Keep the files of the folder together.

## Running from source

Python 3.10 or newer:

```
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m galaxy_buds_bridge
```

`build.py` makes a standalone program in the `dist` folder.

## Adding a language

Copy `galaxy_buds_bridge/locales/en.json`, name it after the language code (for example `de.json`),
and translate the values. The language then appears in the menu by itself.

## How it works

- `samsung_app.py` finds the Samsung window and presses, reads and sets its controls.
- `model.py` lists the known pages and settings by automation id.
- `explorer.py` describes any page, without knowing it in advance.
- `status_log.py` follows the log file of the Samsung app, because its window does not reveal the
  active noise control mode.

If the Samsung app changes its log format, the live status falls silent, but the settings keep
working.

The program makes no network connections. Its settings and its own log are in
`%APPDATA%\GalaxyBudsBridge`.

## License

MIT, see [LICENSE](LICENSE).
