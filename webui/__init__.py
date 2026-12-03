"""Browser UI for the AR maze: live video, guided floor calibration, maze overlay, Sphero panel.

The floor geometry (src/reachy/floor.py), the cameras (src/reachy/camera.py) and the Sphero
(src/sphero/bolt.py) live under src/, so their folders go on the import path.
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
for _folder in ("src/reachy", "src/sphero"):
    _path = str(PROJECT_ROOT / _folder)
    if _path not in sys.path:
        sys.path.append(_path)
