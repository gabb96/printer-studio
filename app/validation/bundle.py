"""Offline integrity check of the complete standalone distribution."""
import hashlib
import json
from pathlib import Path

from app.core.paths import VERSION
from app.firmware.catalog import VERSIONS, HASHES
from app.firmware.di_support import FILENAME as DI_FILENAME, SHA256 as DI_SHA256
from app.firmware.vg_rx1hs import FILENAME as VG_FILENAME, SHA256 as VG_SHA256


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_macos_bundle(folder):
    """folder = Printer Studio.app/Contents/Resources, holding bundle-manifest.json."""
    folder = Path(folder).resolve()
    manifest = json.loads((folder / "bundle-manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != VERSION:
        raise ValueError("Bundle version mismatch")
    entries = manifest["files"]
    with_firmware = manifest.get("firmware_included", True)
    if not any(k.startswith("native/libusb-1") and k.endswith(".dylib") for k in entries):
        raise ValueError("Missing required bundle entries: native/libusb")
    required = {"web/index.html", "web/splash.html"}
    if with_firmware:
        # The public stock images are mandatory; the DI and VG images are private and optional.
        required |= {f"firmware/{v}.bin" for v in VERSIONS}
    if not required.issubset(entries):
        raise ValueError("Missing required bundle entries: " + ", ".join(sorted(required - entries.keys())))
    for relative, expected in entries.items():
        # PyInstaller links data directories into Contents/Frameworks; the manifest path itself must stay inside.
        path = folder / relative
        if ".." in Path(relative).parts or Path(relative).is_absolute() or not path.is_file():
            raise ValueError("Missing or invalid bundle path: " + relative)
        if path.stat().st_size != expected["size"] or file_hash(path) != expected["sha256"]:
            raise ValueError("Bundle integrity mismatch: " + relative)
    if with_firmware:
        for version, digest in zip(VERSIONS, HASHES):
            if file_hash(folder / f"firmware/{version}.bin") != digest.lower():
                raise ValueError("Unrecognized firmware image: " + version)
        for name, digest in ((DI_FILENAME, DI_SHA256), (VG_FILENAME, VG_SHA256)):
            if f"firmware/{name}" in entries and file_hash(folder / f"firmware/{name}") != digest.lower():
                raise ValueError("Unrecognized firmware image: " + name)
    return dict(status="passed", version=VERSION, files_verified=len(entries),
                firmware_included=with_firmware, usb_access=False)


verify_bundle = verify_macos_bundle
