"""The web UI package, which puts src/reachy and src/sphero on the import path."""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
for _folder in ("src/reachy", "src/sphero"):
    _path = str(PROJECT_ROOT / _folder)
    if _path not in sys.path:
        sys.path.append(_path)
