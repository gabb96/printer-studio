"""macOS USB transport (libusb via pyusb).

Status: detection only. The Windows build drives the printer through DNP's
closed-source cspstat64.dll, which has no macOS equivalent. Reading identity
and programming firmware therefore need the wire protocol re-implemented here.
Until that is done and verified against hardware, flash() refuses to run
rather than risk a partial write to the printer's bootloader.
"""
DNP_VENDOR_ID = 0x1343


class MacDevice:
    demo = False

    def probe(self):
        try:
            import usb.core
        except ImportError as exc:
            raise RuntimeError("macOS USB support needs pyusb and libusb: "
                               "pip install pyusb && brew install libusb") from exc
        try:
            found = list(usb.core.find(find_all=True, idVendor=DNP_VENDOR_ID) or [])
        except usb.core.NoBackendError as exc:
            raise RuntimeError("libusb not found. Install it with: brew install libusb") from exc
        if not found:
            return []
        raise RuntimeError(
            f"{len(found)} DNP USB device(s) detected, but reading printer identity is not "
            "implemented on macOS yet (the Windows build uses DNP's cspstat64.dll). "
            "Use --demo to explore the app.")

    def flash(self, printer, target, path, emit):
        raise RuntimeError("Firmware transfer is not implemented on macOS yet; no data was sent.")
