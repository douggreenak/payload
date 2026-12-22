"""End-to-end test: card -> engine -> external drive, on real (virtual) volumes.

    python tests/e2e.py                             # test the source tree
    python tests/e2e.py --engine /path/to/engine    # test an installed engine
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
from pathlib import Path

from volumes import Volume

ROOT = Path(__file__).resolve().parent.parent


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
    """Talks to the engine exactly as the Mac and Windows apps do."""

    def __init__(self, process):
        self.process, self.count = process, 0

    def __call__(self, command_, **body):
        self.count += 1
        line = json.dumps({"id": self.count, "cmd": command_, **body}) + "\n"
        self.process.stdin.write(line.encode())
        self.process.stdin.flush()
        reply = json.loads(self.process.stdout.readline())
        check_id = reply.pop("id")
        assert check_id == self.count, "replies out of order"
        return reply["ok"] if "ok" in reply else reply

    def offload(self, source, device):
        check("error" not in self("start", source=str(source), device=device), "copy started")
        for _ in range(3000):
            job = self("state")["job"]
            if job["state"] != "running":
                check(job["state"] == "done", f"copy finished ({job['state']})")
                return job["result"]
            time.sleep(0.1)
        raise AssertionError("copy never finished")


def sample_pool(folder):
    pool = {}
    if folder:
        for path in sorted(Path(folder).iterdir()):
            pool.setdefault(path.suffix.lower(), []).append(path)
    return pool


MIXED = ["DCIM/100MEDIA/DJI_0021.MP4", "DCIM/100MEDIA/DJI_0022.MP4", "DCIM/100MEDIA/DJI_0023.DNG",
         "DCIM/101CANON/IMG_0201.CR3", "DCIM/101CANON/IMG_0202.CR3"]


def mixed_card(card, drive, pool):
    """A card from a Mini 2 and a Canon, and a drive that already holds earlier folders of each.

    Auto-detect should send the DJI files to "DJI Mini 2 13" and the Canon files to "Canon 8".
    """
    for folder, name in (("DJI Mini 2 12", "DJI_0001.MP4"), ("Canon 7", "IMG_0101.CR3")):
        (drive / folder).mkdir()
        (drive / folder / name).write_bytes(b"earlier footage")
    return fill(card, MIXED, pool)


def check_mixed(drive, hashes):
    for folder, names in (("DJI Mini 2 13", ["DJI_0021.MP4", "DJI_0022.MP4", "DJI_0023.DNG"]),
                          ("Canon 8", ["IMG_0201.CR3", "IMG_0202.CR3"])):
        found = {p.name: sha(p) for p in (drive / folder).iterdir() if p.name in hashes}
        check(found == {n: hashes[n] for n in names}, f"{folder} holds exactly its device's files")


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
    parser.add_argument("--engine", help="installed payload-engine executable")
    parser.add_argument("--samples", help="folder of real media files")
    args = parser.parse_args()
    pool = sample_pool(args.samples)
    command = [args.engine] if args.engine else [sys.executable, "-m", "payload.engine"]

    with tempfile.TemporaryDirectory() as work:
        volumes, app = [], None
        env = {**os.environ, "PAYLOAD_CONFIG": str(Path(work) / "config.json")}
        try:
            for label, size in (("PAYCARD", 500), ("PAYDRIVE", 900)):
                volumes.append(Volume(label, size, work))
            card, drive = volumes

            app = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   cwd=None if args.engine else ROOT)
            api = Client(app)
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

            print("Follow the drive's own naming, and a typed name")
            (drive.path / "Canon/2025-06-01_Canon_041").mkdir(parents=True)
            fill(card.path, ["DCIM/100CANON/IMG_0009.JPG"], pool)
            preview = api("preview", source=str(card.path), device="Canon")
            check(preview["folder"].startswith("Canon/") and preview["folder"].endswith("_Canon_042"),
                  f"matched the drive: {preview['folder']}")
            check(f"From: {preview['from']}" in preview["text"] and f"To: {preview['to']}" in preview["text"],
                  "preview shows both paths")
            result = api.offload(card.path, "Canon")
            check(Path(result["folder"]) == Path(preview["to"]), "copied where the preview said")
            fill(card.path, ["DCIM/100CANON/IMG_0010.JPG"], pool)
            check("error" not in api("start", source=str(card.path), device="Canon",
                                     folder="Trips/First flight"), "copy started")
            while api("state")["job"]["state"] == "running":
                time.sleep(0.1)
            check((drive.path / "Trips/First flight/IMG_0010.JPG").is_file(), "typed folder name used")

            swapped = api("preview", source=str(drive.path), device="Canon")
            check("error" in swapped, "choosing the footage drive as the card is refused")
            app.stdin.close()
            app.wait(timeout=30)
            check(app.returncode == 0, "engine exited when the app closed the pipe")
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
