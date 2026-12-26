"""The engine behind every Payload app.

The GTK app calls Engine directly. The Mac and Windows apps run it as a child
process and exchange one JSON object per line over stdin/stdout, so nothing ever
opens a network port.

    request   {"id": 1, "cmd": "preview", "source": "...", "device": "Canon"}
    reply     {"id": 1, "ok": {...}}   or   {"id": 1, "error": "..."}
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

from payload import __version__, core, learn, patterns, recognize, updater


def size_text(n):
    if n >= 1e12:
        return f"{n / 1e12:.2f} TB"
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def files_text(n):
    return "1 file" if n == 1 else f"{n:,} files"


def some(names, limit=3):
    """The first few names, and how many more there are."""
    names = list(names)
    text = ", ".join(names[:limit])
    return text + (f" and {len(names) - limit:,} more" if len(names) > limit else "")


def done_message(result, asked_to_delete, left=0):
    """What happened, in full: where the files are and what was deleted."""
    count, deleted = result["count"], result["deleted"]
    lines = [f"Done. {files_text(count)} copied and checked.", *result["folders"]]
    if not asked_to_delete:
        lines.append("Nothing was deleted from the card.")
    elif result["stopped"]:
        lines.append(f"You stopped the deleting: {files_text(deleted)} deleted from the card, "
                     f"{count - deleted:,} still on it.")
    else:
        lines.append(f"{files_text(deleted)} deleted from the card.")
    if left:
        lines.append(f"{files_text(left)} you left out {'is' if left == 1 else 'are'} still on the card.")
    if problems := result["problems"]:
        lines.append(f"Please check {files_text(len(problems)) if len(problems) > 1 else 'this'}: "
                     + "; ".join(problems[:3])
                     + (f"; and {len(problems) - 3:,} more" if len(problems) > 3 else ""))
    lines.append("Eject the card before you take it out.")
    return "\n".join(lines)


def time_left(seconds):
    if seconds < 60:
        return "less than a minute left"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"about {minutes} min left"
    return f"about {minutes // 60} h {minutes % 60} min left"


@contextmanager
def keep_awake():
    """Stop the computer going to sleep in the middle of a copy. (The GTK app asks GNOME.)"""
    helper = None
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # until this thread ends it
    elif sys.platform == "darwin":
        try:
            helper = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        except OSError:
            pass
    try:
        yield
    finally:
        if helper:
            helper.terminate()
            helper.wait()
        if sys.platform == "win32":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


class Engine:
    def __init__(self, app_pid=None):
        self.app_pid = app_pid or os.getpid()  # the app that an update has to wait for
        self.update = {"state": "idle", "id": 0, "manual": False}
        self.updating = False  # downloading or installing: a copy has to wait
        self.checking = False  # only asking GitHub: a copy may start
        self.release = None
        self.lock = threading.Lock()
        self.cancel_requested = threading.Event()
        self.job = {"state": "idle"}
        self.worker = None

    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def state(self):
        config = core.load_config()
        volumes = core.list_volumes(config)
        for v in volumes:
            # The drive being copied to is never the card, even with a DCIM folder on it.
            v["drive"] = self._on_volume(config["destination"], v["path"])
            v["card"] = v["card"] and not v["drive"]
            v["label"] = (f"{v['name']} · camera card" if v["card"]
                          else f"{v['name']} · {size_text(v['free'])} free")
        job = self.job
        if job["state"] == "running" and self.cancel_requested.is_set():
            job = {**job, "phase": "Stopping…", "file": ""}
        return {"version": __version__, "config": config, "volumes": volumes,
                "job": job, "templates": core.TEMPLATES,
                "update": self.update}

    @staticmethod
    def _on_volume(folder, volume):
        try:
            return bool(folder) and core.same_volume(folder, volume)
        except OSError:
            return False

    def save(self, destination, delete_after, devices, marker=None, card_names=None,
             ignore_names=None, check_updates=None):
        with self.lock:
            if self.busy():
                raise core.PayloadError("Wait for the current copy to finish.")
            old = core.load_config()
            # "was" is the name a device had before it was edited: what Payload has
            # learned about it moves to the new name.
            was = [d.get("was") for d in devices]
            devices = [self._tidy(d) for d in devices]
            if len({d["name"].lower() for d in devices}) != len(devices):
                raise core.PayloadError("Two devices have the same name.")
            renamed = {w: d["name"] for w, d in zip(was, devices) if w and w != d["name"]}
            for key in ("learned", "taught"):
                old[key] = {renamed.get(n, n): keys for n, keys in old[key].items()
                            if n in renamed or n not in renamed.values()}
            pick = lambda new, key: old[key] if new is None else " ".join(str(new).split())
            core.save_config({"destination": str(destination).strip(),
                              "delete_after": bool(delete_after), "devices": devices,
                              "marker": core.clean_marker(pick(marker, "marker")),
                              "card_names": pick(card_names, "card_names"),
                              "ignore_names": pick(ignore_names, "ignore_names"),
                              "learned": old["learned"], "taught": old["taught"],
                              "check_updates": old["check_updates"] if check_updates is None
                              else bool(check_updates)})
        return {}

    def _tidy(self, device):
        name = core.clean_name(device["name"])
        try:
            pattern = patterns.check(device.get("pattern", ""))
        except ValueError as e:
            raise core.PayloadError(f"{name}: {e}")
        return {"name": name, "next": max(1, int(device.get("next") or 1)), "pattern": pattern,
                "skip": " ".join(str(device.get("skip", "")).split()),
                "keep_folders": bool(device.get("keep_folders")),
                "recognise": " ".join(str(device.get("recognise", "")).split())}

    def add_device(self, name):
        """Add one device by name, from the "New device…" choice in the map."""
        with self.lock:
            if self.busy():
                raise core.PayloadError("Wait for the current copy to finish.")
            config = core.load_config()
            name = core.clean_name(name)
            if name.casefold() in {d["name"].casefold() for d in config["devices"]}:
                raise core.PayloadError(f"You already have a device called {name}.")
            config["devices"].append({**core.DEVICE_DEFAULTS, "name": name})
            core.save_config(config)
        return {"name": name}

    def found(self):
        """Describe the naming styles already on the drive, for the device editor."""
        destination = core.load_config()["destination"]
        styles = []
        if destination and os.path.isdir(destination):
            styles = patterns.styles(patterns.folders(destination, core.MANIFEST))
        if not styles:
            return {"text": "No numbered folders found on the external drive yet."}
        return {"text": "Already on the drive: "
                        + ", ".join(f"{style} (up to {n})" for style, n in styles)}

    def learn_scan(self, folder):
        """Suggest a device for each kind of file name found under a folder."""
        return learn.scan(folder, core.load_config())

    def learn_apply(self, folder, rows):
        with self.lock:
            if self.busy():
                raise core.PayloadError("Wait for the current copy to finish.")
            config = core.load_config()
            message = learn.apply(config, folder, rows)
            core.save_config(config)
        return {"message": message}

    def _plan(self, config, source, device, folder, assign):
        return core.plan_all(source, config["destination"], config["devices"], device or "",
                             assign or {}, config["learned"], folder, config["taught"])

    def preview(self, source, device="", folder="", assign=None):
        """Describe an offload before it happens. Nothing is changed.

        text      what would be copied, from where, to where; or what is missing
        warning   things the user should notice first, or ""
        keep / delete   {"fate", "button"}: what each choice does to the card
        confirm   the question to ask before an offload that deletes
        """
        config = core.load_config()
        destination = config["destination"]
        blank = {"flow": {"groups": [], "folders": [], "left": 0, "unassigned": 0}, "count": 0,
                 "bytes": 0, "skipped": 0, "ready": False, "folder": "", "to": "", "from": "",
                 "why": "", "warning": "", "token": "", "confirm": None,
                 "keep": {"fate": "Nothing will be deleted from the card.", "button": "Copy"},
                 "delete": {"fate": "Files will be deleted from the card, but only after every copy "
                                    "has been checked.", "button": "Copy, then delete from card…"}}
        if not source or not destination:
            return {**blank, "text": "Choose the external drive to copy to." if source
                    else "Put in an SD card." if destination
                    else "Put in an SD card, and choose the external drive to copy to."}
        flow = self._plan(config, source, device, folder, assign)
        count, left, total = flow["count"], flow["left"], flow["bytes"]
        # The list of every file path stays inside the engine; a card can hold thousands.
        folders = [{k: f[k] for k in ("device", "folder", "to", "number", "why", "count", "bytes",
                                      "skipped")} for f in flow["folders"]]
        info = {**blank, "count": count, "bytes": total, "skipped": left, "token": flow["token"],
                "from": flow["from"], "why": folders[0]["why"] if len(folders) == 1 else "",
                "folder": "; ".join(f["folder"] for f in folders),
                "to": "; ".join(f["to"] for f in folders),
                "flow": {"groups": flow["groups"], "folders": folders, "left": left,
                         "unassigned": flow["unassigned"]}}
        warnings, stop = self._warnings(config, source, flow)
        info["warning"] = "\n".join(warnings)
        others = ""
        if n := len(flow["others"]):
            others = (f"\nNot copied and not deleted, because {'it is not a photo or video' if n == 1 else 'they are not photos or videos'}: "
                      f"{some(flow['others'])}.")
        if not flow["files"]:
            info["text"] = "There are no photos or videos on this card."
        elif flow["unassigned"]:
            info["text"] = (f"Payload does not know what recorded {files_text(flow['unassigned'])}. "
                            "Under “Where the files go”, "
                            + ("choose a device for each group marked in yellow, or “Leave on card”."
                               if config["devices"] else
                               "open “Choose a device…” and pick “New device…” to name it."))
            if len(config["devices"]) > 1:
                info["text"] += " Or pick one device at the top for the whole card."
        elif not count:
            info["text"] = "Everything is set to stay on the card, so there is nothing to copy."
        else:
            lines = [f"{files_text(count)} ({size_text(total)})", f"From: {info['from']}"]
            for f in folders:
                lines.append(f"To: {f['to']}" if len(folders) == 1
                             else f"{f['device']}: {files_text(f['count'])} to {f['to']}")
            if info["why"]:
                lines.append(info["why"])
            info["text"] = "\n".join(lines)
            info["ready"] = not stop
            rest = (f" The other {'file' if left == 1 else files_text(left)} will stay on it."
                    if left else "")
            these = files_text(count)
            info["keep"] = {"button": f"Copy {these}",
                            "fate": "Nothing will be deleted. " + ("The file stays" if count + left == 1 else
                                                                   f"All {count + left:,} files stay")
                                    + " on the card."}
            info["delete"] = {"button": f"Copy {these}, then delete from card…",
                              "fate": f"{these} will be deleted from the card, but only after every "
                                      f"copy has been checked.{rest}"}
            # "DJI_CARD (E:)" says more than "E:\\".
            card = (core.volume_name(source) if sys.platform == "win32" and len(str(source)) <= 3
                    else source)
            where = "\n".join(f"    {f['to']}  ({files_text(f['count'])})" for f in folders)
            info["confirm"] = {
                "title": f"Delete {these} from the card after copying?",
                "body": f"1. Copy {these} ({size_text(total)}) to:\n{where}\n"
                        "2. Check every copy against the original.\n"
                        f"3. Delete {'that file' if count == 1 else f'those {count:,} files'} from "
                        f"{card}. This cannot be undone.{rest}\n\n"
                        "If any copy fails its check, nothing is deleted."}
        info["text"] += others
        return info

    def _warnings(self, config, source, flow):
        """Things to point out before a copy, and whether they rule it out."""
        warnings, stop, count = [], False, flow["count"]
        free = shutil.disk_usage(flow["destination"]).free
        if core.read_only(flow["destination"]):
            stop = True
            warnings.append("The external drive is read-only on this computer, so nothing can be "
                            "copied to it." + (" Macs cannot write to NTFS drives; exFAT works everywhere."
                                               if sys.platform == "darwin" else ""))
        elif flow["bytes"] > free:
            stop = True
            warnings.append(f"Not enough space on the external drive: this needs "
                            f"{size_text(flow['bytes'])} and {size_text(free)} is free.")
        if core.on_system_drive(flow["destination"]):
            warnings.append("The folder you are copying to is on this computer's own disk, not on an "
                            "external drive.")
        name = core.volume_name(source).lower()
        if flow["files"] and not core.has_card_folders(source) and not any(
                w in name for w in core.words(config["card_names"])):
            warnings.append("This does not look like a camera card (it has no DCIM folder). Make "
                            "sure it is not a drive you keep footage on.")
        if count and core.read_only(source):
            warnings.append("This card is locked (look for the switch on its side). Payload can copy "
                            "it but cannot delete anything from it.")
        if count:
            files = [f for b in flow["folders"] for f in b["files"]]
            already, places = core.copies_on_drive(flow["destination"], files)
            if already:
                which = ("This file seems" if count == 1 else "All of these files seem" if already == count
                         else f"{already:,} of these {count:,} files {'seems' if already == 1 else 'seem'}")
                warnings.append(f"{which} to be on the drive already, in {some(places)} (same name "
                                "and size). Copying makes another copy in a new folder.")
        return warnings, stop

    def start(self, source, device="", folder="", assign=None, delete=None, token=None):
        """Begin an offload.

        delete  whether to clear the card afterwards; the saved setting if not given
        token   from the preview the user was looking at. If the card or drive has changed
                since, nothing starts.
        """
        with self.lock:
            if self.busy():
                raise core.PayloadError("A copy is already running.")
            if self.updating:
                raise core.PayloadError("Payload is installing an update. Wait a moment.")
            config = core.load_config()
            flow = self._plan(config, source, device, folder, assign)
            if token is not None and token != flow["token"]:
                raise core.PayloadError("The card or the drive has changed since this was worked out, so "
                                        "nothing was copied. Look over the new plan and try again.")
            if flow["unassigned"]:
                raise core.PayloadError("Choose a device for every group marked in yellow first.")
            if not flow["folders"]:
                raise core.PayloadError("There are no photos or videos to copy on this card.")
            delete = config["delete_after"] if delete is None else bool(delete)
            self.cancel_requested.clear()
            self.job = {"state": "running", "phase": "Starting", "done": 0, "total": 1, "file": "",
                        "note": self.UNTOUCHED, "closing": self.CLOSING}
            self.worker = threading.Thread(target=self._offload, args=(config, flow, delete))
            self.worker.start()
        return {}

    UNTOUCHED = "Nothing has been deleted from the card. Do not unplug the card or the drive."
    CLOSING = ("Nothing has been deleted from the card. The unfinished folder will stay on the "
               "external drive, and you can delete it.")

    def _progress(self, phase, done, total, name, index, count):
        note, closing = self.UNTOUCHED, self.CLOSING
        if phase == "Clearing card":
            text = f"Deleting {index:,} of {count:,} from the card:"
            note = ("Every file is copied and checked, and is now being deleted from the card. "
                    "Cancel to keep the rest on it.")
            closing = ("Every file is already copied and checked. Files that have not been deleted yet "
                       "will stay on the card.")
        else:
            text = (f"Copying {index:,} of {count:,}:" if phase == "Copying"
                    else f"Checking copy {index:,} of {count:,}:")
            spent = time.monotonic() - self.began
            if spent > 5 and done:
                note += f"\n{time_left(spent * (total - done) / done).capitalize()}."
        self.job = {"state": "running", "phase": text, "done": done, "total": total or 1,
                    "file": name, "note": note, "closing": closing}

    def _offload(self, config, flow, delete):
        self.began = time.monotonic()
        try:
            with keep_awake():
                result = core.run(flow["source"], flow["destination"], flow["folders"], delete,
                                  self._progress, self.cancel_requested.is_set)
        except core.PayloadError as e:
            self.job = {"state": "error", "message": str(e)}
            return
        except Exception as e:
            self.job = {"state": "error", "message": f"Something went wrong: {e}. Compare the card and "
                                                     "the external drive before trying again."}
            return
        self._remember(config, flow, result)
        result["open"] = (result["folders"][0] if len(result["folders"]) == 1
                          else str(flow["destination"]))
        self.job = {"state": "done", "result": result,
                    "message": done_message(result, delete, flow["left"])}

    def _remember(self, config, flow, result):
        devices = {d["name"]: d for d in config["devices"]}
        for batch in flow["folders"]:
            name = batch["device"]
            # Remember the number so it is not reused on a different external drive.
            if batch["number"] is not None:  # not a name typed by hand
                devices[name]["next"] = batch["number"] + 1
            keys = {g["key"] for g in flow["groups"] if g["device"] == name}
            recognize.remember(config["learned"], name, keys)
            # Sending files somewhere other than what was taught takes that lesson back.
            for other, taught in config["taught"].items():
                if other != name:
                    config["taught"][other] = [k for k in taught if k not in keys]
        try:
            core.save_config(config)
        except OSError as e:
            result["problems"].append(f"Could not save the folder number: {e}")

    # ---------------------------------------------------------------- updates

    def _set_update(self, **fields):
        self.update = {**self.update, **fields}

    def update_check(self, manual=False):
        """Look for a newer release in the background. The result shows up in state()."""
        with self.lock:
            if self.busy() or self.updating or self.checking or updater.disabled():
                if manual and updater.disabled():
                    self._set_update(state="error", manual=True, id=self.update["id"] + 1,
                                     message="Update checks are switched off.")
                return {}
            if not manual and not core.load_config()["check_updates"]:
                return {}
            self.checking = True
            self._set_update(state="checking", manual=bool(manual))
        threading.Thread(target=self._check, daemon=True).start()
        return {}

    def _check(self):
        try:
            found = updater.check()
            fields = ({"state": "none", "message": f"Payload {__version__} is the latest version."}
                      if not found else
                      {"state": "available", "version": found["version"], "notes": found["notes"]})
            self.release = found
        except updater.UpdateError as e:
            fields = {"state": "error", "message": str(e)}
        self.checking = False
        self._set_update(id=self.update["id"] + 1, **fields)

    def update_install(self):
        with self.lock:
            if self.busy():
                raise core.PayloadError("Wait for the current copy to finish.")
            if self.updating:
                raise core.PayloadError("The update is already being installed.")
            if self.update["state"] != "available" or not self.release:
                raise core.PayloadError("There is no update to install.")
            self.updating = True
            self._set_update(state="downloading", done=0, message="")
        threading.Thread(target=self._install, daemon=True).start()
        return {}

    def _install(self):
        folder = updater.work_folder()
        keep = False
        try:
            def progress(done, total):
                self._set_update(done=done / total if total else 0)
            path = updater.download(self.release, folder, progress)
            self._set_update(state="installing", done=1)
            finish = updater.prepare(path, folder)
            keep = sys.platform == "win32"  # the setup program is run after the app quits
            finish(self.app_pid)
            self._set_update(state="ready", id=self.update["id"] + 1, manual=True)
        except updater.UpdateError as e:
            self._set_update(state="error", id=self.update["id"] + 1, manual=True, message=str(e))
        except Exception as e:
            self._set_update(state="error", id=self.update["id"] + 1, manual=True,
                             message=f"Could not install the update: {e}")
        finally:
            if not keep:
                shutil.rmtree(folder, ignore_errors=True)
            self.updating = self.update["state"] == "ready"

    def cancel(self):
        self.cancel_requested.set()
        return {}

    def close(self):
        """The app is gone: stop copying (nothing gets deleted) and wait."""
        self.cancel_requested.set()
        if self.worker:
            self.worker.join()


COMMANDS = {"state", "save", "preview", "start", "cancel", "found", "update_check",
            "update_install", "learn_scan", "learn_apply", "add_device"}


def serve(lines, out):
    engine = Engine(app_pid=os.getppid())
    try:
        for line in lines:
            request_id = None
            try:
                request = json.loads(line.decode("utf-8-sig"))
                request_id = request.pop("id", None)
                command = request.pop("cmd", None)
                if command not in COMMANDS:
                    raise core.PayloadError(f"Unknown command: {command}")
                reply = {"id": request_id, "ok": getattr(engine, command)(**request)}
            except Exception as e:
                reply = {"id": request_id, "error": str(e)}
            out.write(json.dumps(reply) + "\n")  # ASCII only, so no encoding surprises
            out.flush()
    finally:
        engine.close()


def main():
    if "--version" in sys.argv:
        print(__version__)
    else:
        serve(sys.stdin.buffer, sys.stdout)


if __name__ == "__main__":
    main()
