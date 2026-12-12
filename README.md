# Printer Studio for macOS

A macOS application for managing DNP firmware on a converted DI Support DI-RS1
(and returning it to original DI-RS1 01.02). Python backend, local HTML interface, a
native `libusb` transport speaking the DNP command protocol, and a WebKit window.
This is a macOS port of [guillaumevd/printer-studio](https://github.com/guillaumevd/printer-studio);
the Windows version and its closed `cspstat64.dll` bridge are not part of this repository.

Version 1.9.0 (macOS port of 1.8.1) offers a shared illustrated catalog for DNP, original DI-RS1 and
**DNP VG-RX1HS 2.21**, the custom edition tested with DNP,
DI Support and Citizen CY-02 media on the converted DI-RS1. Printer Studio
detects this edition automatically. Stock DNP images remain separate and retain
their original DNP-only media policy. See [VG-RX1HS details](docs/vg-rx1hs.md).
The DS-RX1 USB/protocol identity stays unchanged for existing drivers and Hot
Folder; external software can continue to show RX1HS.

Printer information and firmware selection share a dashboard that fits the window height.
Activity has its own separate tab.
The log is shown only when selected; its entries can scroll inside that tab.

The application also supports return to original **DI-RS1 01.02** for DI-RS1 printers
previously converted to DNP. Firmware restoration from DNP 2.21 and subsequent
printing were verified on the project's printer on 6 October 2026. Factory DNP
printers are not supported. The bridge verifies the original DI boot/recovery,
firmware checksum and printer identity, then uses the existing DI update transport.
It does not make an automatic firmware backup before transfer. The recovered
package includes only application firmware, excluding donor settings and identity.
Final checks require DI firmware/model, unchanged serial and CWD. Other DNP
source versions remain supported by the guards but untested for restoration on hardware.
Private printer logs are not uploaded by the app.

The recovered DI payload is excluded from Git and must be supplied locally for
this build as `firmware/DI-RS1_0102.bin` with the hash locked in
`app/firmware/di_support.py`; it is bundled into the app when present at build time.

## Install and run

```bash
brew install libusb
./Launch.command            # add --demo to simulate without a printer
```

Or build the app: `packaging/build.sh` runs the tests and produces `Printer Studio.app` and
`release/PrinterStudio-<version>-macos-<arch>.zip` (ad-hoc signed, not notarized: right-click, Open, the first time).
Firmware images are not stored in Git: run `packaging/fetch-firmware.sh` (downloads `firmware-images.zip` from the latest release and verifies every hash) before building to bundle them.

## Updates

The app checks this repository's latest GitHub Release for `PrinterStudio-<version>-macos-<arch>.zip` and
`update-manifest.json`, verifies the SHA-256, and swaps its own bundle. Application updates never flash the printer.

## USB

`app/printer/transports/macos.py` drives the printer directly over libusb (ESC-P command protocol as documented by
Gutenprint's DNP backend). Detection and reads are verified on a real DS-RX1; firmware transfer has been tested
against a simulated printer only. Keep the printer powered and connected until its version and serial are verified.
The app sends no CWD, RFID, calibration, serial or counter write commands.

## Printer firmware

Connect one compatible printer, refresh detection, verify its identity, select a
firmware version and review the proposed route before confirming.
Keep the printer powered on and USB connected until its version and serial number
are verified after restart. Do not use other printer utilities during a transfer.

Bundled catalog: DNP **02.04, 02.07, 02.10, 02.21**. Upgrades follow successive
versions; downgrades send the selected image directly. Same-version transfers are
blocked. A separate action restores original DI-RS1 01.02 on compatible converted DI printers.

The upward sequence and the 02.21 â†’ 02.10 downgrade have been verified on the
project's converted printer. Other downward transitions remain unverified on
hardware. A successful version check does not replace a test print.

This tool expects the retained **DI-RS1_RW_1.00** bootloader. It is not a general
updater for original DNP printers or other printer models. Payloads are locked by
SHA-256 in Python and C#. Only the outer wrapper is adapted to the DI bootloader;
DNP application code is unchanged. No CWD, RFID, calibration, serial-number or
counter write commands are imported by the bridge.

## Data and recovery

Installed and portable editions store logs in `~/Library/Application Support/Printer Studio/logs`.
They survive application upgrades and uninstall. Source mode keeps logs locally.
New instances share a per-user hardware lock across install locations. Close old
instances before launching a newer build. Setup does not force-close the app.

An interrupted operation leaves `active.json` and blocks further firmware writes.
Inspect the log and the printer in read-only mode first. Archive the marker only
once normal firmware and the expected identity have been confirmed. An unexpected
bootloader state requires diagnosis; no automatic retry is performed.

Update downloads and installer logs are stored under the application's `updates`
directory. Printer data and logs are not published to GitHub.

## Source development

Python 3.12+ and `brew install libusb`. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`,
then `.venv/bin/python run.py --demo`. Run the tests with `python3 -m unittest discover -s tests`.
Tests that need the firmware images skip themselves when `./firmware/` is empty.

## Components

- `app/core/`: shared bundle paths and application version.
- `app/firmware/`: verified image catalog and transition planning.
- `app/printer/`: serialized operations, logs and the libusb/demo transports (`transports/macos.py` holds the USB protocol and guarded firmware transfer).
- `app/desktop/`: macOS workspace, splash and GitHub application updates.
- `app/web/`: loopback HTTP server.
- `app/validation/`: complete bundle integrity checks and isolated desktop tests.
- `web/scripts/components/`: printer, firmware and activity views.
- `web/`: HTML, CSS and printer artwork.
- `packaging/`: PyInstaller spec and the macOS build script.
- `tests/`: firmware orchestration, HTTP security, updater and USB protocol tests.

The startup flow was inspired by [VG-Timing](https://github.com/guillaumevd/vgtiming).

## Commercial use

Commercial use requires prior permission from Vandriessche Guillaume.
Contact: +32 499 90 82 93. This notice concerns Printer Studio; bundled vendor resources retain their respective rights.

## Distribution integrity

Both distributions contain a `bundle-manifest.json` covering every application file. Verify an extracted or installed package without accessing USB:

```powershell
& './Printer Studio.exe' --verify-bundle 'C:/Temp/bundle-report.json'
```

The desktop self-test also verifies the bundle, displays an unconverted simulated DI-RS1 01.02, runs the four-step conversion and verifies a DNP downgrade. Native protocol tests compile the actual bridge workflow against a simulated USB API; no vendor DLL is loaded by those tests.
