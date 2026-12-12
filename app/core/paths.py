"""Read-only bundle assets and writable per-user application data."""
import sys
from pathlib import Path


def user_data_dir():
    return Path.home() / "Library" / "Application Support" / "Printer Studio"


ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
VERSION = "1.9.0"
DATA_ROOT = user_data_dir() if getattr(sys, "frozen", False) else ROOT
