"""Console-free entry point for the desktop launcher."""
import os
import subprocess
import sys
import traceback
from app.main import main

try:
    main()
except Exception as exc:
    traceback.print_exc()
    if "--self-test" in sys.argv or "--verify-bundle" in sys.argv:
        sys.exit(1)
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Printer Studio - startup error", 0x10)
    elif sys.platform == "darwin":
        text = str(exc).replace("\\", "\\\\").replace('"', "'")
        subprocess.run(["osascript", "-e", f'display alert "Printer Studio - startup error" message "{text}" as critical'], check=False)
    else:
        raise
