"""Find cards, copy footage, verify it, and only then delete it from the card."""

import hashlib
import json
import mmap
import os
import re
import shutil
import stat
import string
import sys
import time
from datetime import datetime
from pathlib import Path

from payload import patterns, recognize

CHUNK = 4 * 1024 * 1024
MANIFEST = "payload-manifest.txt"
DEFAULT_MARKER = patterns.DEFAULT_MARKER

# Everything inside these top-level card folders is treated as footage.
FOOTAGE_DIRS = {"DCIM", "PRIVATE", "CONTENTS"}
# Outside those folders, only these file types are.
FOOTAGE_TYPES = {
    ".mp4", ".mov", ".avi", ".mts", ".m2ts", ".crm", ".mxf",
    ".jpg", ".jpeg", ".heic", ".dng", ".cr2", ".cr3", ".raw",
    ".srt", ".lrf", ".lrv", ".thm", ".wav", ".osd",
}
SKIP_DIRS = {"system volume information", "$recycle.bin", "lost+found"}

DEVICE_DEFAULTS = {
    "next": 1,
    "pattern": "",          # empty: follow whatever the external drive already does
    "skip": "",             # file types to leave on the card, e.g. "LRF THM"
    "keep_folders": False,  # keep the card's folders instead of one flat folder
    "recognise": "",        # file names that always mean this device, e.g. "DJI_* *.LRF"
}

# Offered by "Add common devices"; a new install starts with none.
TEMPLATES = [{**DEVICE_DEFAULTS, "name": n} for n in ("DJI Mini 2", "RC Plane", "FPV Drone", "Canon")]

DEFAULT_CONFIG = {
    "destination": "",
    "delete_after": True,
    "devices": [],
    "marker": DEFAULT_MARKER,  # added to a folder's name while it is still being copied
    "card_names": "",          # drives whose name has one of these words are cards
    "ignore_names": "",        # drives whose name has one of these words are never listed
    "check_updates": True,     # look for a newer Payload when the app starts
    "learned": {},             # {device: [file name styles]} remembered from offloads
    "taught": {},              # the same, confirmed by the user with Learn; wins over guesses
}


class PayloadError(Exception):
    """A problem worth showing to the user as-is."""


class Cancelled(PayloadError):
    pass


# ---------------------------------------------------------------- settings

def config_path():
    return Path(os.environ.get("PAYLOAD_CONFIG", Path.home() / ".payload.json"))


def load_config():
    config = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        config.update(json.loads(config_path().read_text(encoding="utf-8")))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise PayloadError(f"Could not read settings file {config_path()}: {e}")
    config["devices"] = [{**DEVICE_DEFAULTS, **d} for d in config["devices"]]
    config["marker"] = clean_marker(config.get("marker"))
    patterns.set_marker(config["marker"])
    return config


def clean_marker(text):
    """A short tag, always starting with a space, that is safe in a folder name."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(text or "")).strip()[:30].rstrip(". ")
    return " " + text if text else DEFAULT_MARKER


def words(text):
    return [w for w in re.split(r"[\s,;]+", str(text or "").lower()) if w]


def save_config(config):
    path = config_path()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(config, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def clean_name(name):
    """Make a device name safe to use as a folder name on any OS."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name)).strip().rstrip(". ")
    if not name:
        raise PayloadError("Device name cannot be empty.")
    return name


# ---------------------------------------------------------------- volumes

def _mounted_paths():
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.SetErrorMode(1)  # no "insert a disk" popups for empty readers
        mask = kernel32.GetLogicalDrives()
        system = os.environ.get("SystemDrive", "C:").upper()
        for i, letter in enumerate(string.ascii_uppercase):
            if mask & (1 << i) and f"{letter}:" != system:
                yield f"{letter}:\\"
    elif sys.platform == "darwin":
        for entry in Path("/Volumes").iterdir():
            if not entry.is_symlink():  # the startup disk is a symlink to /
                yield str(entry)
    else:
        with open("/proc/mounts", encoding="utf-8", errors="surrogateescape") as f:
            for line in f:
                mount = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[1])
                if mount.startswith(("/media/", "/run/media/", "/mnt/")):
                    yield mount


def list_volumes(config=None):
    config = config or load_config()
    cards, ignored = words(config.get("card_names")), words(config.get("ignore_names"))
    volumes = []
    for path in _mounted_paths():
        name = (os.path.basename(path.rstrip("/\\")) or path).lower()
        if any(w in name for w in ignored):
            continue
        try:
            usage = shutil.disk_usage(path)
            has_dcim = os.path.isdir(os.path.join(path, "DCIM"))
        except OSError:
            continue  # empty card reader slot, or no permission
        if not usage.total:
            continue
        volumes.append({"path": path, "free": usage.free, "total": usage.total, "card": has_dcim or any(w in name for w in cards)})
    return volumes


