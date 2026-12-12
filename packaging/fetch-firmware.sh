#!/bin/bash
# Download the firmware images published with this fork's latest release into ./firmware.
# The app re-verifies every image against the SHA-256 values locked in the code.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p firmware
TMP=$(mktemp -d)
curl -fsSL -o "$TMP/firmware-images.zip" "https://github.com/gabb96/printer-studio/releases/latest/download/firmware-images.zip"
unzip -q -o "$TMP/firmware-images.zip" -d firmware
rm -rf "$TMP"
python3 - <<'PY'
from app.firmware.catalog import catalog
bad = [c["version"] for c in catalog() if not c["available"]]
print("Firmware OK" if not bad else "Missing/invalid: " + ", ".join(bad))
raise SystemExit(1 if bad else 0)
PY
