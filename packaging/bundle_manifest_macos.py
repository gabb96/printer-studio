"""Record every file inside the macOS app's Resources before zipping."""
import json
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from app.core.paths import VERSION
from app.validation.bundle import file_hash, verify_macos_bundle

folder = root / "dist/Printer Studio.app/Contents/Resources"
manifest = folder / "bundle-manifest.json"
# PyInstaller exposes data directories as symlinks into Contents/Frameworks, so follow them.
found = [Path(d) / f for d, _, names in os.walk(folder, followlinks=True) for f in names]
found = [path for path in found if path.is_file() and path.relative_to(folder).parts[0] not in ("Python", "Python.framework")
         and not path.relative_to(folder).parts[0].startswith(("AppKit", "Foundation", "CoreFoundation", "WebKit"))]
files = {path.relative_to(folder).as_posix(): dict(size=path.stat().st_size, sha256=file_hash(path))
         for path in sorted(found) if path != manifest}
manifest.write_text(json.dumps(dict(version=VERSION, firmware_included=any(k.startswith("firmware/") for k in files),
                                    files=files), indent=2), encoding="utf-8")
print(json.dumps(verify_macos_bundle(folder)))
