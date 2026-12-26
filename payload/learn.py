"""Set devices up from a folder of examples.

scan() looks through a folder (usually the external drive), groups the files by how
they are named and suggests a device for each group from the folder it sits in.
The user confirms or corrects the suggestions, and apply() remembers them.
"""

import os
import re

from payload import core, patterns, recognize

MAX_FILES = 50000
MAX_FOLDERS = 20000
MAX_DEPTH = 6
MAX_ROWS = 40

# Folder names that say nothing about which device recorded the files inside.
GENERIC = {"dcim", "private", "contents", "clip", "avchd", "bdmv", "stream", "mp_root", "m4root",
           "sub", "misc", "video", "videos", "photo", "photos", "raw", "footage", "media",
           "proxy", "proxies", "exports", "export", "edits", "edit"}
CARD_FOLDER = re.compile(r"\d{3}[A-Za-z_0-9]{4,5}")  # 100MEDIA, 100CANON, 101GOPRO
COUNTER = re.compile(r"(?<=[ _#(\-])\d{1,6}(?![\dA-Za-z])")


def _files(folder):
    """[(folder parts, file name)] for the footage under a folder, and whether it was cut off."""
    top = os.path.basename(os.path.normpath(folder))
    found, visited = [], 0

    def fail(error):
        if error.filename == folder:
            raise core.PayloadError(f"Could not read that folder: {error}")

    for root, dirs, names in os.walk(folder, onerror=fail):
        relative = os.path.relpath(root, folder)
        parts = (top,) if relative == "." else (top, *relative.split(os.sep))
        dirs[:] = sorted(d for d in dirs
                         if not d.startswith(".") and d.lower() not in core.SKIP_DIRS)
        if len(parts) > MAX_DEPTH:
            dirs[:] = []
        visited += 1
        for name in sorted(names):
            if name.startswith(".") or os.path.splitext(name)[1].lower() not in core.FOOTAGE_TYPES:
                continue
            found.append((parts, name))
            if len(found) >= MAX_FILES:
                return found, True
        if visited >= MAX_FOLDERS:
            return found, True
    return found, False


def _generic(part):
    return (part.lower() in GENERIC or bool(CARD_FOLDER.fullmatch(part))
            or len(re.findall(r"[^\W\d_]", part)) < 2)


def _counted(part):
    """("Canon", "041") for a numbered folder such as 2025-06-01_Canon_041, else None."""
    plain = patterns.strip_marker(part)
    plain = patterns.YEAR_MONTH.sub(" ", patterns.DATE.sub(" ", plain))
    hits = list(COUNTER.finditer(plain))
    if not hits:
        return None
    head = plain[:hits[-1].start()].strip(" _-#(.")
    return None if _generic(head) else (head, hits[-1][0])


def _suggest(files, devices):
    """A device name (or "") for every folder that holds files."""
    folders = {parts for parts, _ in files}
    every = {parts[:i + 1] for parts in folders for i in range(len(parts))}
    heads = {}
    for path in every:
        if counted := _counted(path[-1]):
            heads.setdefault(counted[0].casefold(), set()).add(path)
    series = any(len(paths) > 1 for paths in heads.values())
    # The longest name first, so "FPV Drone" wins over a device called "Drone".
    mine = sorted((d["name"] for d in devices), key=len, reverse=True)
    common = {t["name"].casefold(): t["name"] for t in core.TEMPLATES}

    def named(part):
        for name in mine:
            if patterns._name_regex(name).search(part):
                return name
        counted = _counted(part)
        return common.get(part.casefold()) or (counted and common.get(counted[0].casefold()))

    def numbered(part):
        """(device, whether the number in the folder name is a counter)."""
        if not (counted := _counted(part)):
            return None
        head, number = counted
        # "Mavic 3" on its own is a model name; "Canon 7" beside other series is a counter.
        return (head, True) if series or len(number) > 1 else (part, False)

    result, any_numbered = {}, False
    for parts in folders:
        hit = next((n for p in reversed(parts) if (n := named(p))), None)
        if not hit:
            if found := next((n for p in reversed(parts) if (n := numbered(p))), None):
                hit, counter = found
                any_numbered = any_numbered or counter
        result[parts] = hit or ""
    if not any_numbered:  # hand-sorted examples: one folder per device, named after it
        for parts, hit in result.items():
            if not hit:
                result[parts] = next((p for p in reversed(parts[1:]) if not _generic(p)), "")
    return result