def same_volume(a, b):
    return os.stat(a).st_dev == os.stat(b).st_dev


def on_system_drive(path):
    """True if path is on the computer's own disk rather than a card."""
    home = Path.home()
    return any(same_volume(path, p) for p in (home, Path(home.anchor)))


def looks_like_footage_drive(path):
    """True if path already holds Payload folders, so it is not a camera card."""
    return any(os.path.isfile(os.path.join(path, folder, MANIFEST))
               for folder in patterns.folders(path, MANIFEST))


def check_paths(source, destination):
    if not source:
        raise PayloadError("Choose the SD card.")
    if not destination:
        raise PayloadError("Choose the external drive folder.")
    source, destination = Path(source), Path(destination)
    if not source.is_dir():
        raise PayloadError(f"Card not found: {source}")
    if not destination.is_dir():
        raise PayloadError(f"External drive folder not found: {destination}. Is the drive plugged in?")
    source, destination = source.resolve(), destination.resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise PayloadError("The card and the destination cannot be inside each other.")
    if same_volume(source, destination):
        raise PayloadError("The card and the destination are on the same drive. "
                           "Choose a folder on the external drive.")
    if on_system_drive(source):
        raise PayloadError("That card location is on this computer's own disk. Choose the SD card.")
    if looks_like_footage_drive(source):
        raise PayloadError("That card location already holds Payload folders, so it looks like "
                           "your footage drive. Check that the card and drive are not swapped.")
    return source, destination


# ---------------------------------------------------------------- planning

def scan(source):
    """Return [(relative_path, size, mtime_ns)] for the footage on a card."""
    def fail(error):
        raise PayloadError(f"Could not read the card: {error}")

    files = []
    for root, dirs, names in os.walk(source, onerror=fail):
        dirs[:] = sorted(d for d in dirs
                         if not d.startswith(".") and d.lower() not in SKIP_DIRS)
        for name in sorted(names):
            path = Path(root) / name
            if name.startswith(".") or path.is_symlink():
                continue
            rel = path.relative_to(source)
            in_footage_dir = len(rel.parts) > 1 and rel.parts[0].upper() in FOOTAGE_DIRS
            if in_footage_dir or path.suffix.lower() in FOOTAGE_TYPES:
                st = path.stat()
                files.append((rel, st.st_size, st.st_mtime_ns))
    return files


def skip_types(device):
    words = re.split(r"[\s,;]+", str(device.get("skip", "")).lower())
    return {"." + w.lstrip("*.") for w in words if w.lstrip("*.")}


def target_paths(files, keep_folders=False):
    """Put files straight into the new folder, unless that would lose information."""
    rels = [f[0] for f in files]
    names = [r.name.lower() for r in rels]
    structured = any(len(r.parts) > 1 and r.parts[0].upper() in {"PRIVATE", "CONTENTS"}
                     for r in rels)
    if keep_folders or structured or len(set(names)) != len(names) or MANIFEST in names:
        return rels
    return [Path(r.name) for r in rels]


def plan_folder(destination, device, when, devices=(), override=""):
    """Choose the new folder: (relative path, number or None, why this name)."""
    override = str(override or "").strip()
    if override:
        parts = override.replace("\\", "/").strip("/").split("/")
        relative = "/".join(clean_name(p) for p in parts)
        final = destination / relative
        if destination not in final.resolve().parents:
            raise PayloadError("The new folder has to be inside the external drive folder.")
        if final.exists() or final.with_name(final.name + patterns.marker()).exists():
            raise PayloadError(f"“{relative}” already exists on the drive. Choose a new folder name.")
        return relative, None, "Name typed by you."

    name = device["name"]
    names = [d["name"] for d in devices] or [name]
    existing = patterns.folders(destination, MANIFEST)
    found = patterns.matches(existing, name, names)
    if device.get("pattern"):
        try:
            pattern = patterns.check(device["pattern"])
        except ValueError as e:
            raise PayloadError(f"{name}: {e}")
        why = f"Using your pattern “{pattern}”."
    elif learned := patterns.learn(found):
        pattern, example = learned
        why = f"Matches “{example}” already on the drive."
    elif borrowed := patterns.borrow(existing, names):
        pattern, example = borrowed
        why = f"Follows the style of “{example}” on the drive."
    else:
        pattern = patterns.DEFAULT
        why = f"No {name} folders on the drive yet."

    used = [m[2] for m in found] + patterns.numbers(existing, pattern, name)
    number = max([int(device.get("next", 1)), *(n + 1 for n in used)])
    for number in range(number, number + 10000):
        relative = patterns.render(pattern, name, number, when)
        final = destination / relative
        if not (final.exists() or final.with_name(final.name + patterns.marker()).exists()):
            break
    return relative, number, why


