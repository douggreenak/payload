"""Click through the installed Windows app on virtual disks, with the network blocked.

    python tests\\ui_windows.py "C:\\Program Files\\Payload" OUTPUT_DIR [SAMPLES_DIR]

Needs administrator rights (virtual disks and firewall rules) and a desktop session.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from e2e import check, check_mixed, mixed_card, sample_pool, sha
from volumes import Volume

app, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
pool = sample_pool(sys.argv[3] if len(sys.argv) > 3 else None)
out.mkdir(parents=True, exist_ok=True)
BLOCKED = [app / "Payload.exe", app / "engine" / "payload-engine.exe"]


def firewall(*arguments):
    subprocess.run(["netsh", "advfirewall", "firewall", *arguments], capture_output=True)


with tempfile.TemporaryDirectory() as work:
    volumes, process = [], None
    try:
        for program in BLOCKED:
            for direction in ("in", "out"):
                firewall("add", "rule", "name=PayloadOfflineTest", f"dir={direction}",
                         "action=block", f"program={program}")
        for label, size in (("DJI_CARD", 500), ("FIELD_SSD", 900)):
            volumes.append(Volume(label, size, work))
        card, drive = volumes
        hashes = mixed_card(card.path, drive.path, pool)
        config = Path(work) / "config.json"
        config.write_text(json.dumps({"destination": str(drive.path), "delete_after": True,
                                      "devices": [{"name": "DJI Mini 2", "next": 13},
                                                  {"name": "RC Plane", "next": 4},
                                                  {"name": "FPV Drone", "next": 7},
                                                  {"name": "Canon", "next": 2}]}))
        process = subprocess.Popen([str(app / "Payload.exe")],
                                   env={**os.environ, "PAYLOAD_CONFIG": str(config),
                                        "PAYLOAD_UPDATES": "off",
                                        "PAYLOAD_UITEST_LEARN": str(drive.path)})
        done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                               str(Path(__file__).with_name("ui_windows.ps1")),
                               "-AppId", str(process.pid), "-Out", str(out)],
                              capture_output=True, text=True, timeout=300)
        print(done.stdout, done.stderr)
        check(done.returncode == 0, "clicked through the whole app")
        check("network connections: 0" in done.stdout, "no network connections")
        check(process.wait(timeout=30) == 0, "closing the window quit the app")
        check_mixed(drive.path, hashes)
        check(not [p for p in (card.path / "DCIM").rglob("*") if p.is_file()], "card is empty")
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait()
        for volume in volumes:
            volume.destroy()
        firewall("delete", "rule", "name=PayloadOfflineTest")
