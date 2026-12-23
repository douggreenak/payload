"""Work out which device recorded a file, from how it is named and what type it is.

A file's "key" is its name with every run of digits replaced by one # plus its
extension: DJI_0042.MP4 becomes DJI_#.MP4 and IMG_1234.CR3 becomes IMG_#.CR3, so
IMG_9999 and IMG_10000 stay together. Cameras keep the same style, so a key tells
devices apart (a Mini 2 writes DJI_#, an O4 Pro writes DJI_#_#_D). People see the
name with the digits kept, DJI_####.MP4, from label_for().

Where the keys come from, strongest first:
  1. rules the user wrote for a device, such as "DJI_* *.LRF"
  2. keys the user taught with Learn
  3. keys remembered from earlier offloads
  4. keys found in the device's folders already on the external drive
"""

import fnmatch
import os
import re
from pathlib import Path

from payload import patterns

MAX_FILES = 400   # looked at per device when learning from the drive
MAX_FOLDERS = 8   # newest folders per device
MAX_DEPTH = 3
MAX_LEARNED = 200  # remembered keys per device


def split(name):
    stem, ext = os.path.splitext(name)
    return re.sub(r"\d+", "#", stem).upper(), ext.upper()


def key(name):
    shape, ext = split(name)
    return f"{shape}|{ext}"


def label_for(name):
    """A file name with its digits shown as #, for people: DJI_####.MP4."""
    stem, ext = os.path.splitext(name)
    return re.sub(r"\d+", lambda m: "#" * len(m[0]), stem).upper() + ext.upper()


def words(text):
    return [w for w in re.split(r"[\s,;]+", str(text or "")) if w]


def _levels(keys):
    """Index keys three ways: exact, by name style only, by file type only."""
    exact, styles, types = set(), set(), set()
    for k in keys:
        shape, ext = k.split("|", 1)
        exact.add(k)
        styles.add(shape)
        types.add(ext)
    return exact, styles, types


def from_drive(destination, devices, manifest):
    """{device name: keys} from the files in each device's folders on the drive."""
    names = [d["name"] for d in devices]
    existing = patterns.folders(destination, manifest)
    found = {}
    for name in names:
        hits = sorted(patterns.matches(existing, name, names), key=lambda m: -m[2])[:MAX_FOLDERS]
        keys, seen = set(), 0
        for hit in hits:
            queue = [(Path(destination) / hit[3], 1)]
            while queue and seen < MAX_FILES:
                folder, depth = queue.pop()
                try:
                    with os.scandir(folder) as entries:
                        for e in entries:
                            if e.is_dir(follow_symlinks=False):
                                if depth < MAX_DEPTH:
                                    queue.append((Path(e.path), depth + 1))
                            elif e.name != manifest and not e.name.startswith("."):
                                keys.add(key(e.name))
                                seen += 1
                except OSError:
                    continue
        if keys:
            found[name] = keys
    return found


def classify(groups, devices, learned, drive, taught=None):
    """Decide a device for each group.

    groups  {key: first file name}
    learned {device: [keys]} remembered from earlier offloads
    drive   {device: keys} from from_drive()
    taught  {device: [keys]} the user confirmed with Learn
    Returns {key: {"device": name or None, "how": code, "candidates": [names]}}.
    """
    names = {d["name"] for d in devices}
    seen = {}
    for name in names:
        seen[name] = _levels(set(learned.get(name, ())) | set(drive.get(name, ())))
    result = {}
    for group_key, sample in groups.items():
        shape, ext = group_key.split("|", 1)
        told = [d["name"] for d in devices if group_key in (taught or {}).get(d["name"], ())]
        steps = [
            ("rule", [d["name"] for d in devices
                      if any(fnmatch.fnmatch(sample.lower(), g.lower())
                             for g in words(d.get("recognise")))]),
            ("learned", told),
            ("learned", [n for n in names if group_key in seen[n][0]]),
            ("style", [n for n in names if shape in seen[n][1]]),
            ("type", [n for n in names if ext in seen[n][2]]),
        ]
        result[group_key] = {"device": None, "how": "none", "candidates": []}
        for how, hits in steps:
            if len(hits) == 1:
                result[group_key] = {"device": hits[0], "how": how, "candidates": hits}
                break
            if hits:
                result[group_key] = {"device": None, "how": "ambiguous", "candidates": sorted(hits)}
                break
    return result


def remember(learned, device, keys):
    """Add keys to what is remembered for a device (newest last, capped)."""
    old = [k for k in learned.get(device, []) if k not in keys]
    learned[device] = (old + sorted(keys))[-MAX_LEARNED:]
    return learned


HOW = {
    "rule": "Your rule for {device}",
    "learned": "Learned: looks like {device}",
    "style": "Learned: looks like {device}",
    "type": "Guess: file type of {device}",
    "chosen": "You chose {device}",
    "assigned": "You chose {device}",
    "skipped": "You left these on the card",
    "ambiguous": "Could be {candidates}",
    "none": "Not recognised. Choose a device",
}


def explain(how, device, candidates):
    return HOW[how].format(device=device or "", candidates=" or ".join(candidates))
