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
        """Plan and run one device's offload, as the engine does."""
        device = {**core.DEVICE_DEFAULTS, **self.device}
        flow = core.plan_all(self.card, self.drive, [device], device["name"],
                             override=kw.pop("folder", ""))
        kw.setdefault("delete_after", True)
        return core.run(flow["source"], flow["destination"], flow["folders"], **kw)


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
        with mock.patch.object(core.os, "fsync", side_effect=OSError(28, "No space left")):
            with self.assertRaisesRegex(core.PayloadError, "drive is full.*Nothing was deleted"):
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
        source, drive = self.card.resolve(), self.drive.resolve()
        files = core.scan(source)
        info = core.plan_batch(drive, files, device, [{"name": n} for n in devices])
        return {**info, "from": core.common_folder(source, files)}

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
        with a, b, mock.patch("os.path.isdir", return_value=False), \
                mock.patch.object(core, "volume_name", os.path.basename):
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


class RecogniseTests(Base):
    DEVICES = [{"name": "DJI Mini 2", "next": 1}, {"name": "Canon", "next": 1},
               {"name": "FPV Drone", "next": 1}]

    def setUp(self):
        super().setUp()
        self.app = engine.Engine()
        self.app.save(str(self.drive), True, self.DEVICES)
        for folder, names in (("DJI Mini 2 4", ["DJI_0001.MP4", "DJI_0002.JPG"]),
                              ("Canon 7", ["IMG_0101.CR3", "MVI_0102.MP4"])):
            (self.drive / folder).mkdir()
            for name in names:
                (self.drive / folder / name).write_bytes(b"x")

    def put_all(self, *names):
        for name in names:
            self.put(f"DCIM/100X/{name}")

    def test_splits_a_mixed_card_by_how_files_are_named(self):
        self.put_all("DJI_0050.MP4", "DJI_0051.MP4", "IMG_0200.CR3")
        info = self.app.preview(str(self.card))
        self.assertTrue(info["ready"])
        where = {f["device"]: f["folder"] for f in info["flow"]["folders"]}
        self.assertEqual(where, {"DJI Mini 2": "DJI Mini 2 5", "Canon": "Canon 8"})
        self.app.start(str(self.card))
        self.app.worker.join()
        self.assertEqual(self.app.job["state"], "done", self.app.job)
        self.assertTrue((self.drive / "DJI Mini 2 5/DJI_0050.MP4").exists())
        self.assertTrue((self.drive / "Canon 8/IMG_0200.CR3").exists())
        self.assertEqual([p for p in self.card.rglob("*") if p.is_file()], [])

    def test_unknown_files_wait_for_a_choice(self):
        self.put_all("GOPR0001.MP4")
        info = self.app.preview(str(self.card))
        self.assertFalse(info["ready"])
        self.assertEqual(info["flow"]["unassigned"], 1)
        with self.assertRaises(core.PayloadError):
            self.app.start(str(self.card))
        key = info["flow"]["groups"][0]["key"]
        info = self.app.preview(str(self.card), assign={key: "Canon"})
        self.assertTrue(info["ready"])
        self.assertEqual(info["flow"]["folders"][0]["device"], "Canon")

    def test_choosing_a_device_sends_everything_there(self):
        self.put_all("DJI_0050.MP4", "IMG_0200.CR3")
        info = self.app.preview(str(self.card), "Canon")
        self.assertEqual([f["device"] for f in info["flow"]["folders"]], ["Canon"])
        self.assertEqual(info["count"], 2)

    def test_two_devices_that_name_files_alike_are_ambiguous(self):
        for name in ("FPV Drone 1", "DJI Mini 2 9"):
            (self.drive / name).mkdir()
            (self.drive / name / "DJI_20260101120000_0001_D.MP4").write_bytes(b"x")
        self.put_all("DJI_20260301120000_0007_D.MP4")
        info = self.app.preview(str(self.card))
        group = info["flow"]["groups"][0]
        self.assertEqual((group["device"], group["how"]), (None, "ambiguous"))
        self.assertEqual(group["candidates"], ["DJI Mini 2", "FPV Drone"])
        self.assertFalse(info["ready"])

    def test_your_rule_beats_everything(self):
        self.app.save(str(self.drive), True, [{"name": "DJI Mini 2", "recognise": "GOPR*"},
                                              {"name": "Canon"}])
        self.put_all("GOPR0001.MP4")
        group = self.app.preview(str(self.card))["flow"]["groups"][0]
        self.assertEqual((group["device"], group["how"]), ("DJI Mini 2", "rule"))

    def test_leaving_a_group_on_the_card(self):
        self.put_all("DJI_0050.MP4", "IMG_0200.CR3")
        keys = {g["label"]: g["key"] for g in self.app.preview(str(self.card))["flow"]["groups"]}
        info = self.app.preview(str(self.card), assign={keys["IMG_####.CR3"]: ""})
        self.assertEqual((info["count"], info["skipped"]), (1, 1))
        self.app.start(str(self.card), assign={keys["IMG_####.CR3"]: ""})
        self.app.worker.join()
        self.assertTrue((self.card / "DCIM/100X/IMG_0200.CR3").exists())

    def test_remembers_what_you_taught_it(self):
        self.put_all("GOPR0001.MP4")
        key = self.app.preview(str(self.card))["flow"]["groups"][0]["key"]
        self.app.start(str(self.card), "Canon")
        self.app.worker.join()
        self.assertIn(key, core.load_config()["learned"]["Canon"])
        self.put_all("GOPR0002.MP4")
        group = self.app.preview(str(self.card))["flow"]["groups"][0]
        self.assertEqual((group["device"], group["how"]), ("Canon", "learned"))

    def test_typed_name_needs_one_device(self):
        self.put_all("DJI_0050.MP4", "IMG_0200.CR3")
        with self.assertRaises(core.PayloadError):
            self.app.preview(str(self.card), folder="My trip")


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
        self.assertIn("copied and checked", app.job["message"])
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


