"""Read-only bundle assets and writable per-user application data."""
import os
import sys
from pathlib import Path


def user_data_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Printer Studio"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Printer Studio"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "Printer Studio"


ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
VERSION = "1.8.1"
DATA_ROOT = user_data_dir() if getattr(sys, "frozen", False) else ROOT
