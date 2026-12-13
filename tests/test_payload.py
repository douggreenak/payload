import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from payload import core, engine


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.card, self.drive = root / "card", root / "drive"
        self.card.mkdir()
        self.drive.mkdir()
        self.device = {"name": "DJI Drone", "next": 1}
        # Both temp folders are on one disk, unlike a real card and drive.
        for p in (mock.patch.object(core, "same_volume", return_value=False),
                  mock.patch.object(core, "on_system_drive", return_value=False),
                  mock.patch.dict(os.environ, {"PAYLOAD_CONFIG": str(root / "config.json")})):
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel, data=b"footage"):
        path = self.card / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def run_offload(self, **kw):
        return core.offload(self.card, self.drive, self.device, **kw)


class OffloadTests(Base):
    def test_copies_verifies_and_clears_card(self):
        video = self.put("DCIM/100MEDIA/DJI_0001.MP4", os.urandom(100_000))
        data = video.read_bytes()
        self.put("DCIM/100MEDIA/DJI_0001.SRT")
        notes = self.put("notes.txt")
        result = self.run_offload()
        folder = self.drive / "DJI Drone 1"
        self.assertEqual((folder / "DJI_0001.MP4").read_bytes(), data)
        self.assertTrue((folder / "DJI_0001.SRT").exists())
        self.assertTrue((folder / core.MANIFEST).exists())
        self.assertEqual(result["deleted"], 2)
        self.assertFalse(video.exists())
        self.assertTrue(notes.exists())

    def test_numbering(self):
        (self.drive / "DJI Drone 12").mkdir()
        (self.drive / "DJI Drone 13 (INCOMPLETE)").mkdir()
        self.put("DCIM/a.mp4")
        self.assertEqual(self.run_offload()["number"], 14)
        self.put("DCIM/a.mp4")
        self.assertEqual(self.run_offload()["number"], 15)
        self.device["next"] = 40
        self.put("DCIM/a.mp4")
        self.assertEqual(self.run_offload()["number"], 40)

    def test_duplicate_names_keep_folders(self):
        self.put("DCIM/100CANON/IMG_0001.JPG", b"one")
        self.put("DCIM/101CANON/IMG_0001.JPG", b"two")
        self.run_offload()
        folder = self.drive / "DJI Drone 1"
        self.assertEqual((folder / "DCIM/100CANON/IMG_0001.JPG").read_bytes(), b"one")
        self.assertEqual((folder / "DCIM/101CANON/IMG_0001.JPG").read_bytes(), b"two")

    def test_failed_verification_deletes_nothing(self):
        a, b = self.put("DCIM/a.mp4"), self.put("DCIM/b.mp4")
        with mock.patch.object(core, "_hash", return_value="wrong"):
            with self.assertRaises(core.PayloadError):
                self.run_offload()
        self.assertTrue(a.exists() and b.exists())
        self.assertFalse((self.drive / "DJI Drone 1").exists())

    def test_cancel_and_io_error_delete_nothing(self):
        video = self.put("DCIM/a.mp4")
        with self.assertRaises(core.Cancelled):
            self.run_offload(cancelled=lambda: True)
        with mock.patch.object(core.os, "fsync", side_effect=OSError("drive gone")):
            with self.assertRaises(OSError):
                self.run_offload()
        self.assertTrue(video.exists())

    def test_keep_on_card(self):
        video = self.put("DCIM/a.mp4")
        self.assertEqual(self.run_offload(delete_after=False)["deleted"], 0)
        self.assertTrue(video.exists())

    def test_file_changed_during_copy_stays_on_card(self):
        video = self.put("DCIM/a.mp4")

        def progress(phase, *_):
            if phase == "Verifying":
                video.write_bytes(b"something newer")
        result = self.run_offload(progress=progress)
        self.assertTrue(video.exists())
        self.assertEqual(len(result["problems"]), 1)

    def test_rejects_bad_paths(self):
        for source, dest in (("", self.drive), (self.card, ""), (self.card, self.card),
                             (self.card, self.drive / "missing")):
            with self.assertRaises(core.PayloadError):
                core.check_paths(source, dest)
        with mock.patch.object(core, "same_volume", return_value=True):
            with self.assertRaises(core.PayloadError):
                core.check_paths(self.card, self.drive)