class HonestyTests(Base):
    """What Payload says about copying and deleting has to be what it does."""

    TWO = [{"name": "Mini", "recognise": "DJI*"}, {"name": "Canon", "recognise": "IMG*"}]

    def setUp(self):
        super().setUp()
        self.app = engine.Engine()
        self.app.save(str(self.drive), True, self.TWO)
        for name in ("100MEDIA/DJI_0001.MP4", "100MEDIA/DJI_0002.MP4", "101CANON/IMG_0001.CR3"):
            self.put("DCIM/" + name)

    def on_card(self):
        return sorted(p.name for p in self.card.rglob("*") if p.is_file())

    def go(self, **kw):
        self.app.start(str(self.card), **kw)
        self.app.worker.join()
        return self.app.job

    def test_a_new_install_deletes_nothing(self):
        self.assertFalse(core.DEFAULT_CONFIG["delete_after"])

    def test_nothing_is_deleted_until_every_device_is_copied(self):
        real = core._copy

        def copy(src, dst, tick):
            if src.name.startswith("IMG"):
                self.app.cancel()
            return real(src, dst, tick)
        with mock.patch.object(core, "_copy", copy):
            job = self.go()
        self.assertEqual(job["state"], "error")
        self.assertIn("Nothing was deleted from the card", job["message"])
        self.assertIn("Finished and checked before this: Mini 1", job["message"])
        self.assertIn("Canon 1 (INCOMPLETE)", job["message"])
        self.assertEqual(len(self.on_card()), 3)

    def test_cancel_stops_the_deleting(self):
        real = core._delete

        def delete(path):
            real(path)
            self.app.cancel()
        with mock.patch.object(core, "_delete", delete):
            job = self.go()
        self.assertEqual(len(self.on_card()), 2)
        self.assertIn("1 file deleted from the card, 2 still on it", job["message"])
        self.assertTrue((self.drive / "Canon 1/IMG_0001.CR3").exists())

    def test_the_choice_made_at_the_time_wins_over_the_setting(self):
        job = self.go(delete=False)
        self.assertIn("Nothing was deleted from the card.", job["message"])
        self.assertEqual(len(self.on_card()), 3)
        self.app.save(str(self.drive), False, self.TWO)
        self.assertIn("3 files deleted", self.go(delete=True)["message"])
        self.assertEqual(self.on_card(), [])

    def test_a_card_that_changed_after_the_preview_is_not_touched(self):
        token = self.app.preview(str(self.card))["token"]
        self.put("DCIM/100MEDIA/DJI_0003.MP4")
        with self.assertRaisesRegex(core.PayloadError, "has changed"):
            self.app.start(str(self.card), token=token)
        self.assertEqual(list(self.drive.iterdir()), [])
        self.go(token=self.app.preview(str(self.card))["token"])
        self.assertEqual(self.on_card(), [])

    def test_preview_states_both_choices(self):
        self.put("notes.txt")
        info = self.app.preview(str(self.card), assign={"IMG_#|.CR3": ""})
        self.assertEqual(info["keep"]["button"], "Copy 2 files")
        self.assertIn("All 3 files stay", info["keep"]["fate"])
        self.assertIn("2 files will be deleted", info["delete"]["fate"])
        self.assertIn("The other file will stay", info["delete"]["fate"])
        self.assertIn(info["to"], info["confirm"]["body"])
        self.assertIn("not deleted, because it is not a photo or video: notes.txt", info["text"])

    def test_the_from_path_covers_every_device(self):
        self.assertEqual(self.app.preview(str(self.card))["from"], str((self.card / "DCIM").resolve()))

    def test_devices_sharing_a_pattern_get_different_folders(self):
        self.app.save(str(self.drive), True, [{**d, "pattern": "Footage {n}"} for d in self.TWO])
        planned = self.app.preview(str(self.card))["folder"].split("; ")
        self.assertEqual(sorted(planned), ["Footage 1", "Footage 2"])
        self.go()
        self.assertEqual(sorted(p.name for p in self.drive.iterdir()), sorted(planned))

    def test_says_so_before_running_out_of_space(self):
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=10, total=20)):
            info = self.app.preview(str(self.card))
        self.assertFalse(info["ready"])
        self.assertIn("Not enough space", info["warning"])

    def test_points_out_files_already_on_the_drive(self):
        self.assertNotIn("already", self.app.preview(str(self.card))["warning"])
        self.go(delete=False)
        self.assertIn("All of these files seem to be on the drive already",
                      self.app.preview(str(self.card))["warning"])
        (self.drive / "Mini 1").rename(self.drive / "Mini 1 (INCOMPLETE)")  # never verified
        self.assertIn("1 of these 3 files", self.app.preview(str(self.card))["warning"])

    def test_read_only_disks(self):
        with mock.patch.object(core, "read_only", side_effect=lambda p: "drive" in str(p)[-5:]):
            self.assertFalse(self.app.preview(str(self.card))["ready"])
        with mock.patch.object(core, "read_only", side_effect=lambda p: "card" in str(p)[-4:]):
            info = self.app.preview(str(self.card))
        self.assertTrue(info["ready"])
        self.assertIn("locked", info["warning"])

    def test_a_drive_that_is_not_a_card_is_pointed_out(self):
        self.assertNotIn("camera card", self.app.preview(str(self.card))["warning"])
        shutil.rmtree(self.card / "DCIM")
        self.put("Holiday/DJI_0001.MP4")
        self.assertIn("does not look like a camera card", self.app.preview(str(self.card))["warning"])

    def test_a_copy_that_vanished_keeps_the_original(self):
        real, gone = core._clear_card, self.drive / "Mini 1/DJI_0001.MP4"

        def clear(*args):
            gone.unlink()
            return real(*args)
        with mock.patch.object(core, "_clear_card", clear):
            job = self.go()
        self.assertEqual(self.on_card(), ["DJI_0001.MP4"])
        self.assertIn("no longer on the external drive", job["message"])

    def test_many_problems_make_a_short_message(self):
        for i in range(300):
            self.put(f"DCIM/100MEDIA/DJI_{i + 10:04}.MP4")
        with mock.patch.object(core, "_delete", side_effect=OSError(30, "Read-only file system")):
            job = self.go()
        self.assertLess(len(job["message"]), 700)
        self.assertIn("300 more", job["message"])

    def test_missing_pieces_are_named(self):
        self.assertIn("SD card", self.app.preview("")["text"])
        self.app.save("", True, [])
        self.assertIn("external drive", self.app.preview(str(self.card))["text"])

    def test_first_run_can_add_a_device_from_the_map(self):
        self.app.save(str(self.drive), False, [])
        info = self.app.preview(str(self.card))
        self.assertEqual((info["ready"], info["flow"]["unassigned"]), (False, 3))
        self.app.add_device("Mini")
        with self.assertRaises(core.PayloadError):
            self.app.add_device("mini")
        self.assertTrue(self.app.preview(str(self.card), "Mini")["ready"])

    def test_renaming_a_device_keeps_what_it_learned(self):
        self.app.save(str(self.drive), True, [{"name": "A"}, {"name": "B"}])
        self.go(device="A")
        self.app.save(str(self.drive), True, [{"name": "B", "was": "A"}, {"name": "A", "was": "B"}])
        learned = core.load_config()["learned"]
        self.assertIn("DJI_#|.MP4", learned["B"])
        self.assertNotIn("A", learned)

    def test_checking_for_updates_does_not_hold_up_a_copy(self):
        self.app.checking = True
        self.assertEqual(self.go()["state"], "done")

    def test_errors_are_in_plain_words(self):
        with mock.patch.object(core, "_flush_to_disk", side_effect=OSError(27, "File too large")):
            self.assertIn("FAT32", self.go()["message"])

    def test_copying_to_this_computer_is_pointed_out(self):
        for own in (True, False):
            with mock.patch.object(core, "on_system_drive", lambda p: own and str(p) == str(self.drive.resolve())):
                self.assertEqual("this computer's own disk" in self.app.preview(str(self.card))["warning"], own)

    def test_first_card_with_no_devices_says_to_name_one(self):
        self.app.save(str(self.drive), False, [])
        self.assertIn("New device…", self.app.preview(str(self.card))["text"])

    def test_choosing_a_device_covers_files_named_the_same_way(self):
        self.app.save(str(self.drive), False, [{"name": "Mini"}, {"name": "Canon"}])
        self.put("DCIM/100MEDIA/DJI_0003.JPG")

        def devices(**assign):
            flow = self.app.preview(str(self.card), assign={k.replace("_X", "_#|."): v for k, v in assign.items()})["flow"]
            return {g["label"]: g["device"] for g in flow["groups"]}
        self.assertEqual(devices(DJI_XMP4="Mini"),
                         {"DJI_####.MP4": "Mini", "DJI_####.JPG": "Mini", "IMG_####.CR3": None})
        self.assertIsNone(devices(DJI_XMP4="")["DJI_####.JPG"])  # leaving some behind says nothing
        self.assertEqual(devices(DJI_XMP4="Mini", DJI_XJPG="Canon")["DJI_####.JPG"], "Canon")
        self.assertIsNone(devices(DJI_XMP4="Mini", DJI_XJPG="")["DJI_####.JPG"])

    def test_volume_that_is_the_destination_is_marked(self):
        (self.drive / "DCIM").mkdir()  # does not make it a card
        with mock.patch.object(core, "_mounted_paths", lambda: iter([str(self.card), str(self.drive)])), \
                mock.patch.object(core, "volume_name", os.path.basename), \
                mock.patch.object(core, "same_volume", side_effect=lambda a, b: str(a) == str(b)):
            volumes = {v["name"]: v for v in self.app.state()["volumes"]}
        self.assertTrue(volumes["card"]["card"] and not volumes["card"]["drive"])
        self.assertTrue(volumes["drive"]["drive"] and not volumes["drive"]["card"])


