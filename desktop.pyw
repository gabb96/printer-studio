"""Entry point for the macOS app bundle."""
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
    text = str(exc).replace("\\", "\\\\").replace('"', "'")
    subprocess.run(["osascript", "-e", f'display alert "Printer Studio - startup error" message "{text}" as critical'], check=False)
