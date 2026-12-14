"""macOS USB transport: the DNP ESC-P command protocol over libusb (pyusb).

The Windows build goes through DNP's closed cspstat64.dll. This module speaks
the same printer-side protocol directly, as documented by the open-source
Gutenprint DNP backend (backend_dnpds40.c) plus the NOR-read command already
used by native/firmware/DiRestore.cs. It is verified against a fake link in
tests, not yet against a real printer.

Wire format: a 32-byte command  ESC 'P' | arg1[6] | arg2[16] | arg3[8]
(space padded; arg3 = decimal length of an optional payload that follows).
Replies are an 8-digit ASCII length, then that many bytes.
"""
import hashlib
import os
import time
from pathlib import Path

from app.firmware.catalog import firmware_name
from app.core.paths import ROOT

DNP_VENDOR_ID = 0x1343
TIMEOUT_MS = 10000
BOOT_NAME = "DI-RS1_RW_1.00"
IDLE_STATUS = "0x00010001"  # keep the Windows DLL's status vocabulary used by PrinterService


def build_cmd(arg1, arg2="", payload_len=0):
    cmd = bytearray(b" " * 32)
    cmd[0], cmd[1] = 0x1B, 0x50
    cmd[2:2 + len(arg1)] = arg1.encode()
    cmd[8:8 + len(arg2)] = arg2.encode()
    if payload_len:
        cmd[24:32] = b"%08d" % payload_len
    return bytes(cmd)


def clean(raw):
    text = raw.split(b"\r", 1)[0].split(b"\0", 1)[0]
    return text.decode("ascii", "replace").strip()


class UsbLink:
    """One claimed printer interface with its bulk endpoints."""

    def __init__(self, dev):
        import usb.util
        self.dev, self.util = dev, usb.util
        dev.set_configuration()
        cfg = dev.get_active_configuration()
        intf = next((i for i in cfg if i.bInterfaceClass == 7), cfg[(0, 0)])
        self.iface = intf.bInterfaceNumber
        try:
            if dev.is_kernel_driver_active(self.iface):
                dev.detach_kernel_driver(self.iface)
        except (NotImplementedError, usb.core.USBError):
            pass
        usb.util.claim_interface(dev, self.iface)
        self.out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK)
        self.inp = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK)
        if not self.out or not self.inp:
            raise RuntimeError("Printer bulk endpoints not found.")

    def write(self, data, timeout=TIMEOUT_MS):
        view, chunk = memoryview(data), 65536
        for i in range(0, len(view), chunk):
            self.out.write(bytes(view[i:i + chunk]), timeout)

    def read(self, size, timeout=TIMEOUT_MS):
        out = bytearray()
        while len(out) < size:
            got = bytes(self.inp.read(max(size - len(out), 512), timeout))
            if not got:
                break
            out += got
        return bytes(out[:size])

    def close(self):
        try:
            self.util.release_interface(self.dev, self.iface)
        finally:
            self.util.dispose_resources(self.dev)


