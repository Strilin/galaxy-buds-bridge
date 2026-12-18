"""User settings, stored as JSON in %APPDATA%\\GalaxyBudsBridge."""

import json
import os
from pathlib import Path

DEFAULTS = {
    "language": "auto",  # "auto" follows Windows, otherwise a locale code such as "en"
    "announce_wearing": True,  # speak when an earbud is put in or taken out
    "close_samsung": False,  # close the Samsung app together with the bridge
}


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "GalaxyBudsBridge" / "settings.json"


def load() -> dict:
    data = dict(DEFAULTS)
    try:
        stored = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return data
    if isinstance(stored, dict):
        data.update({k: v for k, v in stored.items() if k in DEFAULTS})
    return data


def save(data: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)
