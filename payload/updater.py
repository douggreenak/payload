"""Check GitHub for a newer Payload, and install it once the user agrees.

This is the only code in Payload that uses the network. It never runs during
a copy, only talks to this project's public releases, and sends nothing about
the user: a plain GET with a generic User-Agent. A download is checked against
the release's SHA256SUMS.txt before anything is installed.
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from payload import __version__

REPO = "douggreenak/payload"
API = os.environ.get("PAYLOAD_UPDATE_API", f"https://api.github.com/repos/{REPO}/releases/latest")
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
TIMEOUT = 15


class UpdateError(Exception):
    pass


def disabled():
    """Tests and offline setups can switch the network off completely."""
    return os.environ.get("PAYLOAD_UPDATES", "").lower() in ("off", "0", "no")


def version_tuple(text):
    return tuple(int(n) for n in re.findall(r"\d+", str(text).split("-")[0])[:4])


def newer(latest, current=__version__):
    return version_tuple(latest) > version_tuple(current)


def asset_name(names):
    """The installer for this computer, among a release's file names."""
    if sys.platform == "win32":
        want = r"-windows-setup\.exe"
    elif sys.platform == "darwin":
        want = r"-macos-apple-silicon\.dmg" if platform.machine() == "arm64" else r"-macos-intel\.dmg"
    else:
        want = r"_all\.deb"
    return next((n for n in names if re.search(want + "$", n)), None)


def _get(url, limit=None):
    request = urllib.request.Request(url, headers={"User-Agent": "Payload-update-check"})
    return urllib.request.urlopen(request, timeout=TIMEOUT)


def check():
    """Return {"version", "notes", "asset", "url", "sums"} if a newer release exists, else None."""
    try:
        with _get(API) as reply:
            release = json.load(reply)
        tag = str(release["tag_name"])
        assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
    except Exception as e:  # offline, rate limited, bad reply: never worth bothering the user
        raise UpdateError(f"Could not check for updates: {e}")
    if release.get("draft") or release.get("prerelease") or not newer(tag):
        return None
    name = asset_name(assets)
    if not name or "SHA256SUMS.txt" not in assets:
        return None  # nothing built for this computer yet
    for url in (assets[name], assets["SHA256SUMS.txt"]):
        if not url.startswith(DOWNLOADS) and not os.environ.get("PAYLOAD_UPDATE_API"):
            raise UpdateError("The update is not hosted where Payload expects it.")
    return {"version": tag.lstrip("v"), "notes": str(release.get("body") or "").strip(),
            "asset": name, "url": assets[name], "sums": assets["SHA256SUMS.txt"]}


def download(found, folder, progress=lambda done, total: None):
    """Fetch the installer into folder and verify it. Returns its path."""
    with _get(found["sums"]) as reply:
        sums = reply.read().decode("utf-8", "replace")
    expected = next((m[1].lower() for line in sums.splitlines()
                     if (m := re.match(r"([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line))
                     and m[2] == found["asset"]), None)
    if not expected:
        raise UpdateError("The release has no checksum for this download.")
    path = Path(folder) / found["asset"]
    digest = hashlib.sha256()
    with _get(found["url"]) as reply, open(path, "wb") as out:
        total = int(reply.headers.get("Content-Length") or 0)
        done = 0
        while chunk := reply.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            progress(done, total)
    if digest.hexdigest() != expected:
        path.unlink(missing_ok=True)
        raise UpdateError("The download did not match its checksum, so it was thrown away.")
    return path


# ---------------------------------------------------------------- installing

def _run(*command):
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        raise UpdateError((done.stderr or done.stdout or "the installer failed").strip()[-300:])
    return done.stdout


def _detached(*command):
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(command, **kwargs)


def _mac_app():
    for parent in Path(sys.executable).resolve().parents:
        if parent.suffix == ".app":
            return parent
    raise UpdateError("This copy of Payload was not installed as an app, so it can't update itself.")


def _windows_exe():
    exe = Path(sys.executable).resolve().parent.parent / "Payload.exe"
    if not exe.is_file():
        raise UpdateError("This copy of Payload was not installed with the setup program, "
                          "so it can't update itself.")
    return exe


def quoted(path):
    return str(path).replace("'", "''")


def prepare(path, folder):
    """Do everything that can fail while the app is still open.

    Returns a function(app_pid) that finishes the job after the app has quit.
    """
    path = Path(path)
    if sys.platform == "darwin":
        return _prepare_mac(path, folder)
    if sys.platform == "win32":
        exe = _windows_exe()
        return lambda pid: _detached(
            "powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
            f"Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue; "
            f"Start-Process -FilePath '{quoted(path)}' -ArgumentList '/SILENT','/NORESTART',"
            f"'/SUPPRESSMSGBOXES' -Wait; Start-Process -FilePath '{quoted(exe)}'")
    if not shutil.which("pkexec"):
        raise UpdateError("Cannot ask for permission to install (pkexec is missing). "
                          f"Install {path} by hand.")
    _run("pkexec", "apt-get", "install", "-y", "--allow-downgrades", str(path))
    launcher = shutil.which("payload") or "payload"
    return lambda pid: _detached(
        "sh", "-c", 'while kill -0 "$1" 2>/dev/null; do sleep 0.3; done; exec "$2"',
        "sh", str(pid), launcher)


def _prepare_mac(path, folder):
    app = _mac_app()
    mount = Path(folder) / "volume"
    mount.mkdir()
    _run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(path))
    staged = app.with_name(".Payload-update.app")
    try:
        new = next(mount.glob("*.app"), None)
        if not new:
            raise UpdateError("The download does not contain the app.")
        shutil.rmtree(staged, ignore_errors=True)
        try:
            _run("ditto", str(new), str(staged))
        except UpdateError as e:
            raise UpdateError(f"Could not write next to {app.name} ({e}). "
                              "Is Payload installed somewhere only an administrator can change?")
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", str(mount)], capture_output=True)
    old = app.with_name(".Payload-old.app")
    script = ('while kill -0 "$1" 2>/dev/null; do sleep 0.3; done; '
              'rm -rf "$4"; mv "$2" "$4" && mv "$3" "$2" && rm -rf "$4"; open "$2"')
    return lambda pid: _detached("sh", "-c", script, "sh", str(pid), str(app), str(staged), str(old))


def work_folder():
    return Path(tempfile.mkdtemp(prefix="payload-update-"))
