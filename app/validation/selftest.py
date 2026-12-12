"""Packaged-app smoke test. Always simulated, with isolated temporary logs."""
import json
from pathlib import Path
import tempfile
import threading


def run(report):
    """Headless packaged-app check for macOS: bundle, catalog, libusb and the local UI server."""
    import sys
    from urllib.request import urlopen
    from app.firmware.catalog import catalog
    from app.printer.transports import DemoDevice, MacDevice
    from app.printer.service import PrinterService
    from app.web.server import make_server
    from app.core.paths import VERSION
    result = {"version": VERSION, "usb_access": False}
    if getattr(sys, "frozen", False):
        from app.validation.bundle import verify_bundle
        result["bundle"] = verify_bundle(Path(sys.executable).parents[1] / "Resources")
    shipped = result.get("bundle", {}).get("firmware_included", not getattr(sys, "frozen", False))
    stock = [item for item in catalog() if item["version"][0].isdigit()]  # DI/VG images are private and optional
    if shipped and any(item["available"] for item in stock):
        assert all(item["available"] for item in stock), "Payload verification failed"
    result["libusb"] = MacDevice._backend() is not None
    assert result["libusb"], "libusb is not available"
    with tempfile.TemporaryDirectory() as folder:
        service = PrinterService(DemoDevice(), Path(folder))
        server = make_server(service, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/", timeout=5) as page:
                result["ui_status"] = page.status
        finally:
            server.shutdown()
            server.server_close()
    result["stage"] = "complete"
    report = Path(report).resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, indent=2), encoding="utf-8")
