"""Drive the installed Mac app on virtual disks, with its network access denied.

    python3 tests/ui_mac.py /Applications/Payload.app OUTPUT_DIR [SAMPLES_DIR]
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from e2e import check, check_mixed, mixed_card, sample_pool, sha
from volumes import Volume

app, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
pool = sample_pool(sys.argv[3] if len(sys.argv) > 3 else None)
out.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as work:
    volumes = []
    try:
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
        env = {**os.environ, "PAYLOAD_CONFIG": str(config), "PAYLOAD_UITEST": str(out),
               "PAYLOAD_UPDATES": "off", "PAYLOAD_UITEST_LEARN": str(drive.path),
               "PAYLOAD_UITEST_DEVICE": ""}  # "": let Payload recognise each file
        # The sandbox profile is inherited by the engine the app starts.
        subprocess.run(["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
                        str(app / "Contents/MacOS/Payload")], env=env, check=True, timeout=480)
        report = json.loads((out / "result.json").read_text())
        print(report)
        check(report["ok"], "the app offloaded the card with networking denied")
        check(report.get("learn_error") == "" and report.get("learned", "").startswith("Learned"),
              "learned the devices from the drive")
        check("cannot be undone" in report.get("question", ""), "asked before deleting anything")
        check_mixed(drive.path, hashes)
        check(not [p for p in (card.path / "DCIM").rglob("*") if p.is_file()], "card is empty")
    finally:
        for volume in volumes:
            volume.destroy()
