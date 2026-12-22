import hashlib
import http.server
import threading
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from payload import core, engine, patterns, updater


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


class PatternTests(Base):
    def mkdirs(self, *names):
        for name in names:
            (self.drive / name).mkdir(parents=True)

    def planned(self, name="Canon", devices=("Canon", "DJI Mini 2"), **device):
        self.put("DCIM/a.mp4")
        os.utime(self.card / "DCIM/a.mp4", (1_778_586_000, 1_778_586_000))  # 2026-05-12
        device = {"name": name, "next": 1, **device}
        return core.preview(self.card, self.drive, device, [{"name": n} for n in devices])

    def test_learns_styles_from_the_drive(self):
        for existing, expected in (
                (["Canon 3"], "Canon 4"),
                (["canon_007", "canon_008"], "canon_009"),
                (["Canon-12"], "Canon-13"),
                (["2026-01-02 Canon 3"], "2026-05-12 Canon 4"),
                (["Canon 3 20260102"], "Canon 4"),  # one-off date note is dropped
                (["20260101_Canon_1", "20260102_Canon_2"], "20260512_Canon_3"),
                (["2025/Canon 1"], "2026/Canon 2"),
                (["Canon/Canon 5"], "Canon/Canon 6"),
                (["Canon/7"], "Canon/8"),
                (["Canon 1 raw", "Canon 2 raw"], "Canon 3 raw"),
                (["Canon 2 - wedding"], "Canon 3"),
                (["Canon 1", "Canon 2", "Old/Canon 9"], "Canon 10"),
                (["Canon 4 (INCOMPLETE)"], "Canon 5")):
            with self.subTest(existing=existing):
                shutil.rmtree(self.drive)
                self.drive.mkdir()
                self.mkdirs(*existing)
                self.assertEqual(self.planned()["folder"], expected)

    def test_new_device_follows_the_others(self):
        self.mkdirs("2026/DJI Mini 2 4")
        self.assertEqual(self.planned()["folder"], "2026/Canon 1")

    def test_similar_names_do_not_mix(self):
        self.mkdirs("FPV Drone 8", "DJI Mini 20 5")
        both = ("Drone", "FPV Drone", "DJI Mini 2")
        self.assertEqual(self.planned("Drone", both)["number"], 1)
        self.assertEqual(self.planned("DJI Mini 2", both)["number"], 1)
        self.assertEqual(self.planned("FPV Drone", both)["number"], 9)

    def test_own_pattern_beats_the_drive(self):
        self.mkdirs("Canon 3")
        info = self.planned(pattern="{year}/{month}/{device} shoot {n:03}")
        self.assertEqual(info["folder"], "2026/05/Canon shoot 004")  # counting continues
        self.assertIn("your pattern", info["why"])

    def test_pattern_with_other_words_continues_the_count(self):
        self.mkdirs("DJI Drone 13")
        info = self.planned("DJI Mini 2", pattern="DJI Drone {n}")
        self.assertEqual(info["folder"], "DJI Drone 14")

    def test_pattern_checks(self):
        for bad in ("Canon", "{n}/clips", "../{n}", "a//{n}", "{nope} {n}", "a: {n}"):
            with self.assertRaises(ValueError, msg=bad):
                patterns.check(bad)
        self.assertEqual(patterns.check("\\A\\B {n:02}/"), "A/B {n:02}")

    def test_preview_shows_both_paths(self):
        info = self.planned()
        self.assertEqual(info["from"], str((self.card / "DCIM").resolve()))
        self.assertEqual(info["to"], str((self.drive / "Canon 1").resolve()))

    def test_typed_folder_name(self):
        video = self.put("DCIM/a.mp4")
        self.mkdirs("Taken")
        for bad in ("Taken", "../outside", ".."):
            with self.assertRaises(core.PayloadError, msg=bad):
                self.run_offload(folder=bad)
        self.assertTrue(video.exists())
        result = self.run_offload(folder="Trips/Alaska day 1")
        self.assertIsNone(result["number"])
        self.assertTrue((self.drive / "Trips/Alaska day 1/a.mp4").exists())

    def test_skipped_types_stay_on_card(self):
        self.put("DCIM/a.mp4")
        proxy = self.put("DCIM/a.LRF")
        self.device["skip"] = "lrf, .thm"
        self.assertEqual(self.run_offload()["count"], 1)
        self.assertTrue(proxy.exists())
        self.assertFalse((self.drive / "DJI Drone 1/a.LRF").exists())

    def test_keep_card_folders(self):
        self.put("DCIM/100MEDIA/a.mp4")
        self.device["keep_folders"] = True
        self.run_offload()
        self.assertTrue((self.drive / "DJI Drone 1/DCIM/100MEDIA/a.mp4").exists())

    def test_nested_footage_drive_is_not_a_card(self):
        self.put("2026/Canon 1/" + core.MANIFEST)
        with self.assertRaisesRegex(core.PayloadError, "footage drive"):
            core.check_paths(self.card, self.drive)


