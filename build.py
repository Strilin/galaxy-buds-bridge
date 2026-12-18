"""Build a standalone program with PyInstaller.

    .venv\\Scripts\\python.exe -m pip install pyinstaller
    .venv\\Scripts\\python.exe build.py

The result is dist\\GalaxyBudsBridge. Copy the whole folder, not only the exe.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed",
        "--name", "GalaxyBudsBridge",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        "--add-data", f"{ROOT / 'galaxy_buds_bridge' / 'locales'}{os.pathsep}galaxy_buds_bridge/locales",
        # Loaded at run time, so PyInstaller cannot see that they are needed.
        "--collect-all", "accessible_output2",
        "--collect-submodules", "comtypes",
        "--collect-all", "uiautomation",
        "--hidden-import", "win32com.client",
        # Not used. Python 3.10.0 also fails to analyze Pillow (IndexError in dis).
        "--exclude-module", "PIL",
        "--exclude-module", "numpy",
        str(ROOT / "run_bridge.py"),
    ], check=True, cwd=ROOT)
