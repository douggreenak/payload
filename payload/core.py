"""Find cards, copy footage, verify it, and only then delete it from the card."""

import errno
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
from contextlib import contextmanager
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
    ".mp4", ".mov", ".avi", ".mts", ".m2ts", ".crm", ".mxf", ".m4v", ".mkv", ".webm", ".3gp",
    ".insv", ".360", ".braw", ".r3d",
    ".jpg", ".jpeg", ".heic", ".heif", ".hif", ".png", ".tif", ".tiff", ".insp", ".gpr", ".mpo",
    ".dng", ".cr2", ".cr3", ".raw", ".arw", ".nef", ".nrw", ".raf", ".rw2", ".orf", ".pef", ".srw",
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
    "delete_after": False,     # nothing is deleted from a card until the user asks for it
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
        raise PayloadError(f"Could not read the settings file {config_path()} ({e}). "
                           "Delete or rename that file to start with fresh settings.")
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
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(config, indent=2))
        f.flush()
        os.fsync(f.fileno())  # a power cut must not leave an empty settings file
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


def _windows_volume(path):
    """(volume name, whether it is write-protected) for the drive holding path."""
    import ctypes
    name, flags = ctypes.create_unicode_buffer(261), ctypes.c_uint32()
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        os.path.splitdrive(os.path.abspath(path))[0] + "\\", name, 261, None, None,
        ctypes.byref(flags), None, 0)
    return (name.value, bool(flags.value & 0x80000)) if ok else ("", False)


def volume_name(path):
    """What people call a drive: its label, plus the letter on Windows."""
    if sys.platform == "win32":
        letter = os.path.splitdrive(path)[0]
        label = _windows_volume(path)[0]
        return f"{label} ({letter})" if label else letter
    return os.path.basename(path.rstrip("/")) or path


def read_only(path):
    """True if the disk holding path cannot be written: a locked card, or NTFS on a Mac."""
    if sys.platform == "win32":
        return _windows_volume(path)[1]
    try:
        return bool(os.statvfs(path).f_flag & os.ST_RDONLY)
    except OSError:
        return False


def has_card_folders(path):
    return any(os.path.isdir(os.path.join(path, name)) for name in FOOTAGE_DIRS)


def list_volumes(config=None):
    config = config or load_config()
    cards, ignored = words(config.get("card_names")), words(config.get("ignore_names"))
    volumes = []
    for path in _mounted_paths():
        try:
            usage = shutil.disk_usage(path)
            name = volume_name(path)
            has_dcim = os.path.isdir(os.path.join(path, "DCIM"))
        except OSError:
            continue  # empty card reader slot, or no permission
        if not usage.total or any(w in name.lower() for w in ignored):
            continue
        volumes.append({"path": path, "name": name, "free": usage.free, "total": usage.total,
                        "card": has_dcim or any(w in name.lower() for w in cards)})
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
        raise PayloadError(f"The card is not plugged in, or its folder is gone: {source}. Put it in, or choose another under “Copy from”.")
    if not destination.is_dir():
        raise PayloadError(f"The external drive is not plugged in, or its folder is gone: {destination}. Plug it in, or choose another under “Copy to”.")
    source, destination = source.resolve(), destination.resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise PayloadError("“Copy from” and “Copy to” are the same place, or one is inside the other. Choose the external drive under “Copy to”.")
    if same_volume(source, destination):
        raise PayloadError("“Copy from” and “Copy to” are on the same drive. "
                           "Choose a folder on the external drive.")
    if on_system_drive(source):
        raise PayloadError("That card location is on this computer's own disk. Choose the SD card.")
    if looks_like_footage_drive(source):
        raise PayloadError("That card location already holds Payload folders, so it looks like "
                           "your footage drive. Check that the card and drive are not swapped.")
    return source, destination


# ---------------------------------------------------------------- planning