class Printer:
    """Protocol operations over any link exposing write()/read()."""

    def __init__(self, link):
        self.link = link

    def query(self, arg1, arg2, extra=b""):
        self.link.write(build_cmd(arg1, arg2, len(extra)) + extra)
        header = self.link.read(8)
        if len(header) != 8 or not header.isdigit():
            raise RuntimeError("Invalid reply header from printer.")
        n = int(header)
        body = self.link.read(n)
        if len(body) != n:
            raise RuntimeError("Short reply from printer.")
        return body

    def text(self, arg1, arg2, extra=b""):
        return clean(self.query(arg1, arg2, extra))

    def status(self):
        raw = self.text("STATUS", "")
        code = int(raw or 9999)
        return IDLE_STATUS if code == 0 else "0x%08X" % (0x20000000 + code)

    def read_nor(self, start, length):
        """Read 32-bit words via MNT_RD MEMORYDUMP32 (same ranges as DiRestore.cs)."""
        edition = (start == 0x1C046800 and length == 32) or (start == 0x1C046400 and length == 64)
        if not edition and (start < 0x20000000 or start + length > 0x20200000
                            or start % 4 or length <= 0 or length % 4):
            raise ValueError("Invalid NOR read range")
        data = bytearray()
        for off in range(0, length, 4):
            reply = self.query("MNT_RD", "MEMORYDUMP32", b"%08X" % (start + off))
            if len(reply) != 8 or any(c not in b"0123456789abcdefABCDEF" for c in reply):
                raise RuntimeError("Invalid NOR response; no firmware transferred.")
            data += int(reply, 16).to_bytes(4, "big")
        return bytes(data)

    def require_di_boot(self):
        boot, recovery = self.read_nor(0x20002000, 32), self.read_nor(0x20010000, 64)
        if (boot[4:19] != b"DIRS1_BOOT 1.00" or recovery[8:22] != b"DI-RS1_RW_1.00"
                or recovery[48:52] != bytes.fromhex("1801e7fe")):
            raise RuntimeError("DI restoration is only supported on converted DI-RS1 printers "
                               "with the original DI bootloader. No update mode requested.")

    def media_edition(self, firmware):
        from app.firmware import vg_rx1hs
        if firmware != "DS-RX1 02.21":
            return "stock"
        try:
            if self.read_nor(0x1C046800, 32) == vg_rx1hs.MARKER:
                return vg_rx1hs.TARGET
            shim = self.read_nor(0x1C046400, 64).hex().upper()
            return vg_rx1hs.TARGET if shim == vg_rx1hs.PREDECESSOR_SHIM else "stock"
        except Exception:
            return "unknown"

    def info(self):
        firmware = self.text("INFO", "FVER")
        model = 91 if firmware.startswith("DI-RS1") else 5
        if "RW" in firmware:  # bootloader (flash mode): nothing else is queryable
            return dict(model=91, firmware=firmware, status=self.status(), edition="unknown",
                        display_name="DI-RS1", serial="", cwd="", counter=-1, media=-1, capacity=-1)
        status = self.status()
        normal = firmware.startswith(("DS-RX1 ", "DI-RS1 "))
        edition = self.media_edition(firmware) if normal and status == IDLE_STATUS else "unknown"
        count = lambda a, b, off: int(self.text(a, b)[off:] or -1)
        return dict(model=model, firmware=firmware, status=status, edition=edition,
                    display_name="DNP VG-RX1HS" if edition == "VG-02.21" else "DI-RS1" if model == 91 else "DNP DS-RX1",
                    serial=self.text("INFO", "SERIAL_NUMBER") if normal else "",
                    cwd=self.text("TBL_RD", "Version") if normal else "",
                    counter=count("MNT_RD", "COUNTER_LIFE", 2) if normal else -1,
                    media=count("INFO", "MQTY", 4) if normal else -1,
                    capacity=count("INFO", "MQTY_DEFAULT", 4) if normal else -1)


