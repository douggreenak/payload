"""Click through the installed GTK app on virtual disks. Run inside a display
with no network, for example:

    sudo unshare -n sudo -u $USER xvfb-run -a dbus-run-session -- python3 tests/ui_linux.py
"""

import json
import os
import sys
import tempfile
from pathlib import Path

from e2e import check, fill, sample_pool, sha
from volumes import Volume

installed = Path("/usr/lib/payload")
if "PAYLOAD_TEST_SOURCE" in os.environ or not installed.is_dir():
    installed = Path(__file__).parent.parent  # test this checkout, not the installed app
sys.path.insert(0, str(installed))
pool = sample_pool(sys.argv[1] if len(sys.argv) > 1 else None)

with tempfile.TemporaryDirectory() as work:
    volumes = []
    try:
        for label, size in (("DJI_CARD", 500), ("FIELD_SSD", 900)):
            volumes.append(Volume(label, size, work))
        card, drive = volumes
        hashes = fill(card.path, ["DCIM/100MEDIA/DJI_0001.DNG", "DCIM/100MEDIA/DJI_0002.MP4"], pool)
        config = Path(work) / "config.json"
        config.write_text(json.dumps({"destination": str(drive.path), "delete_after": True,
                                      "devices": [{"name": "DJI Mini 2", "next": 13}]}))
        os.environ["PAYLOAD_CONFIG"] = str(config)
        os.environ["PAYLOAD_UPDATES"] = "off"

        from gi.repository import Gio, GLib
        from payload import gtk_app

        app = gtk_app.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)
        seen = {}

        def steps():
            window = app.window
            if "device" not in seen:
                if window.config and window.card.path == str(card.path):
                    window.device_box.get_first_child().get_next_sibling().get_child().set_active(True)
                    seen["device"] = True
            elif "started" not in seen:
                if window.go.get_sensitive():
                    seen["summary"] = window.summary.get_text()
                    window.go.emit("clicked")  # the card is set to be cleared: it has to ask first
                    seen["asked"] = window.confirm_dialog.get_heading()
                    seen["untouched"] = not window.running and len(list((drive.path).iterdir())) == 0
                    window.confirm_dialog.emit("response", "delete")
                    window.confirm_dialog.force_close()
                    seen["started"] = True
            elif not window.running and window.message.get_text():
                seen["message"] = window.message.get_text()
                app.quit()
                return False
            return True

        app.connect("activate", lambda _: GLib.timeout_add(200, steps))
        GLib.timeout_add_seconds(120, app.quit)
        app.run([])
        print(seen)
        check("Delete" in seen.get("asked", "") and seen["untouched"], "asked before deleting anything")
        check(seen.get("message", "").startswith("Done."), "the app offloaded the card")
        folder = drive.path / "DJI Mini 2 13"
        check({p.name: sha(p) for p in folder.iterdir() if p.name in hashes} == hashes,
              "files on the drive are identical")
        check(not [p for p in (card.path / "DCIM").rglob("*") if p.is_file()], "card is empty")
    finally:
        for volume in volumes:
            volume.destroy()
