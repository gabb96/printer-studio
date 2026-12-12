# Build the macOS app with: packaging/build-macos.sh
from pathlib import Path
import os
root = Path(SPECPATH).parent
firmware = root / 'firmware'
libusb = os.environ.get('LIBUSB_DYLIB', '/opt/homebrew/lib/libusb-1.0.dylib')
datas = [(str(root / 'web'), 'web')]
if firmware.is_dir() and any(firmware.glob('*.bin')):
    datas.append((str(firmware), 'firmware'))
a = Analysis(
    [str(root / 'desktop.pyw')], pathex=[str(root)],
    binaries=[(str(Path(libusb).resolve()), 'native')],  # resolved name is libusb-1.0.0.dylib
    datas=datas,
    hiddenimports=['usb.backend.libusb1'],
    excludes=['PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'tkinter', 'gi'],
    hookspath=[], runtime_hooks=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Printer Studio',
          debug=False, strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Printer Studio')
app = BUNDLE(coll, name='Printer Studio.app', icon=str(root / 'packaging/printer.icns'),
             bundle_identifier='com.printerstudio.app',
             info_plist={'CFBundleShortVersionString': os.environ.get('PS_VERSION', '0'),
                         'NSHighResolutionCapable': True,
                         'LSMinimumSystemVersion': '11.0'})
