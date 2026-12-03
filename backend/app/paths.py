"""Where things live. Source checkout: repo folders. Frozen (.exe): read-only bundle for the
frontend, and a per-user writable folder for settings, database, recordings and books."""
import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    return Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[2]


def user_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "EnglishDailyTrainer"