class MacDevice:
    demo = False

    @staticmethod
    def _candidates():
        found = [str(p) for p in sorted((ROOT / "native").glob("libusb-1*.dylib"))]
        found += [str(p) for pattern in ("/opt/homebrew/lib", "/usr/local/lib", "/opt/local/lib")
                  for p in sorted(Path(pattern).glob("libusb-1*.dylib"))]
        try:
            import subprocess
            prefix = subprocess.run(["brew", "--prefix", "libusb"], capture_output=True, text=True, timeout=10).stdout.strip()
            if prefix:
                found += [str(p) for p in sorted((Path(prefix) / "lib").glob("libusb-1*.dylib"))]
        except Exception:
            pass
        return list(dict.fromkeys(found))

    @staticmethod
    def _backend():
        """First libusb that actually loads; remembers why the others did not."""
        import ctypes
        import usb.backend.libusb1 as libusb1
        MacDevice.load_errors = []
        for candidate in MacDevice._candidates():
            try:
                ctypes.CDLL(candidate)
            except OSError as exc:
                MacDevice.load_errors.append(f"{candidate}: {exc}")
                continue
            backend = libusb1.get_backend(find_library=lambda _name, c=candidate: c)
            if backend is not None:
                return backend
            MacDevice.load_errors.append(f"{candidate}: loaded but pyusb rejected it")
        return libusb1.get_backend()

    @staticmethod
    def _find():
        try:
            import usb.core
        except ImportError as exc:
            raise RuntimeError("Install USB support: pip install pyusb") from exc
        backend = MacDevice._backend()
        if backend is None:
            detail = "; ".join(MacDevice.load_errors) or "no libusb-1.0 dylib found"
            raise RuntimeError("libusb could not be loaded (" + detail + "). Install it with: brew install libusb")
        try:
            return list(usb.core.find(find_all=True, idVendor=DNP_VENDOR_ID, backend=backend) or [])
        except usb.core.NoBackendError as exc:
            raise RuntimeError("libusb not found. Install it with: brew install libusb") from exc

    def _open(self, devices):
        if len(devices) != 1:
            raise RuntimeError("Connect exactly one compatible printer.")
        return UsbLink(devices[0])

    def probe(self):
        devices = self._find()
        if not devices:
            return []
        link = self._open(devices[:1]) if len(devices) == 1 else None
        if link is None:
            return [dict(model=0, firmware="Unsupported model", serial="", status="unknown")] * len(devices)
        try:
            return [Printer(link).info()]
        finally:
            link.close()

    def _wait_reenumerate(self, predicate, tries, delay):
        for _ in range(tries):
            time.sleep(delay)
            try:
                devices = self._find()
            except RuntimeError:
                continue
            if len(devices) == 1:
                try:
                    link = UsbLink(devices[0])
                except Exception:
                    continue
                try:
                    info = Printer(link).info()
                finally:
                    link.close()
                if predicate(info):
                    return info
            elif len(devices) > 1:
                raise RuntimeError("Multiple printers detected after transfer")
        return None

    def flash(self, printer, target, path, emit):
        payload = open(path, "rb").read()
        payload += b"\0" * (-len(payload) % 4)  # the protocol requires 4-byte multiples
        link = self._open(self._find())
        try:
            session = Printer(link)
            live = session.info()
            if live["serial"] != printer["serial"] or live["firmware"] != printer["firmware"]:
                raise RuntimeError("Printer identity or status has changed")
            restoring_or_vg = target in ("VG-02.21", "DI-RS1 01.02")
            original_cwd = live["cwd"] if restoring_or_vg else ""
            if restoring_or_vg:
                session.require_di_boot()
            emit("Identity and checksum verified. Entering update mode.")
            link.write(build_cmd("FW_UPD", "FLASH_REWRITE"))  # printer detaches and re-enumerates
        finally:
            link.close()
        boot = self._wait_reenumerate(lambda i: i["firmware"] == BOOT_NAME, 60, 0.5)
        if not boot:
            raise RuntimeError("Expected DI bootloader not detected. No firmware transferred.")
        emit(f"DI bootloader confirmed. Transferring {len(payload)} bytes.")
        link = self._open(self._find())
        try:
            link.write(build_cmd("FW_UPD", "FLASH_PROGRAM", len(payload)) + payload, timeout=120000)
        except Exception as exc:
            raise RuntimeError("USB transfer failed") from exc
        finally:
            link.close()
        emit("Transfer sent. Programming and restarting; keep the printer connected.")
        destination = firmware_name(target)
        result = self._wait_reenumerate(lambda i: i["firmware"] == destination and i["status"] == IDLE_STATUS, 300, 1)
        if not result:
            raise RuntimeError("Result unknown after 300 seconds. Manual inspection required.")
        if result["serial"] != printer["serial"]:
            raise RuntimeError("Unexpected serial number after restart")
        if restoring_or_vg and result["cwd"] != original_cwd:
            raise RuntimeError("CWD identity changed after transfer")
        emit(f"Firmware {destination} and serial number confirmed.")
