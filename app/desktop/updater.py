"""GitHub release discovery, bounded downloads and verified installer handoff."""
import hashlib
import json
import platform
import shlex
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from app.core.paths import DATA_ROOT, VERSION

REPOSITORY = "gabb96/printer-studio"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_INSTALLER = 512 * 1024 * 1024


def installer_name(version):
    return f"PrinterStudio-{version}-macos-{platform.machine()}.zip"


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r"v?\d+\.\d+\.\d+", value):
        raise ValueError("Invalid release version")
    return tuple(map(int, value.lstrip("v").split(".")))


def read_json(url):
    request = Request(url, headers={"User-Agent": f"PrinterStudio/{VERSION}", "Accept": "application/json"})
    with urlopen(request, timeout=8) as response:
        body = response.read(1024 * 1024 + 1)
    if len(body) > 1024 * 1024:
        raise ValueError("Release metadata is too large")
    return json.loads(body)


def release_asset(release, name):
    tag = release["tag_name"]
    expected = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
    assets = [a for a in release.get("assets", []) if a.get("name") == name]
    if len(assets) != 1 or assets[0].get("browser_download_url") != expected:
        raise ValueError("Missing or invalid release asset: " + name)
    return assets[0]


def validate_manifest(release, manifest):
    version = release["tag_name"].lstrip("v")
    version_tuple(version)
    name = installer_name(version)
    if manifest.get("version") != version or manifest.get("filename") != name:
        raise ValueError("Release manifest does not match its tag")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", str(manifest.get("sha256", ""))):
        raise ValueError("Missing installer checksum")
    size = manifest.get("size")
    if type(size) is not int or not 0 < size <= MAX_INSTALLER:
        raise ValueError("Invalid installer size")
    asset = release_asset(release, name)
    if asset.get("size") != size:
        raise ValueError("Installer size differs from the manifest")
    return dict(version=version, filename=name, size=size, sha256=manifest["sha256"].lower(),
                url=asset["browser_download_url"])


def latest(current=VERSION):
    try:
        release = read_json(API_URL)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    if release.get("draft") or release.get("prerelease"):
        return None
    if version_tuple(release.get("tag_name")) <= version_tuple(current):
        return None
    manifest_asset = release_asset(release, "update-manifest.json")
    return validate_manifest(release, read_json(manifest_asset["browser_download_url"]))


def download(update, folder, progress, cancelled=lambda: False):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / update["filename"]
    partial = destination.with_suffix(".part")
    received = 0
    digest = hashlib.sha256()
    started = time.monotonic()
    try:
        request = Request(update["url"], headers={"User-Agent": f"PrinterStudio/{VERSION}"})
        with urlopen(request, timeout=15) as response, partial.open("wb") as output:
            while True:
                if cancelled() or time.monotonic() - started > 300:
                    raise RuntimeError("Download cancelled or timed out")
                block = response.read(128 * 1024)
                if not block:
                    break
                received += len(block)
                if received > update["size"]:
                    raise ValueError("Downloaded installer exceeds the expected size")
                output.write(block)
                digest.update(block)
                progress(received, update["size"])
        if received != update["size"] or digest.hexdigest() != update["sha256"]:
            raise ValueError("Installer integrity check failed")
        partial.replace(destination)
        return destination
    finally:
        partial.unlink(missing_ok=True)


def launch_installer(installer, update, test_report=None):
    """Swap the .app bundle from a verified zip once this process has exited."""
    installer = Path(installer).resolve()
    if hashlib.sha256(installer.read_bytes()).hexdigest() != update["sha256"]:
        raise ValueError("Installer checksum changed before installation")
    app = Path(sys.executable).resolve().parents[2]  # Printer Studio.app/Contents/MacOS/<exe>
    if app.suffix != ".app":
        raise RuntimeError("Not running from an application bundle")
    folder = installer.parent
    stage = folder / "staged"
    result = folder / "handoff-result.json"
    relaunch = "/usr/bin/open -n " + shlex.quote(str(app))
    if test_report:
        relaunch += " --args --self-test " + shlex.quote(str(Path(test_report).resolve()))
    script = folder / "install-update.sh"
    q = shlex.quote
    script.write_text(f"""#!/bin/bash
set -u
fail() {{ printf '{{"status":"failed","error":"%s"}}' "$1" > {q(str(result))}
  /usr/bin/osascript -e 'display alert "Printer Studio" message "Update installation failed. Your printer firmware was not changed."' >/dev/null 2>&1
  exit 1; }}
while kill -0 {os.getpid()} 2>/dev/null; do sleep 0.5; done
[ "$(/usr/bin/shasum -a 256 {q(str(installer))} | cut -d' ' -f1)" = {q(update['sha256'])} ] || fail "Installer checksum mismatch"
rm -rf {q(str(stage))}; mkdir -p {q(str(stage))}
/usr/bin/ditto -x -k {q(str(installer))} {q(str(stage))} || fail "Unable to unpack update"
new={q(str(stage))}/"Printer Studio.app"
[ -d "$new" ] || fail "Update does not contain the application"
backup={q(str(app))}.previous
rm -rf "$backup"
mv {q(str(app))} "$backup" || fail "Unable to replace the application"
if ! mv "$new" {q(str(app))}; then mv "$backup" {q(str(app))}; fail "Unable to install the application"; fi
rm -rf "$backup"
printf '{{"status":"installed","version":"%s"}}' {q(update['version'])} > {q(str(result))}
{relaunch}
""", encoding="utf-8")
    script.chmod(0o755)
    with (folder / "helper.log").open("ab") as output:
        subprocess.Popen(["/bin/bash", str(script)], cwd=str(folder), stdin=subprocess.DEVNULL,
                         stdout=output, stderr=output, start_new_session=True)
