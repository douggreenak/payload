"""Build the installer for the current OS into dist/. Needs PyInstaller.

    pip install pyinstaller && python packaging/build.py
"""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from payload import __version__  # noqa: E402

DIST = ROOT / "dist"


def run(*command):
    print(">", *command, flush=True)
    subprocess.run(command, check=True, cwd=ROOT)


def windows():
    iscc = shutil.which("iscc") or next(
        str(p) for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
        for p in [Path(os.environ.get(base, "")) / ("Programs" if base == "LOCALAPPDATA" else "")
                  / "Inno Setup 6" / "ISCC.exe"] if p.is_file())
    run(iscc, f"/DVersion={__version__}", "packaging\\windows.iss")


def macos():
    arch = "intel" if platform.machine() == "x86_64" else "apple-silicon"
    stage = ROOT / "build" / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    run("ditto", "dist/Payload.app", str(stage / "Payload.app"))
    os.symlink("/Applications", stage / "Applications")
    run("hdiutil", "create", "-volname", "Payload", "-srcfolder", str(stage), "-ov",
        "-format", "UDZO", str(DIST / f"Payload-{__version__}-macos-{arch}.dmg"))


def linux():
    stage = ROOT / "build" / "deb"
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(DIST / "Payload", stage / "opt/payload", symlinks=True)
    files = {
        "DEBIAN/control": f"""Package: payload
Version: {__version__}
Section: video
Priority: optional
Architecture: amd64
Depends: libc6, xdg-utils
Maintainer: Doug Green <douggreenak@users.noreply.github.com>
Description: Offload drone and camera SD cards to an external drive
 Copies footage into numbered folders, verifies it, then clears the card.
""",
        "usr/share/applications/payload.desktop": """[Desktop Entry]
Type=Application
Name=Payload
Comment=Offload drone and camera footage
Exec=/opt/payload/Payload
Icon=payload
Categories=AudioVideo;Video;
Terminal=false
""",
    }
    for name, text in files.items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    icon = stage / "usr/share/icons/hicolor/512x512/apps/payload.png"
    icon.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "assets/icon-512.png", icon)
    run("dpkg-deb", "--root-owner-group", "--build", str(stage),
        str(DIST / f"payload_{__version__}_amd64.deb"))


run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "packaging/payload.spec")
{"win32": windows, "darwin": macos}.get(sys.platform, linux)()
