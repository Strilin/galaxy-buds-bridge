"""Live earbud status, taken from the Samsung app's own log.

The app window does not reveal which noise control mode is active and sometimes
leaves out a battery level, but the app logs every message the earbuds send.
A message looks like: FD, 2 bytes header (size in the low 10 bits), id,
payload, 2 bytes checksum, DD.
"""

import os
import re
import threading
from dataclasses import dataclass, replace
from pathlib import Path

LOG_DIR = (Path(os.environ.get("LOCALAPPDATA", "")) / "Packages"
           / "SAMSUNGELECTRONICSCO.LTD.GalaxyBuds_3c1yjt4zspk6g" / "LocalState" / "Logs")

MSG_ACK = 0x42
MSG_STATUS = 0x60
MSG_FULL_STATUS = 0x61
MSG_NOISE_CHANGED = 0x77
MSG_SET_NOISE = 0x78

# Placement of one earbud
WEARING, IDLE, IN_CASE, IN_CLOSED_CASE = 1, 2, 3, 4
CASE_PLACES = (IN_CASE, IN_CLOSED_CASE)

_RX = re.compile(rb"\[Rx\] (FD(?:-[0-9A-F]{2})+)")
_LINK = re.compile(rb"HandleDeviceConnectionStatusChange.*DEBUG\] Device (connected|disconnected)")


@dataclass(frozen=True)
class Status:
    connected: bool = None  # None = not known yet
    left: int = None  # battery percentages
    right: int = None
    case: int = None
    left_place: int = None
    right_place: int = None
    noise: int = None
    left_charging: bool = None  # None = this model or message does not say
    right_charging: bool = None
    case_charging: bool = None


def _percent(value: int):
    return value if 0 < value <= 100 else None


def apply_message(status: Status, raw: bytes) -> Status:
    if len(raw) < 7 or raw[0] != 0xFD or raw[-1] != 0xDD:
        return status
    header = raw[1] | raw[2] << 8
    if header & 0x3FF != len(raw) - 4:
        return status  # cut short
    msg, data = raw[3], raw[4:-3]

    def battery(at: int) -> Status:
        """left, right, coupled, primary, placement, case"""
        return replace(status, connected=True, left=_percent(data[at]), right=_percent(data[at + 1]),
                       left_place=data[at + 4] >> 4, right_place=data[at + 4] & 15,
                       case=_percent(data[at + 5]))

    if msg == MSG_STATUS and len(data) >= 7:
        new = battery(1)
        if len(data) < 8:
            return new
        bits = data[7]
        # An earbud can only charge in the case. This guards against models that use
        # the byte for something else.
        return replace(new, case_charging=bool(bits & 1),
                       left_charging=bool(bits & 16) and new.left_place in CASE_PLACES,
                       right_charging=bool(bits & 4) and new.right_place in CASE_PLACES)
    if msg == MSG_FULL_STATUS and len(data) >= 13:
        new = battery(2)
        # The charging state is elsewhere in each model's version of this message, so it is
        # not read. What is known stays valid only while the earbud is in the case.
        return replace(new, noise=data[12],
                       left_charging=new.left_charging and new.left_place in CASE_PLACES,
                       right_charging=new.right_charging and new.right_place in CASE_PLACES)
    if msg == MSG_NOISE_CHANGED and data:
        return replace(status, noise=data[0])
    if msg == MSG_ACK and len(data) >= 2 and data[0] == MSG_SET_NOISE:
        return replace(status, noise=data[1])
    return status


class StatusLog:
    """Reads only what was added since the last call. Safe to use from any thread."""

    def __init__(self, folder: Path = LOG_DIR):
        self._folder = folder
        self._lock = threading.Lock()
        self._file = None
        self._offset = 0
        self._status = Status()

    def read(self) -> Status:
        with self._lock:
            # One file per day, the name ends in the date.
            files = sorted(self._folder.glob("GBlog*.log"))
            if self._file is None:
                files = files[-2:]
            else:
                files = [f for f in files if f >= self._file]
            for path in files:
                if path != self._file:
                    self._file, self._offset = path, 0
                self._read_new()
            return self._status

    def forget(self) -> None:
        """Drop what is known, for example when the Samsung app has stopped."""
        with self._lock:
            self._status = Status()

    def _read_new(self) -> None:
        try:
            with open(self._file, "rb") as stream:
                stream.seek(self._offset)
                data = stream.read()
        except OSError:
            return  # try again next time
        end = data.rfind(b"\n") + 1  # leave an unfinished line for the next call
        self._offset += end
        for line in data[:end].splitlines():
            link = _LINK.search(line)
            if link:
                # Old readings mean nothing after a reconnect.
                self._status = Status(connected=link.group(1) == b"connected")
                continue
            message = _RX.search(line)
            if message:
                raw = bytes.fromhex(message.group(1).decode().replace("-", ""))
                self._status = apply_message(self._status, raw)