def plan(source, destination, device, devices=(), override="", only=None):
    """Everything an offload is about to do, without changing anything.

    only: a set of card paths; leave every other file alone.
    """
    source, destination = check_paths(source, destination)
    everything = [f for f in scan(source) if only is None or f[0] in only]
    skipped = skip_types(device)
    files = [f for f in everything if f[0].suffix.lower() not in skipped]
    # Name folders by when the footage was shot, not when it was copied.
    when = datetime.fromtimestamp(min(f[2] for f in files) / 1e9) if files else datetime.now()
    relative, number, why = plan_folder(destination, device, when, devices, override)
    parents = [f[0].parent.parts for f in files]
    common = os.path.commonpath([os.path.join(*p) if p else "." for p in parents]) if files else "."
    return {
        "source": source, "destination": destination, "files": files,
        "skipped": len(everything) - len(files),
        "from": str(source / common), "to": str(destination / relative),
        "folder": relative, "number": number, "why": why,
    }


def preview(source, destination, device, devices=(), override=""):
    info = plan(source, destination, device, devices, override)
    files = info.pop("files")
    destination = info.pop("destination")
    del info["source"]
    return {**info, "count": len(files), "bytes": sum(f[1] for f in files),
            "free": shutil.disk_usage(destination).free}


def plan_all(source, destination, devices, device="", assign=None, learned=None, override="",
             taught=None):
    """Sort a card into groups of like files, give each group a device, and plan one
    new folder per device. Nothing is changed.

    device  a device name that gets every file not sent elsewhere, or "" to recognise them
    assign  {group key: device name, or "" to leave those files on the card}
    """
    assign = assign or {}
    by_name = {d["name"]: d for d in devices}
    if device and device not in by_name:
        raise PayloadError("Choose which device this card came from.")
    source, destination = check_paths(source, destination)
    groups = {}
    for f in scan(source):
        group = groups.setdefault(recognize.key(f[0].name),
                                  {"sample": f[0].name, "files": []})
        group["files"].append(f)
    guess = recognize.classify({k: g["sample"] for k, g in groups.items()}, devices,
                               learned or {}, recognize.from_drive(destination, devices, MANIFEST), taught)
    shown, batches = [], {}
    for k in sorted(groups, key=lambda k: (-len(groups[k]["files"]), k)):
        g, found = groups[k], guess[k]
        name, how, options = found["device"], found["how"], found["candidates"]
        if k in assign:
            name, how = assign[k] or None, "assigned" if assign[k] else "skipped"
            if name and name not in by_name:
                raise PayloadError(f"Unknown device: {name}")
        elif device:
            name, how = device, "chosen"
        if name:
            batches.setdefault(name, []).extend(g["files"])
        shown.append({"key": k, "label": recognize.label_for(g["sample"]), "count": len(g["files"]),
                      "bytes": sum(f[1] for f in g["files"]), "device": name, "how": how,
                      "candidates": options, "why": recognize.explain(how, name, options)})
    if override and len(batches) > 1:
        raise PayloadError("A folder name typed by you only works when all files go to one "
                           "device. Clear the name, or send everything to one device.")
    folders = []
    for name, files in batches.items():
        info = plan(source, destination, by_name[name], devices, override,
                    only={f[0] for f in files})
        folders.append({"device": name, "folder": info["folder"], "to": info["to"],
                        "from": info["from"], "number": info["number"], "why": info["why"],
                        "count": len(info["files"]), "bytes": sum(f[1] for f in info["files"]),
                        "skipped": info["skipped"],
                        "only": sorted(str(f[0]) for f in info["files"])})
    # Files of a skipped type or sent nowhere stay on the card.
    left = sum(g["count"] for g in shown) - sum(f["count"] for f in folders)
    return {"groups": shown, "folders": folders, "left": left,
            "unassigned": sum(g["count"] for g in shown if not g["device"] and g["how"] != "skipped"),
            "files": sum(g["count"] for g in shown)}


# ---------------------------------------------------------------- copying

def _drop_cache(f):
    """Ask the OS to forget a file so that verifying reads the drive, not RAM."""
    if hasattr(os, "posix_fadvise"):
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    elif sys.platform == "darwin":
        import fcntl
        fcntl.fcntl(f.fileno(), 48, 1)  # F_NOCACHE


def _flush_to_disk(f):
    f.flush()
    os.fsync(f.fileno())
    if sys.platform == "darwin":
        import fcntl
        try:
            fcntl.fcntl(f.fileno(), 51)  # F_FULLFSYNC: empty the drive's own cache too
        except OSError:
            pass  # not supported on every filesystem


