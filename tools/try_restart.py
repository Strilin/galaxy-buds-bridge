"""Offline check of the Samsung-stop handling: fake app, fake window, fake speech."""
import sys
import time

import wx

from galaxy_buds_bridge import gui, i18n
from galaxy_buds_bridge.status_log import Status
from galaxy_buds_bridge.worker import Worker

i18n.set_language("hu")
gui.STATUS_INTERVAL = 100
gui.GONE_AFTER = 0.3
window = {"up": True}
gui.window_exists = lambda: window["up"]
gui.bring_to_front = lambda hwnd: None
said = []


class FakeSamsung:
    launches = 0
    fail = False

    def is_open(self):
        return window["up"]

    def launch(self):
        self.launches += 1
        time.sleep(0.2)
        if self.fail:
            raise RuntimeError
        window["up"] = True

    def noise_modes(self):
        return [0, 1, 2, 3]

    def read_page(self, page, after=None):
        return {}

    def forget_page(self):
        pass


class FakeLog:
    def __init__(self):
        self.status = Status(connected=True, left=80, right=70, case=50, left_place=1, right_place=1)

    def read(self):
        return self.status

    def forget(self):
        self.status = Status()


class FakeSpeech:
    def speak(self, text, interrupt=True):
        said.append(text)


class App(wx.App):
    def OnInit(self):
        self.settings = {"language": "hu", "announce_wearing": True, "close_samsung": False}
        self.samsung = FakeSamsung()
        self.explorer = None
        self.status_log = FakeLog()
        self.speech = FakeSpeech()
        self.worker = Worker(wx.CallAfter)
        self.frame = gui.MainFrame(self)
        wx.CallLater(800, self.step1)
        return True

    def lines(self):
        lb = self.frame.main.status
        return [lb.GetString(i) for i in range(lb.GetCount())]

    def step1(self, n=1):
        print(f"[{n}]", self.lines(), "up", self.frame.samsung_up,
              "launches", self.samsung.launches, "said", said)
        said.clear()
        if n == 6:
            self.frame.Close()
            return
        window["up"] = n == 5  # close it again, at the end start it by hand
        wx.CallLater(1500, self.step1, n + 1)


App(False).MainLoop()
