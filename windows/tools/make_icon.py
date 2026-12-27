"""Write `windows/assets/pocketdeck.ico` from the icon that the app draws."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from pocketdeck.ui.theme import save_app_ico  # noqa: E402

if __name__ == "__main__":
    app = QGuiApplication([])
    print(f"Generated {save_app_ico(ROOT / 'assets' / 'pocketdeck.ico')}")
