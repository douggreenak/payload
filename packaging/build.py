"""Build the installer for the current OS into dist/.

    python packaging/build.py

Linux needs dpkg-deb. macOS needs the Swift toolchain and PyInstaller. Windows
needs the .NET 8 SDK, Inno Setup 6 and PyInstaller.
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
APP_ID = "io.github.douggreenak.payload"


def run(*command):
    print(">", *command, flush=True)
    subprocess.run(command, check=True, cwd=ROOT)


def windows():
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "packaging/engine.spec")
    target = DIST / "Payload"
    shutil.rmtree(target, ignore_errors=True)
    run("dotnet", "publish", "windows/Payload.csproj", "-c", "Release", "-p:Platform=x64", f"-p:Version={__version__}",
        "-o", str(target))
    shutil.copytree(DIST / "engine", target / "engine")
    # Ship the C++ runtime beside the app so a fresh, offline PC can run it.
    system32 = Path(os.environ["SystemRoot"]) / "System32"
    for name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        if (system32 / name).is_file():
            shutil.copy(system32 / name, target / name)
    iscc = shutil.which("iscc") or next(
        str(p) for p in (Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6/ISCC.exe",
                         Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6/ISCC.exe")
        if p.is_file())
    run(iscc, f"/DVersion={__version__}", "packaging\\windows.iss")


def macos():
    run("sh", "mac/build.sh")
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
    library = stage / "usr/lib/payload"
    (library / "payload").mkdir(parents=True)
    for source in (ROOT / "payload").glob("*.py"):
        shutil.copy(source, library / "payload")
    files = {
        "DEBIAN/control": f"""Package: payload
Version: {__version__}
Section: video
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.4)
Maintainer: Doug Green <douggreenak@users.noreply.github.com>
Description: Offload drone and camera SD cards to an external drive
 Copies footage into numbered folders, verifies it, then clears the card.
""",
        "usr/bin/payload": "#!/bin/sh\nexec /usr/bin/python3 -B /usr/lib/payload/app.py \"$@\"\n",
        "usr/lib/payload/app.py": "from payload.gtk_app import main\n\nmain()\n",
        "usr/lib/payload/engine.py": "from payload.engine import main\n\nmain()\n",
        "usr/lib/payload/payload-engine":
            "#!/bin/sh\nexec /usr/bin/python3 -B /usr/lib/payload/engine.py \"$@\"\n",
        f"usr/share/applications/{APP_ID}.desktop": f"""[Desktop Entry]
Type=Application
Name=Payload
Comment=Offload drone and camera footage
Exec=payload
Icon={APP_ID}
Categories=AudioVideo;Video;
Terminal=false
StartupNotify=true
""",
    }
    for name, text in files.items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for name in ("usr/bin/payload", "usr/lib/payload/payload-engine"):
        (stage / name).chmod(0o755)
    for folder, source in (("512x512", "icon-512.png"), ("scalable", "icon.svg")):
        icon = stage / f"usr/share/icons/hicolor/{folder}/apps/{APP_ID}{Path(source).suffix}"
        icon.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "assets" / source, icon)
    for path in [stage, *stage.rglob("*")]:  # do not inherit a group-writable umask
        path.chmod(0o755 if path.is_dir() or os.access(path, os.X_OK) else 0o644)
    DIST.mkdir(exist_ok=True)
    run("dpkg-deb", "--root-owner-group", "--build", str(stage),
        str(DIST / f"payload_{__version__}_all.deb"))


{"win32": windows, "darwin": macos}.get(sys.platform, linux)()