def scan(source, others=None):
    """Return [(relative_path, size, mtime_ns)] for the footage on a card.

    others: a list that collects the names of files that are not footage. Those are
    never copied or deleted.
    """
    def fail(error):
        raise PayloadError(f"Could not read the card: {reason(error)}")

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
                try:
                    st = path.stat()
                except OSError as e:
                    fail(e)
                files.append((rel, st.st_size, st.st_mtime_ns))
            elif others is not None:
                others.append(name)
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


def plan_folder(destination, device, when, devices=(), override="", taken=()):
    """Choose the new folder: (relative path, number or None, why this name).

    taken: folders already promised to other devices in the same offload, lower case.
    """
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
        if relative.lower() not in taken and not (
                final.exists() or final.with_name(final.name + patterns.marker()).exists()):
            break
    return relative, number, why


def common_folder(source, files):
    """The deepest card folder that holds all the files."""
    parents = [os.path.join(*f[0].parent.parts) if f[0].parent.parts else "." for f in files]
    return str(source / os.path.commonpath(parents)) if files else str(source)


def plan_batch(destination, everything, device, devices=(), override="", taken=()):
    """Plan one device's new folder. everything: scan() results that belong to it."""
    skipped = skip_types(device)
    files = [f for f in everything if f[0].suffix.lower() not in skipped]
    # Name folders by when the footage was shot, not when it was copied.
    when = datetime.fromtimestamp(min(f[2] for f in files) / 1e9) if files else datetime.now()
    relative, number, why = plan_folder(destination, device, when, devices, override, taken)
    return {"device": device["name"], "files": files, "skipped": len(everything) - len(files),
            "folder": relative, "to": str(destination / relative), "number": number, "why": why,
            "count": len(files), "bytes": sum(f[1] for f in files),
            "keep_folders": bool(device.get("keep_folders"))}


def copies_on_drive(destination, files, limit=50000):
    """Which files already seem to be on the drive (same name and size).

    Returns (how many, [folders they are in]). A hint for the user, never used to skip
    or delete anything.
    """
    wanted = {}
    for rel, size, _ in files:
        wanted.setdefault(rel.name.lower(), set()).add(size)
    seen, places = set(), {}
    queue = [(str(destination), "", 0)]
    while queue and limit > 0:
        path, relative, depth = queue.pop(0)
        try:
            with os.scandir(path) as entries:
                for e in entries:
                    limit -= 1
                    if e.name.startswith(".") or e.name.lower() in SKIP_DIRS:
                        continue
                    if e.is_dir(follow_symlinks=False):
                        # An unfinished folder's files were never verified.
                        if depth < 6 and patterns.strip_marker(e.name) == e.name:
                            queue.append((e.path, f"{relative}/{e.name}" if relative else e.name,
                                          depth + 1))
                    elif e.name.lower() in wanted and e.stat().st_size in wanted[e.name.lower()]:
                        seen.add((e.name.lower(), e.stat().st_size))
                        places[relative or "."] = places.get(relative or ".", 0) + 1
        except OSError:
            continue
    count = sum((rel.name.lower(), size) in seen for rel, size, _ in files)
    return count, sorted(places, key=lambda p: -places[p])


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
    groups, others = {}, []
    everything = scan(source, others)
    for f in everything:
        group = groups.setdefault(recognize.key(f[0].name),
                                  {"sample": f[0].name, "files": []})
        group["files"].append(f)
    guess = recognize.classify({k: g["sample"] for k, g in groups.items()}, devices,
                               learned or {}, recognize.from_drive(destination, devices, MANIFEST), taught)
    # Naming the device for DJI_####.MP4 settles an unknown DJI_####.JPG beside it too.
    told = {}
    for k, name in assign.items():
        if name and k in groups:
            told.setdefault(k.split("|", 1)[0], set()).add(name)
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
        elif how == "none" and len(same := told.get(k.split("|", 1)[0], ())) == 1:
            name, how = next(iter(same)), "alike"
        if name:
            batches.setdefault(name, []).extend(g["files"])
        shown.append({"key": k, "label": recognize.label_for(g["sample"]), "count": len(g["files"]),
                      "bytes": sum(f[1] for f in g["files"]), "device": name, "how": how,
                      "candidates": options, "why": recognize.explain(how, name, options)})
    if override and len(batches) > 1:
        raise PayloadError("A folder name typed by you only works when all files go to one "
                           "device. Clear the name in Settings, or send everything to one device.")
    folders, taken = [], set()
    for name, files in batches.items():
        info = plan_batch(destination, files, by_name[name], devices, override, taken)
        taken.add(info["folder"].lower())
        if info["count"]:  # otherwise every one of its files is a type to leave behind
            folders.append(info)
    copying = [f for b in folders for f in b["files"]]
    fingerprint = json.dumps([str(source), str(destination),
                              [[b["folder"], [[str(r), n, t] for r, n, t in b["files"]]]
                               for b in folders]])
    return {"source": source, "destination": destination, "groups": shown, "folders": folders,
            "from": common_folder(source, copying),
            "count": len(copying), "bytes": sum(f[1] for f in copying),
            "left": len(everything) - len(copying), "others": others,
            "unassigned": sum(g["count"] for g in shown if not g["device"] and g["how"] != "skipped"),
            "files": len(everything),
            "token": hashlib.sha256(fingerprint.encode()).hexdigest()}