def _open_unbuffered_windows(path):
    """Open for reading with the Windows file cache switched off."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    name = os.path.abspath(path)
    if not name.startswith("\\\\"):
        name = "\\\\?\\" + name  # allow long paths
    # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, NO_BUFFERING | SEQUENTIAL_SCAN
    handle = create(name, 0x80000000, 1, None, 3, 0x20000000 | 0x08000000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return open(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb", buffering=0)


def _copy(src, dst, tick):
    digest = hashlib.sha256()
    with open(src, "rb") as fin, open(dst, "xb") as fout:
        while chunk := fin.read(CHUNK):
            digest.update(chunk)
            fout.write(chunk)
            tick(len(chunk))
        _flush_to_disk(fout)
        _drop_cache(fout)
    try:
        st = os.stat(src)
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))  # keep the shooting date
    except OSError:
        pass  # some drive formats refuse; the data is what matters
    return digest.hexdigest()


def _hash(path, tick):
    digest = hashlib.sha256()
    if sys.platform == "win32":
        f = _open_unbuffered_windows(path)
    else:
        f = open(path, "rb", buffering=0)
        _drop_cache(f)
    # Unbuffered reads need a page-aligned buffer, which mmap provides.
    with f, mmap.mmap(-1, CHUNK) as buffer, memoryview(buffer) as view:
        while n := f.readinto(view):
            with view[:n] as part:
                digest.update(part)
            tick(n)
            if n < CHUNK:
                break  # end of file; another unaligned read would fail on Windows
    return digest.hexdigest()


def _rename(src, dst):
    """Rename, waiting out virus scanners and indexers that briefly hold files on Windows."""
    for attempt in range(20):
        try:
            return os.rename(src, dst)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.5)


def _delete(path):
    try:
        path.unlink()
    except PermissionError:
        # Cameras can mark protected clips read-only, which Windows will not delete.
        mode = path.stat().st_mode
        if mode & stat.S_IWRITE:
            raise
        path.chmod(mode | stat.S_IWRITE)
        path.unlink()


def _sync_dir(path):
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError:
        pass  # not supported on every filesystem
    finally:
        os.close(fd)


def offload(source, destination, device, delete_after=True,
            progress=lambda phase, done, total, name: None,
            cancelled=lambda: False, devices=(), folder="", only=None):
    """Copy a card into a new numbered folder, verify, then clear the card.

    Nothing is deleted unless every file was copied and verified.
    """
    info = plan(source, destination, device, devices, folder, only)
    source, destination, files = info["source"], info["destination"], info["files"]
    if not files:
        raise PayloadError("No footage found on this card.")
    total = sum(f[1] for f in files)
    if total > shutil.disk_usage(destination).free:
        raise PayloadError("Not enough free space on the external drive.")

    number = info["number"]
    final = destination / info["folder"]
    working = final.with_name(final.name + patterns.marker())
    working.mkdir(parents=True)

    def ticker(phase, name):
        def tick(n):
            nonlocal done
            if cancelled():
                raise Cancelled("Cancelled. Nothing was deleted from the card.")
            done += n
            progress(phase, done, total, name)
        return tick

    copied = []
    done = 0
    for (rel, size, mtime), target in zip(files, target_paths(files, device.get("keep_folders"))):
        out = working / target
        out.parent.mkdir(parents=True, exist_ok=True)
        digest = _copy(source / rel, out, ticker("Copying", rel.name))
        copied.append((rel, size, mtime, target, digest))

    done = 0
    for rel, size, mtime, target, digest in copied:
        out = working / target
        if out.stat().st_size != size or _hash(out, ticker("Verifying", rel.name)) != digest:
            raise PayloadError(f"Verification failed for {rel}. Nothing was deleted from the card. "
                               "Check the external drive and cable, then try again.")

    with open(working / MANIFEST, "w", encoding="utf-8", errors="backslashreplace") as f:
        f.write(f"# {final.name}, copied {datetime.now():%Y-%m-%d %H:%M}\n")
        f.writelines(f"{digest}  {target.as_posix()}\n" for *_, target, digest in copied)
        _flush_to_disk(f)

    for folder in {(working / c[3]).parent for c in copied} | {working}:
        _sync_dir(folder)
    _rename(working, final)
    for parent in final.parents:  # a pattern may have made new parent folders
        _sync_dir(parent)
        if parent == destination:
            break

    result = {"folder": str(final), "number": number, "count": len(copied),
              "bytes": total, "deleted": 0, "problems": []}
    if delete_after:
        for i, (rel, size, mtime, *_) in enumerate(copied, 1):
            progress("Clearing card", i, len(copied), rel.name)
            path = source / rel
            try:
                st = path.stat()
                if (st.st_size, st.st_mtime_ns) != (size, mtime):
                    result["problems"].append(f"{rel}: changed during the copy, left on card")
                    continue
                _delete(path)
                result["deleted"] += 1
            except OSError as e:
                result["problems"].append(f"{rel}: could not delete ({e.strerror})")
        if hasattr(os, "sync"):
            os.sync()
    return result
