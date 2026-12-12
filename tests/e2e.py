"""End-to-end test: card -> running app -> external drive, on real (virtual) volumes.

    python tests/e2e.py                          # test the source tree
    python tests/e2e.py --app /path/to/Payload   # test an installed app
    python tests/e2e.py --samples DIR            # use real camera files
"""

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from volumes import Volume

ROOT = Path(__file__).resolve().parent.parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check(ok, message):
    if not ok:
        raise AssertionError(message)
    print("  ok:", message)


def sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


class Client:
    def __init__(self, url):
        self.base, self.token = url.split("/#")

    def __call__(self, route, **body):
        request = urllib.request.Request(f"{self.base}/api/{route}", json.dumps(body).encode(),
                                         {"X-Token": self.token})
        try:
            with OPENER.open(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            with e:
                return json.load(e)

    def offload(self, source, device):
        check("error" not in self("start", source=str(source), device=device), "copy started")
        for _ in range(3000):
            job = self("state")["job"]
            if job["state"] != "running":
                check(job["state"] == "done", f"copy finished ({job.get('message', 'done')})")
                return job["result"]
            time.sleep(0.1)
        raise AssertionError("copy never finished")


def sample_pool(folder):
    pool = {}
    if folder:
        for path in sorted(Path(folder).iterdir()):
            pool.setdefault(path.suffix.lower(), []).append(path)
    return pool


def fill(card, layout, pool):
    """Write files to the card and return {name: sha256}."""
    used, hashes = {}, {}
    for rel in layout:
        path = card / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        samples = pool.get(path.suffix.lower())
        if samples:
            index = used.get(path.suffix.lower(), 0)
            used[path.suffix.lower()] = index + 1
            shutil.copyfile(samples[index % len(samples)], path)
        else:
            path.write_bytes(os.urandom(6 * 1024 * 1024 + 123))
        hashes[path.name] = sha(path)
    return hashes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", help="installed Payload executable")
    parser.add_argument("--samples", help="folder of real media files")
    args = parser.parse_args()
    pool = sample_pool(args.samples)
    command = [args.app] if args.app else [sys.executable, "-m", "payload"]

    with tempfile.TemporaryDirectory() as work:
        volumes, app = [], None
        env = {**os.environ, "PAYLOAD_CONFIG": str(Path(work) / "config.json")}
        try:
            for label, size in (("PAYCARD", 500), ("PAYDRIVE", 900)):
                volumes.append(Volume(label, size, work))
            card, drive = volumes

            app = subprocess.Popen([*command, "--no-browser"], env=env,
                                   cwd=None if args.app else ROOT)
            instance = Path(work) / ".payload-instance.json"
            for _ in range(300):
                if instance.exists() and instance.stat().st_size:
                    break
                time.sleep(0.1)
            api = Client(json.loads(instance.read_text())["url"])
            state = api("state")
            print("Payload", state["version"])
            found = {Path(v["path"]): v for v in state["volumes"]}
            check(card.path in found and drive.path in found, "both volumes are detected")

            api("save", destination=str(drive.path), delete_after=True,
                devices=[{"name": "DJI Mini 2", "next": 13}, {"name": "Canon", "next": 1}])

            print("DJI card")
            hashes = fill(card.path, ["DCIM/100MEDIA/DJI_0001.DNG", "DCIM/100MEDIA/DJI_0002.MP4",
                                      "DCIM/100MEDIA/DJI_0003.DNG"], pool)
            (card.path / "DCIM/100MEDIA/DJI_0002.SRT").write_text("1\n00:00:00,000 --> 00:00:01,000\nGPS\n")
            hashes["DJI_0002.SRT"] = sha(card.path / "DCIM/100MEDIA/DJI_0002.SRT")
            (card.path / "MISC").mkdir()
            (card.path / "MISC/settings.db").write_bytes(b"not footage")
            (card.path / "DCIM/100MEDIA/DJI_0001.DNG").chmod(stat.S_IREAD)  # "protected" shot
            check(any(v["card"] for v in api("state")["volumes"]), "card is recognised as a card")
            preview = api("preview", source=str(card.path), device="DJI Mini 2")
            check(preview["folder"] == "DJI Mini 2 13" and preview["count"] == 4, f"preview {preview}")
            result = api.offload(card.path, "DJI Mini 2")
            check(result["deleted"] == 4 and not result["problems"], "all four files cleared")
            check(not [p for p in (card.path / "DCIM").rglob("*") if p.is_file()], "card is empty")
            check((card.path / "MISC/settings.db").exists(), "non-footage file left alone")

            print("Canon card")
            canon = fill(card.path, ["DCIM/100CANON/IMG_0001.CR3", "DCIM/100CANON/MVI_0002.MP4"], pool)
            check(api.offload(card.path, "Canon")["number"] == 1, "Canon has its own numbering")

            print("Second DJI card")
            second = fill(card.path, ["DCIM/100MEDIA/DJI_0001.MP4"], pool)
            check(api.offload(card.path, "DJI Mini 2")["number"] == 14, "next number is 14")

            print("Unplug and replug the drive, then compare every byte")
            drive.remount()
            for folder, expected in (("DJI Mini 2 13", hashes), ("Canon 1", canon),
                                     ("DJI Mini 2 14", second)):
                actual = {p.name: sha(p) for p in (drive.path / folder).iterdir()
                          if p.name in expected}
                check(actual == expected, f"{folder}: {len(expected)} files identical")

            swapped = api("preview", source=str(drive.path), device="Canon")
            check("error" in swapped, "choosing the footage drive as the card is refused")
            check("error" not in api("quit"), "quit accepted")
            app.wait(timeout=30)
            check(app.returncode == 0 and not instance.exists(), "app exited cleanly")
            print("END-TO-END PASSED", "with real sample files" if pool else "")
        finally:
            if app and app.poll() is None:
                app.kill()
                app.wait()
            for volume in volumes:
                try:
                    volume.destroy()
                except (OSError, RuntimeError) as e:
                    print("cleanup:", e)


if __name__ == "__main__":
    main()