# ---------------------------------------------------------------- copying

def reason(error):
    """An operating system error in words that say what to do about it."""
    code = getattr(error, "errno", None)
    if code == errno.ENOSPC:
        return "the external drive is full."
    if code == errno.EFBIG:
        return ("the file is too big for the external drive's format. FAT32 cannot hold files "
                "over 4 GB; exFAT can.")
    if code == errno.EROFS:
        return "that disk is read-only."
    if code in (errno.EACCES, errno.EPERM):
        if sys.platform == "darwin":
            return ("macOS did not allow it. Open System Settings → Privacy & Security → Files and "
                    "Folders, and let Payload use removable volumes.")
        return "this computer did not allow it. The disk may be locked or read-only."
    if code in (errno.EIO, errno.ENODEV, errno.ENXIO, errno.ENOENT, errno.EINVAL):
        return (f"the card or the drive stopped responding ({error.strerror}). "
                "Check that both are plugged in.")
    return f"{getattr(error, 'strerror', None) or error}."


@contextmanager
def _doing(what):
    try:
        yield
    except OSError as e:
        raise PayloadError(f"{what}: {reason(e)}") from e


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
    reading = f"Could not read {src.name} from the card"
    writing = f"Could not write {src.name} to the external drive"
    with _doing(reading):
        fin = open(src, "rb")
    with fin, _doing(writing), open(dst, "xb") as fout:
        while True:
            with _doing(reading):
                chunk = fin.read(CHUNK)
            if not chunk:
                break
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


