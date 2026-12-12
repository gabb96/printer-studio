#!/bin/bash
# Build, verify and package the macOS app. Output: release/PrinterStudio-<ver>-macos-<arch>.zip + update-manifest.json
# Firmware images (gitignored) are bundled from ./firmware if present.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v brew >/dev/null && [ -f /opt/homebrew/lib/libusb-1.0.dylib ] || [ -n "${LIBUSB_DYLIB:-}" ] || { echo "Install libusb: brew install libusb"; exit 1; }
[ -d .build-venv ] || python3 -m venv .build-venv
PY=.build-venv/bin/python
$PY -m pip install -q -r requirements.txt pyinstaller
export PS_VERSION=$($PY -c "from app.core.paths import VERSION; print(VERSION)")
$PY -m unittest discover -s tests

# App icon from the bundled PNG
ICONSET=$(mktemp -d)/printer.iconset; mkdir -p "$ICONSET"
for s in 16 32 64 128 256; do sips -z $s $s web/assets/printer-icon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null; done
cp "$ICONSET/icon_32x32.png" "$ICONSET/icon_16x16@2x.png"; cp "$ICONSET/icon_64x64.png" "$ICONSET/icon_32x32@2x.png"
cp "$ICONSET/icon_256x256.png" "$ICONSET/icon_128x128@2x.png"
iconutil -c icns "$ICONSET" -o packaging/printer.icns

rm -rf build dist
$PY -m PyInstaller --noconfirm packaging/PrinterStudio-macos.spec
APP="dist/Printer Studio.app"
$PY packaging/bundle_manifest_macos.py
codesign --force --deep --sign - "$APP"   # ad-hoc; replace with a Developer ID to distribute without a Gatekeeper prompt
"$APP/Contents/MacOS/Printer Studio" --verify-bundle release/bundle-report.json
"$APP/Contents/MacOS/Printer Studio" --self-test release/self-test.json

mkdir -p release
ZIP="release/PrinterStudio-$PS_VERSION-macos-$(uname -m).zip"
rm -f "$ZIP"; ditto -c -k --keepParent "$APP" "$ZIP"
$PY packaging/release_manifest.py
echo "Built $ZIP"