class LearnTests(Base):
    def setUp(self):
        super().setUp()
        self.app = engine.Engine()

    def sorted_drive(self, *names):
        for name in names:
            (self.drive / name).parent.mkdir(parents=True, exist_ok=True)
            (self.drive / name).write_bytes(b"x")

    def scan(self, folder=None):
        rows = self.app.learn_scan(str(folder or self.drive))["rows"]
        return {r["label"]: r for r in rows}

    def answers(self, rows, **rename):
        return [{"keys": r["keys"], "device": rename.get(r["device"].replace(" ", "_"), r["device"]),
                 "suggested": r["device"]} for r in rows.values()]

    def test_suggests_devices_from_numbered_folders(self):
        self.sorted_drive("DJI Drone 12/DJI_0001.MP4", "DJI Drone 13/DCIM/100MEDIA/DJI_0002.JPG",
                          "2025/2025-06-01_Canon_041/IMG_0001.CR3", "Canon_042/MVI_0002.MP4",
                          "Canon_042/final edit.mp4", "Canon_042/notes.txt", "Canon_042/.hidden.mp4")
        rows = self.scan()
        self.assertEqual(rows["DJI_####"]["device"], "DJI Drone")
        self.assertEqual((rows["DJI_####"]["count"], rows["DJI_####"]["types"]), (2, "JPG, MP4"))
        self.assertEqual(rows["IMG_####"]["device"], "Canon")
        self.assertEqual(rows["MVI_####"]["device"], "Canon")
        # an edit, left for the user
        self.assertEqual((rows["FINAL EDIT"]["device"], rows["FINAL EDIT"]["also"]), ("", ""))
        self.assertEqual(len(rows), 4)

    def test_suggests_devices_from_hand_sorted_examples(self):
        self.sorted_drive("Mavic 3/DJI_0001.MP4", "Sony/C0001.MP4", "Sony/raw/C0002.MP4")
        rows = self.scan()
        self.assertEqual({r["device"] for r in rows.values()}, {"Mavic 3", "Sony"})

    def test_pointing_at_one_numbered_folder(self):
        self.sorted_drive("DJI Mini 2 12/DJI_0001.MP4")
        self.assertEqual(self.scan(self.drive / "DJI Mini 2 12")["DJI_####"]["device"], "DJI Mini 2")

    def test_learning_creates_devices_that_then_recognise_a_card(self):
        self.sorted_drive("DJI Drone 12/DJI_0001.MP4", "Canon 7/IMG_0001.CR3")
        self.app.save(str(self.drive), True, [])
        reply = self.app.learn_apply(str(self.drive), self.answers(self.scan()))
        self.assertIn("Added", reply["message"])
        self.assertEqual({d["name"] for d in core.load_config()["devices"]}, {"DJI Drone", "Canon"})
        self.put("DCIM/100X/DJI_0009.MP4")
        self.put("DCIM/100X/IMG_0009.CR3")
        folders = self.app.preview(str(self.card))["flow"]["folders"]
        self.assertEqual({f["folder"] for f in folders}, {"DJI Drone 13", "Canon 8"})

    def test_renaming_a_suggestion_keeps_the_numbering(self):
        self.sorted_drive("DJI Drone 13/DJI_0001.MP4")
        self.app.save(str(self.drive), True, [])
        self.app.learn_apply(str(self.drive), self.answers(self.scan(), DJI_Drone="Mini 2"))
        self.put("DCIM/100X/DJI_0009.MP4")
        preview = self.app.preview(str(self.card))
        self.assertEqual((preview["flow"]["folders"][0]["device"], preview["folder"]),
                         ("Mini 2", "DJI Drone 14"))

    def test_what_was_taught_beats_the_drive_until_overridden(self):
        # The same names sit in two devices' folders, but the user says they are the Mini's.
        self.sorted_drive("Mini 1/DJI_0001.MP4", "Mini 2/DJI_0002.MP4", "Air 1/DJI_0003.MP4")
        self.app.save(str(self.drive), True, [{"name": "Mini"}, {"name": "Air"}])
        self.app.learn_apply(str(self.drive), [{"keys": ["DJI_#|.MP4"], "device": "Mini"}])
        self.put("DCIM/100X/DJI_0009.MP4")
        self.assertEqual(self.app.preview(str(self.card))["flow"]["groups"][0]["device"], "Mini")
        self.app.start(str(self.card), assign={"DJI_#|.MP4": "Air"})
        self.app.worker.join()
        self.assertEqual(core.load_config()["taught"]["Mini"], [])
        self.put("DCIM/100X/DJI_0010.MP4")
        self.assertEqual(self.app.preview(str(self.card))["flow"]["groups"][0]["how"], "ambiguous")

    def test_saving_settings_keeps_what_was_taught(self):
        self.app.learn_apply(str(self.drive), [{"keys": ["GH#|.MP4"], "device": "GoPro"}])
        self.app.save(str(self.drive), True, [{"name": "GoPro"}])
        self.assertEqual(core.load_config()["taught"], {"GoPro": ["GH#|.MP4"]})

    def test_a_folder_of_examples_becomes_the_drive_when_none_is_chosen(self):
        self.sorted_drive("Canon 7/IMG_0001.CR3")
        self.app.learn_apply(str(self.drive), self.answers(self.scan()))
        self.assertEqual(core.load_config()["destination"], str(self.drive))

    def test_emptying_a_box_forgets(self):
        rows = [{"keys": ["GH#|.MP4"], "device": "GoPro"}]
        self.app.learn_apply(str(self.drive), rows)
        reply = self.app.learn_apply(str(self.drive), [{**rows[0], "device": "", "suggested": "GoPro"}])
        self.assertIn("Forgot 1", reply["message"])
        self.assertEqual(core.load_config()["taught"], {"GoPro": []})

    def test_refuses_nothing_chosen_and_missing_folders(self):
        with self.assertRaises(core.PayloadError):
            self.app.learn_apply(str(self.drive), [{"keys": ["A#|.MP4"], "device": " "}])
        with self.assertRaises(core.PayloadError):
            self.app.learn_scan(str(self.drive / "nope"))
        self.assertEqual(self.app.learn_scan(str(self.drive))["rows"], [])


if __name__ == "__main__":
    unittest.main()
