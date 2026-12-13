"""Download real camera files for end-to-end tests: python tests/fetch_samples.py DIR

Photos come from raw.pixls.us (DJI Mini 2 is model FC7303), videos are Big Buck
Bunny clips from test-videos.co.uk. They are not part of this repository.
"""

import hashlib
import sys
import time
import urllib.request
from pathlib import Path

PIXLS = "https://raw.pixls.us/data"
BUNNY = "https://test-videos.co.uk/vids/bigbuckbunny/mp4/h264"
SAMPLES = {
    f"{PIXLS}/DJI/FC7303/DJI_0109.DNG": "21a49e63966f82391ca1188c7559c3acc01a35a89a70194fda4bf44cbd64a851",
    f"{PIXLS}/DJI/FC7303/DJI_0765.DNG": "fb4f294e12cab7b507fd0b7c07f24e5d13e7c0dd127b534ce12c48d644c9363d",
    f"{PIXLS}/Canon/EOS%20R50/Canon_R50_ISO100_cRAW_mechanicShutter.CR3":
        "b79af9ffa184dd740e8af7a9f451f7150053d7e456b3435ca2e43bbbf5f65026",
    f"{BUNNY}/1080/Big_Buck_Bunny_1080_10s_30MB.mp4":
        "5b603ec1db36cc15d5e48ab9ea6e72ffd6a65e325f2bb218e9ed298974b453bc",
    f"{BUNNY}/720/Big_Buck_Bunny_720_10s_5MB.mp4":
        "bfb0b4b07b8bb61b707a052e62daec31305a13276fcbebc714f2462f31d96210",
}

target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
for url, expected in SAMPLES.items():
    path = target / url.rsplit("/", 1)[1]
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "sample-fetcher"})
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=300) as response:
                    path.write_bytes(response.read())
                break
            except OSError:
                if attempt == 4:
                    raise
                time.sleep(15)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        sys.exit(f"checksum mismatch: {path.name}")
    print("ready", path.name)
