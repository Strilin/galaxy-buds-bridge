"""Developer tool: read the status and every known setting. Changes nothing."""
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.INFO)

from galaxy_buds_bridge import i18n, model
from galaxy_buds_bridge.explorer import Explorer
from galaxy_buds_bridge.samsung_app import SamsungApp
from galaxy_buds_bridge.status_log import StatusLog

i18n.set_language(sys.argv[1] if len(sys.argv) > 1 else "en")
print(StatusLog().read())
app = SamsungApp()
print("noise modes", app.noise_modes())
for tab in model.TABS:
    started = time.time()
    for page in tab.pages:
        print(tab.key, "/".join(page.path), app.read_page(page))
    print(f"--- {tab.key}: {time.time() - started:.1f} s")
app.go_home()
explorer = Explorer(app)
for step in (None, "EarbudsControlsCell", "LeftButtonParan"):
    title, items = explorer.scan()
    if step:
        title, items = explorer.press(next(i for i in items if i.aid == step))
    print("=====", title)
    for item in items:
        print("  ", item.label())
app.go_home()
