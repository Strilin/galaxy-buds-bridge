"""Developer tool: print what a screen reader sees on every tab of the running bridge.

Also goes once through the noise control modes with the global shortcut.
"""

import time

from try_gui_lib import hotkey, log, show, status_bar, tabs, wait_for

wait_for("Betöltve", "Loaded")
print("start mode", log.read().noise)
first = log.read().noise
for count in range(1, 5):
    started = time.time()
    before = log.read().noise
    hotkey("N")
    while log.read().noise == before and time.time() - started < 6:
        time.sleep(0.05)
    print(f"hotkey {count}: mode {log.read().noise} after {time.time() - started:.1f} s, bar: ", end="")
    time.sleep(1.5)
    print(status_bar())
print("back to start mode:", log.read().noise == first)

for index in range(len(tabs())):
    tab = tabs()[index]
    print("=====", tab.Name)
    started = time.time()
    tab.GetSelectionItemPattern().Select()
    time.sleep(0.5)
    wait_for("Betöltve", "Loaded")
    print(f"   loaded in {time.time() - started:.1f} s")
    time.sleep(0.5)
    show()