def scan(folder, config):
    """Groups of like-named files under a folder, each with a suggested device."""
    folder = str(folder or "")
    if not os.path.isdir(folder):
        raise core.PayloadError("Choose a folder that exists.")
    files, cut = _files(folder)
    suggestions = _suggest(files, config["devices"])
    groups = {}
    for parts, name in files:
        device = suggestions[parts]
        shape = recognize.split(name)[0]
        g = groups.setdefault((device.casefold(), shape),
                              {"device": device, "keys": {}, "count": 0, "folders": []})
        g["keys"].setdefault(recognize.key(name), name)
        g["count"] += 1
        where = "/".join(parts[1:]) or parts[0]
        if len(g["folders"]) < 3 and where not in g["folders"]:
            g["folders"].append(where)

    # Cameras number their files, so a name without a number beside numbered ones is
    # probably an edit someone saved there: leave it for the user to decide.
    numbered = {device for device, shape in groups if "#" in shape}
    for (device, shape), g in groups.items():
        if "#" not in shape and device in numbered:
            g["device"] = ""

    # Files with no folder to name them may still match something learned before.
    unnamed = {k: sample for g in groups.values() if not g["device"]
               for k, sample in g["keys"].items()}
    known = recognize.classify(unnamed, config["devices"], config["learned"], {},
                               config["taught"])
    owners = {}
    for g in groups.values():
        if not g["device"]:
            hits = {known[k]["device"] for k in g["keys"]
                    if known[k]["how"] in ("rule", "learned", "style")}
            if len(hits) == 1:
                g["device"] = hits.pop()
        if g["device"]:
            for k in g["keys"]:
                owners.setdefault(k, set()).add(g["device"])

    # Names without a number are shown last.
    ordered = sorted(groups.items(),
                     key=lambda item: ("#" not in item[0][1], not item[1]["device"],
                                       -item[1]["count"], item[0]))
    rows = []
    for _, g in ordered[:MAX_ROWS]:
        samples = list(g["keys"].values())
        label = os.path.splitext(recognize.label_for(samples[0]))[0]
        types = sorted({os.path.splitext(s)[1][1:].upper() for s in samples})
        also = sorted({n for k in g["keys"] for n in owners.get(k, ())
                       if n.casefold() != g["device"].casefold()})
        rows.append({"label": label, "types": ", ".join(types), "count": g["count"],
                     "folders": ", ".join(g["folders"]), "keys": sorted(g["keys"]),
                     "device": g["device"], "also": ", ".join(also)})

    names = [d["name"] for d in config["devices"]]
    have = {n.casefold() for n in names}
    for extra in [r["device"] for r in rows] + [t["name"] for t in core.TEMPLATES]:
        if extra and extra.casefold() not in have:
            names.append(extra)
            have.add(extra.casefold())

    if not rows:
        text = "No photos or videos found in that folder."
    else:
        looked = sum(g["count"] for g in groups.values())
        text = (f"Looked at {looked:,} file{'' if looked == 1 else 's'}. Check that each kind of name has "
                "the right device, or leave a box empty to ignore it. Each # stands for a digit.")
        if len(groups) > len(rows):
            text += f" {len(groups) - len(rows):,} rarer names are not shown."
        if cut:
            text += " The folder is very large, so only part of it was read."
    return {"rows": rows, "names": names, "text": text}


def apply(config, folder, rows):
    """Remember what the user said. Changes config and returns a message.

    rows  [{"keys": [...], "device": chosen name or "", "suggested": name from scan()}]
    """
    existing = {d["name"].casefold(): d["name"] for d in config["devices"]}
    chosen, suggested = {}, {}
    for row in rows:
        if not str(row.get("device", "")).strip():
            continue
        name = core.clean_name(row["device"])
        name = existing.setdefault(name.casefold(), name)
        keys = {k for k in row.get("keys", ()) if isinstance(k, str) and "|" in k}
        chosen.setdefault(name, set()).update(keys)
        if row.get("suggested"):
            suggested.setdefault(name, []).append(str(row["suggested"]))
    # Emptying a box that was filled in means "forget this".
    dropped = {k for row in rows if row.get("suggested") and not str(row.get("device", "")).strip()
               for k in row.get("keys", ())}
    known = {k for store in (config["learned"], config["taught"]) for keys in store.values() for k in keys}
    if not chosen and not dropped & known:
        raise core.PayloadError("Name a device for at least one kind of file.")

    destination = config["destination"]
    set_destination = (not destination and not os.path.isdir(os.path.join(folder, "DCIM"))
                       and not core.on_system_drive(folder)
                       and bool(patterns.styles(patterns.folders(folder, core.MANIFEST))))
    if set_destination:
        destination = config["destination"] = str(folder)
    paths = (patterns.folders(destination, core.MANIFEST)
             if destination and os.path.isdir(destination) else [])

    have = {d["name"] for d in config["devices"]}
    added = []
    for name in chosen:
        if name in have:
            continue
        device = {**core.DEVICE_DEFAULTS, "name": name}
        # Renaming "DJI Drone" to "DJI Mini 2" must not restart the drive's numbering,
        # so keep writing folders the way they are already named.
        old = next((s for s in suggested.get(name, ()) if s.casefold() != name.casefold()
                    and s not in chosen and s not in have), None)
        if old and not patterns.matches(paths, name, [name]):
            if style := patterns.learn(patterns.matches(paths, old, [old])):
                device["pattern"] = style[0].replace("{device}", old)
        config["devices"].append(device)
        added.append(name)

    # What the user says now replaces what was remembered before. A name they gave to
    # two devices stays with both, and Payload will ask.
    for store in (config["learned"], config["taught"]):
        for other, keys in store.items():
            store[other] = [k for k in keys
                            if other in chosen and k in chosen[other]
                            or k not in dropped and not any(k in taught for taught in chosen.values())]
    for name, keys in chosen.items():
        recognize.remember(config["learned"], name, keys)
        recognize.remember(config["taught"], name, keys)

    if not chosen:
        return f"Forgot {len(dropped & known)} kind{'' if len(dropped & known) == 1 else 's'} of file."
    total = sum(len(k) for k in chosen.values())
    text = (f"Learned {total} kind{'' if total == 1 else 's'} of file for "
            f"{', '.join(chosen)}.")
    if added:
        text += f" Added {', '.join(added)}."
    if set_destination:
        text += f" The external drive folder is now {destination}."
    return text