class FlexibleTests(Base):
    def volumes(self, *names):
        paths = [f"/media/doug/{n}" for n in names]
        return mock.patch.object(core, "_mounted_paths", lambda: iter(paths)), \
            mock.patch("shutil.disk_usage", return_value=mock.Mock(free=1, total=2))

    def list(self, **options):
        a, b = self.volumes("EOS_DIGITAL", "BACKUP", "Photos")
        with a, b, mock.patch("os.path.isdir", return_value=False):
            return {os.path.basename(v["path"]): v["card"] for v in core.list_volumes(
                {**core.DEFAULT_CONFIG, **options})}

    def test_card_and_ignore_names(self):
        self.assertFalse(any(self.list().values()))
        self.assertTrue(self.list(card_names="eos, nikon")["EOS_DIGITAL"])
        self.assertNotIn("BACKUP", self.list(ignore_names="backup"))

    def test_starts_with_no_devices_and_offers_templates(self):
        self.assertEqual(core.load_config()["devices"], [])
        app = engine.Engine()
        self.assertIn("Canon", [d["name"] for d in app.state()["templates"]])
        app.save(str(self.drive), True, [])  # an empty list is allowed
        self.assertEqual(core.load_config()["devices"], [])

    def test_marker_is_a_setting(self):
        self.put("DCIM/a.mp4")
        app = engine.Engine()
        app.save(str(self.drive), True, [{"name": "Canon"}], marker="(copying)")
        self.assertEqual(core.load_config()["marker"], " (copying)")
        (self.drive / "Canon 1 (copying)").mkdir()
        self.assertIn("Canon 2", app.preview(str(self.card), "Canon")["text"])
        (self.drive / "Canon 2 (INCOMPLETE)").mkdir()  # left by an older setting
        self.assertIn("Canon 3", app.preview(str(self.card), "Canon")["text"])

    def test_saving_keeps_options_not_sent(self):
        app = engine.Engine()
        app.save(str(self.drive), True, [{"name": "A"}], marker="(x)", card_names="eos",
                 ignore_names="backup")
        app.save(str(self.drive), False, [{"name": "A"}])
        config = core.load_config()
        self.assertEqual((config["marker"], config["card_names"], config["ignore_names"]),
                         (" (x)", "eos", "backup"))


class UpdateTests(Base):
    """The update check against a local web server standing in for GitHub."""

    def serve(self, tag="v9.0.0", payload=b"installer bytes", sum_of=None):
        name = updater.asset_name(["Payload-9.0.0-macos-intel.dmg", "Payload-9.0.0-macos-apple-silicon.dmg",
                                   "Payload-9.0.0-windows-setup.exe", "payload_9.0.0_all.deb"])
        digest = hashlib.sha256(sum_of or payload).hexdigest()
        files = {"/sums": f"{digest}  {name}\n".encode(), "/file": payload}
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api":
                    base = f"http://127.0.0.1:{self.server.server_port}"
                    body = json.dumps({"tag_name": tag, "body": "Notes", "assets": [
                        {"name": name, "browser_download_url": base + "/file"},
                        {"name": "SHA256SUMS.txt", "browser_download_url": base + "/sums"}]}).encode()
                else:
                    body = files[self.path]
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for p in (mock.patch.object(updater, "API", f"http://127.0.0.1:{server.server_port}/api"),
                  mock.patch.dict(os.environ, {"PAYLOAD_UPDATE_API": "x"})):
            p.start()
            self.addCleanup(p.stop)
        return name

    def test_versions(self):
        self.assertTrue(updater.newer("v2.10.0", "2.9.1"))
        self.assertFalse(updater.newer("v2.2.0", "2.2.0"))
        self.assertFalse(updater.newer("v2.1.9", "2.2.0"))

    def test_finds_a_newer_release_and_downloads_it(self):
        name = self.serve()
        found = updater.check()
        self.assertEqual((found["version"], found["asset"], found["notes"]), ("9.0.0", name, "Notes"))
        path = updater.download(found, self.drive)
        self.assertEqual(path.read_bytes(), b"installer bytes")

    def test_nothing_to_do_when_up_to_date(self):
        self.serve(tag="v" + updater.__version__)
        self.assertIsNone(updater.check())

    def test_bad_checksum_is_thrown_away(self):
        self.serve(sum_of=b"something else")
        with self.assertRaises(updater.UpdateError):
            updater.download(updater.check(), self.drive)
        self.assertEqual(list(self.drive.iterdir()), [])

    def test_offline_is_a_quiet_error(self):
        with mock.patch.object(updater, "API", "http://127.0.0.1:9/none"):
            with self.assertRaises(updater.UpdateError):
                updater.check()

    def test_engine_reports_and_respects_settings(self):
        self.serve()
        app = engine.Engine()
        app.save(str(self.drive), True, [{"name": "A"}], check_updates=False)
        app.update_check()  # switched off in the settings
        self.assertEqual(app.state()["update"]["state"], "idle")
        app.update_check(manual=True)
        for _ in range(100):
            if app.update["state"] != "checking":
                break
            threading.Event().wait(0.05)
        self.assertEqual((app.update["state"], app.update["version"]), ("available", "9.0.0"))
        with mock.patch.dict(os.environ, {"PAYLOAD_UPDATES": "off"}):
            self.assertTrue(updater.disabled())

    def test_every_command_is_callable(self):
        app = engine.Engine()
        for command in engine.COMMANDS:
            self.assertTrue(callable(getattr(app, command)), command)
        app.update = {**app.update, "state": "available"}
        self.assertIn("text", app.found())

    def test_no_update_while_copying(self):
        self.serve()
        app = engine.Engine()
        app.save(str(self.drive), True, [{"name": "A"}])
        with mock.patch.object(app, "busy", return_value=True):
            app.update_check()
            self.assertEqual(app.update["state"], "idle")
            with self.assertRaises(core.PayloadError):
                app.update_install()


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