class SafetyTests(Base):
    def test_refuses_swapped_card_and_drive(self):
        (self.card / "Canon 1").mkdir()
        self.put("Canon 1/" + core.MANIFEST)
        with self.assertRaisesRegex(core.PayloadError, "footage drive"):
            core.check_paths(self.card, self.drive)

    def test_refuses_a_folder_on_this_computers_disk(self):
        with mock.patch.object(core, "on_system_drive", return_value=True):
            with self.assertRaisesRegex(core.PayloadError, "own disk"):
                core.check_paths(self.card, self.drive)

    def test_read_only_clip_is_deleted(self):
        video = self.put("DCIM/a.mp4")
        video.chmod(stat.S_IREAD)
        self.assertEqual(self.run_offload()["deleted"], 1)
        self.assertFalse(video.exists())

    def test_keeps_shooting_date(self):
        video = self.put("DCIM/a.mp4")
        os.utime(video, (1_600_000_000, 1_600_000_000))
        self.run_offload()
        self.assertAlmostEqual((self.drive / "DJI Drone 1/a.mp4").stat().st_mtime,
                               1_600_000_000, delta=2)

    def test_verify_hash_at_chunk_boundaries(self):
        with mock.patch.object(core, "CHUNK", 64 * 1024):
            for n in (0, 1, 4095, 65536, 65537, 200_000):
                data = os.urandom(n)
                path = self.put(f"f{n}", data)
                self.assertEqual(core._hash(path, lambda _: None),
                                 hashlib.sha256(data).hexdigest(), n)

    def test_camera_structure_and_junk(self):
        for rel in ("PRIVATE/AVCHD/BDMV/STREAM/00000.MTS", "DCIM/100MEDIA/a.mp4",
                    "DCIM/._a.mp4", ".Trashes/old.mp4", "System Volume Information/x.mp4",
                    "MISC/settings.db"):
            self.put(rel)
        found = {f[0].as_posix() for f in core.scan(self.card)}
        self.assertEqual(found, {"PRIVATE/AVCHD/BDMV/STREAM/00000.MTS", "DCIM/100MEDIA/a.mp4"})
        self.run_offload()
        self.assertTrue((self.drive / "DJI Drone 1/PRIVATE/AVCHD/BDMV/STREAM/00000.MTS").exists())

    def test_device_names(self):
        self.assertEqual(core.clean_name('  A/B:"C". '), "ABC")
        with self.assertRaises(core.PayloadError):
            core.clean_name("../..")


class EngineTests(Base):
    def talk(self, *requests):
        """Send requests to a real engine process and return its replies."""
        lines = "".join(json.dumps({"id": i, **r}) + "\n" for i, r in enumerate(requests))
        done = subprocess.run([sys.executable, "-m", "payload.engine"], input=lines.encode(),
                              capture_output=True, check=True, timeout=60,
                              cwd=Path(__file__).parent.parent)
        return [json.loads(line) for line in done.stdout.splitlines()]

    def test_protocol(self):
        save = {"cmd": "save", "destination": str(self.drive), "delete_after": True,
                "devices": [{"name": "Caméra 📷", "next": 13}]}
        replies = self.talk(save, {"cmd": "state"}, {"cmd": "nope"}, {"cmd": "close"})
        self.assertEqual(replies[0], {"id": 0, "ok": {}})
        self.assertEqual(replies[1]["ok"]["config"]["devices"][0]["name"], "Caméra 📷")
        self.assertIn("Unknown command", replies[2]["error"])
        self.assertIn("Unknown command", replies[3]["error"])  # only listed commands

    def test_offload(self):
        self.put("DCIM/a.mp4")
        app = engine.Engine()
        app.save(str(self.drive), True, [{"name": "Canon", "next": 13}])
        self.assertIn("Canon 13", app.preview(str(self.card), "Canon")["text"])
        app.start(str(self.card), "Canon")
        app.worker.join()
        self.assertEqual(app.state()["job"]["state"], "done")
        self.assertIn("copied and verified", app.job["message"])
        self.assertEqual(core.load_config()["devices"][0]["next"], 14)

    def test_closing_mid_copy_deletes_nothing(self):
        video = self.put("DCIM/a.mp4")
        app = engine.Engine()
        app.save(str(self.drive), True, [{"name": "Canon"}])
        real_copy = core._copy

        def slow_copy(src, dst, tick):
            app.cancel_requested.wait(30)
            return real_copy(src, dst, tick)
        with mock.patch.object(core, "_copy", slow_copy):
            app.start(str(self.card), "Canon")
            app.close()
        self.assertEqual(app.job["state"], "error")
        self.assertTrue(video.exists())

    def test_rejects_duplicate_devices(self):
        with self.assertRaises(core.PayloadError):
            engine.Engine().save("", True, [{"name": "A"}, {"name": "a"}])

    def test_opens_no_network_sockets(self):
        with mock.patch("socket.socket", side_effect=AssertionError("used the network")):
            app = engine.Engine()
            app.save(str(self.drive), True, [{"name": "Canon"}])
            self.put("DCIM/a.mp4")
            app.start(str(self.card), "Canon")
            app.worker.join()
        self.assertEqual(app.job["state"], "done")


if __name__ == "__main__":
    unittest.main()
