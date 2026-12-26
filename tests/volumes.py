"""Throwaway virtual disks that stand in for an SD card and an external drive.

macOS uses disk images, Windows uses VHDs (needs administrator), Linux uses loop
mounts (needs passwordless sudo). Nothing here touches a real disk.
"""

import os
import string
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _run(*command, **kw):
    done = subprocess.run(command, capture_output=True, text=True, **kw)
    if done.returncode:
        raise RuntimeError(f"{command[0]} failed: {done.stdout}{done.stderr}")
    return done.stdout


class Volume:
    def __init__(self, label, megabytes, workdir):
        self.label = label
        workdir = Path(workdir).resolve()  # DiskPart trips over 8.3 short names
        if sys.platform == "darwin":
            self.image = workdir / f"{label}.dmg"
            for attempt in range(5):
                try:
                    _run("hdiutil", "create", "-size", f"{megabytes}m", "-fs", "ExFAT", "-ov",
                         "-volname", label, str(self.image))
                    break
                except RuntimeError as e:  # macOS is sometimes still busy with the last image
                    if "Resource busy" not in str(e) or attempt == 4:
                        raise
                    time.sleep(3)
            self.path = Path("/Volumes") / label
        elif sys.platform == "win32":
            self.image = workdir / f"{label}.vhdx"
            used = os.listdrives() if hasattr(os, "listdrives") else []
            letter = next(c for c in reversed(string.ascii_uppercase)
                          if f"{c}:\\" not in used and not os.path.exists(f"{c}:\\"))
            self.path = Path(f"{letter}:\\")
            self._diskpart(f'create vdisk file="{self.image}" maximum={megabytes} type=expandable',
                           "attach vdisk", "create partition primary",
                           f"format fs=exfat quick label={label}", f"assign letter={letter}")
            return
        else:
            self.image = workdir / f"{label}.img"
            with open(self.image, "wb") as f:
                f.truncate(megabytes * 1024 * 1024)
            _run("/sbin/mkfs.vfat", "-F", "32", "-n", label[:11], str(self.image))
            self.path = Path(f"/mnt/{label}-{os.getpid()}")
            _run("sudo", "-n", "mkdir", "-p", str(self.path))
        self.attach()

    def _diskpart(self, *lines):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as script:
            script.write("\n".join(lines) + "\n")
        try:
            _run("diskpart", "/s", script.name)
        finally:
            os.unlink(script.name)

    def attach(self):
        if sys.platform == "darwin":
            _run("hdiutil", "attach", str(self.image))
        elif sys.platform == "win32":
            self._diskpart(f'select vdisk file="{self.image}"', "attach vdisk")
            if not self._appears():
                self._diskpart(f'select vdisk file="{self.image}"', "select partition 1",
                               f"assign letter={self.path.drive[0]}")
                if not self._appears():
                    raise RuntimeError(f"{self.path} did not come back")
        else:
            _run("sudo", "-n", "mount", "-o", f"loop,uid={os.getuid()},gid={os.getgid()}",
                 str(self.image), str(self.path))

    def _appears(self):
        for _ in range(100):
            if self.path.exists():
                return True
            time.sleep(0.1)
        return False

    def detach(self):
        if sys.platform == "darwin":
            _run("hdiutil", "detach", str(self.path))
        elif sys.platform == "win32":
            self._diskpart(f'select vdisk file="{self.image}"', "detach vdisk")
        else:
            _run("sudo", "-n", "umount", str(self.path))

    def remount(self):
        """Unplug and replug, so what is read next really came from the disk."""
        self.detach()
        self.attach()

    def destroy(self):
        self.detach()
        self.image.unlink()
        if sys.platform.startswith("linux"):
            _run("sudo", "-n", "rmdir", str(self.path))