def _copy_batch(source, destination, batch, step):
    """Copy one device's files into its new folder and verify them.

    step(phase, name) returns a function to call with each number of bytes handled.
    Returns [(card path, size, mtime, path of the verified copy)].
    """
    files, final = batch["files"], destination / batch["folder"]
    working = final.with_name(final.name + patterns.marker())
    if final.exists() or working.exists():
        raise PayloadError(f"“{batch['folder']}” already exists on the drive.")
    with _doing("Could not make a folder on the external drive"):
        working.mkdir(parents=True)
    batch["working"] = working

    copied = []
    for (rel, size, mtime), target in zip(files, target_paths(files, batch["keep_folders"])):
        out = working / target
        with _doing("Could not make a folder on the external drive"):
            out.parent.mkdir(parents=True, exist_ok=True)
        copied.append((rel, size, mtime, target, _copy(source / rel, out, step("Copying", rel.name))))

    for rel, size, mtime, target, digest in copied:
        out = working / target
        with _doing(f"Could not read back the copy of {rel.name}"):
            same = out.stat().st_size == size and _hash(out, step("Verifying", rel.name)) == digest
        if not same:
            raise PayloadError(f"The copy of {rel} does not match the original. Check the external "
                               "drive and its cable, then try again.")

    with _doing("Could not finish the folder on the external drive"):
        with open(working / MANIFEST, "w", encoding="utf-8", errors="backslashreplace") as f:
            f.write(f"# {final.name}, copied {datetime.now():%Y-%m-%d %H:%M}\n")
            f.writelines(f"{digest}  {target.as_posix()}\n" for *_, target, digest in copied)
            _flush_to_disk(f)
        for folder in {(working / c[3]).parent for c in copied} | {working}:
            _sync_dir(folder)
        _rename(working, final)
        batch["working"] = None
        for parent in final.parents:  # a pattern may have made new parent folders
            _sync_dir(parent)
            if parent == destination:
                break
    return [(rel, size, mtime, final / target) for rel, size, mtime, target, _ in copied]


def _clear_card(source, copied, progress, cancelled, result):
    """Delete the verified files from the card, one at a time, re-checking each."""
    for i, (rel, size, mtime, copy) in enumerate(copied, 1):
        if cancelled():
            result["stopped"] = True
            break
        progress("Clearing card", i, len(copied), rel.name, i, len(copied))
        path = source / rel
        try:
            if not copy.is_file() or copy.stat().st_size != size:
                result["problems"].append(f"{rel}: its copy is no longer on the external drive, "
                                          "left on the card")
                continue
            st = path.stat()
            if (st.st_size, st.st_mtime_ns) != (size, mtime):
                result["problems"].append(f"{rel}: changed during the copy, left on the card")
                continue
            _delete(path)
            result["deleted"] += 1
        except OSError as e:
            result["problems"].append(f"{rel}: could not delete ({e.strerror})")
    if hasattr(os, "sync"):
        os.sync()


def run(source, destination, batches, delete_after=False,
        progress=lambda phase, done, total, name, index, count: None, cancelled=lambda: False):
    """Do what plan_all() planned: copy and verify every batch, then clear the card.

    The card is not touched until every file of every batch has a verified copy. If
    anything stops the copy, the error says so and says what is on the drive.
    """
    count = sum(len(b["files"]) for b in batches)
    size = sum(f[1] for b in batches for f in b["files"])
    if not count:
        raise PayloadError("No photos or videos to copy on this card.")
    done, seen, finished, copied = 0, {"Copying": 0, "Verifying": 0}, [], []

    def step(phase, name):
        seen[phase] += 1
        index = seen[phase]

        def tick(n):
            nonlocal done
            if cancelled():
                raise Cancelled("Stopped.")
            done += n
            progress(phase, done, 2 * size, name, index, count)
        tick(0)
        return tick

    batch = None
    try:
        with _doing("Could not read the external drive"):
            if size > shutil.disk_usage(destination).free:
                raise PayloadError("Not enough free space on the external drive.")
        for batch in batches:
            copied += _copy_batch(source, destination, batch, step)
            finished.append(batch["folder"])
    except PayloadError as e:
        text = f"{e} Nothing was deleted from the card."
        if finished:
            text += f" Finished and checked before this: {', '.join(finished)}."
        if batch and batch.get("working"):
            text += (f" The unfinished folder “{batch['working'].name}” is still on the external "
                     "drive. You can delete it.")
        raise type(e)(text) from e

    result = {"folder": ", ".join(str(destination / b["folder"]) for b in batches),
              "folders": [str(destination / b["folder"]) for b in batches],
              "number": batches[0]["number"] if len(batches) == 1 else None,
              "count": count, "bytes": size, "deleted": 0, "problems": [], "stopped": False}
    if delete_after:
        _clear_card(source, copied, progress, cancelled, result)
    return result
