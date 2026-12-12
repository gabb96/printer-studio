"""GitHub release discovery, bounded downloads and verified installer handoff."""
import hashlib
import ctypes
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

MACOS = sys.platform == "darwin"
# Windows builds track the original project; the macOS port is released from this fork.
REPOSITORY = "gabb96/printer-studio" if MACOS else "guillaumevd/printer-studio"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_INSTALLER = 512 * 1024 * 1024


def installer_name(version):
    if MACOS:
        return f"PrinterStudio-{version}-macos-{platform.machine()}.zip"
    return f"PrinterStudio-Setup-{version}-x64.exe"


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


def ps_literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def launch_installer(installer, update, test_report=None):
    """A detached helper waits for this process before replacing application files."""
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Install updates from the standalone application")
    if MACOS:
        return launch_macos_installer(installer, update, test_report)
    executable = Path(sys.executable).resolve()
    installer = Path(installer).resolve()
    if hashlib.sha256(installer.read_bytes()).hexdigest() != update["sha256"]:
        raise ValueError("Installer checksum changed before installation")
    folder = installer.parent
    script = folder / "install-update.ps1"
    log = folder / "installer.log"
    result = folder / "handoff-result.json"
    # Values are PowerShell single-quoted literals; remote metadata never becomes code.
    restart_args = (" -ArgumentList @('--self-test', " + ps_literal('"' + str(Path(test_report).resolve()) + '"') + ")") if test_report else ""
    script.write_text(f"""$ErrorActionPreference = 'Stop'
$resultPath = {ps_literal(result)}
try {{
    $parent = Get-Process -Id {os.getpid()} -ErrorAction SilentlyContinue
    if ($parent) {{ Wait-Process -Id {os.getpid()} -Timeout 180 }}
    $installer = {ps_literal(installer)}
    $stream = [System.IO.File]::OpenRead($installer)
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {{ $actualHash = [System.BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }}
    finally {{ $stream.Dispose(); $hasher.Dispose() }}
    if ($actualHash -ne {ps_literal(update['sha256'])}) {{ throw 'Installer checksum mismatch' }}
    $setupArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', {ps_literal('/DIR="' + str(executable.parent) + '"')}, {ps_literal('/LOG="' + str(log) + '"')})
    $setup = Start-Process -FilePath $installer -ArgumentList $setupArgs -WindowStyle Hidden -Wait -PassThru
    if ($setup.ExitCode -ne 0) {{ throw ('Installer returned ' + $setup.ExitCode) }}
    @{{status='installed';version={ps_literal(update['version'])}}} | ConvertTo-Json | Set-Content -LiteralPath $resultPath
    Start-Process -FilePath {ps_literal(executable)}{restart_args} -WorkingDirectory {ps_literal(executable.parent)} -WindowStyle Hidden
}} catch {{
    @{{status='failed';error=$_.Exception.Message}} | ConvertTo-Json | Set-Content -LiteralPath $resultPath
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show('Update installation failed. Your printer firmware was not changed. See ' + $resultPath, 'Printer Studio') | Out-Null
    exit 1
}}
""", encoding="utf-8-sig")
    powershell = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    environment = os.environ.copy()
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    environment["PSModulePath"] = str(powershell.parent / "Modules")
    # External Windows tools must not inherit the frozen app's DLL search path.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    previous = ctypes.create_unicode_buffer(32768)
    kernel32.GetDllDirectoryW(len(previous), previous)
    if not kernel32.SetDllDirectoryW(None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        with (folder / "helper.log").open("ab") as output:
            subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                             creationflags=subprocess.CREATE_NO_WINDOW,
                             cwd=str(folder), env=environment,
                             stdin=subprocess.DEVNULL, stdout=output, stderr=output)
    finally:
        kernel32.SetDllDirectoryW(previous.value or None)


def launch_macos_installer(installer, update, test_report=None):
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
