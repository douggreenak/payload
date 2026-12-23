"""The engine behind every Payload app.

The GTK app calls Engine directly. The Mac and Windows apps run it as a child
process and exchange one JSON object per line over stdin/stdout, so nothing ever
opens a network port.

    request   {"id": 1, "cmd": "preview", "source": "...", "device": "Canon"}
    reply     {"id": 1, "ok": {...}}   or   {"id": 1, "error": "..."}
"""

import json
import os
import sys
import threading

import shutil
from pathlib import Path

from payload import __version__, core, learn, patterns, recognize, updater


def size_text(n):
    if n >= 1e12:
        return f"{n / 1e12:.2f} TB"
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def files_text(n):
    return "1 file" if n == 1 else f"{n:,} files"


def done_message(result):
    text = f"Done. {files_text(result['count'])} copied and verified into {result['folder']}. "
    text += (f"{result['deleted']} deleted from the card. " if result["deleted"]
             else "The card was not changed. ")
    text += "Eject the card before removing it."
    if result["problems"]:
        text += " Check these: " + "; ".join(result["problems"])
    return text


class Engine:
    def __init__(self, app_pid=None):
        self.app_pid = app_pid or os.getpid()  # the app that an update has to wait for
        self.update = {"state": "idle", "id": 0, "manual": False}
        self.updating = False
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
            name = os.path.basename(v["path"].rstrip("/\\")) or v["path"]
            v["label"] = f"{name} · {size_text(v['free'])} free"
        return {"version": __version__, "config": config, "volumes": volumes,
                "job": self.job, "templates": core.TEMPLATES,
                "update": self.update}

    def save(self, destination, delete_after, devices, marker=None, card_names=None,
             ignore_names=None, check_updates=None):
        with self.lock:
            if self.busy():
                raise core.PayloadError("Wait for the current copy to finish.")
            devices = [self._tidy(d) for d in devices]
            if len({d["name"].lower() for d in devices}) != len(devices):
                raise core.PayloadError("Two devices have the same name.")
            old = core.load_config()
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
        config = core.load_config()
        if not config["devices"]:
            raise core.PayloadError("Press Learn, or add a device in Settings.")
        flow = self._plan(config, source, device, folder, assign)
        count = sum(f["count"] for f in flow["folders"])
        # The list of every file path stays inside the engine; a card can hold thousands.
        folders = [{k: v for k, v in f.items() if k != "only"} for f in flow["folders"]]
        info = {"flow": {"groups": flow["groups"], "folders": folders, "left": flow["left"],
                         "unassigned": flow["unassigned"]},
                "count": count, "bytes": sum(f["bytes"] for f in flow["folders"]),
                "skipped": flow["left"], "ready": bool(count) and not flow["unassigned"]}
        info["folder"] = "; ".join(f["folder"] for f in folders)
        info["to"] = "; ".join(f["to"] for f in folders)
        info["from"] = folders[0]["from"] if folders else str(source)
        info["why"] = folders[0]["why"] if len(folders) == 1 else ""
        if not flow["files"]:
            info["text"] = "No footage found on this card."
        elif flow["unassigned"]:
            info["text"] = (f"{files_text(flow['unassigned'])} not recognised yet. "
                            "Choose a device for them below, or pick a device above to send "
                            "everything there.")
        elif not count:
            info["text"] = "Nothing is set to be copied."
        else:
            they = "It" if count == 1 else "They"
            fate = (f"{they} will be deleted from the card once verified." if config["delete_after"]
                    else f"{they} will stay on the card.")
            lines = [f"{files_text(count)} ({size_text(info['bytes'])})", f"From: {info['from']}"]
            for f in folders:
                where = f"To: {f['to']}"
                lines.append(where if len(folders) == 1
                             else f"{f['device']}: {files_text(f['count'])} to {f['to']}")
            if info["why"]:
                lines.append(info["why"])
            lines.append(fate)
            if flow["left"]:
                lines.append(f"{files_text(flow['left'])} will stay on the card.")
            info["text"] = "\n".join(lines)
        if not count:
            info["ready"] = False
        return info

    def start(self, source, device="", folder="", assign=None):
        with self.lock:
            if self.busy():
                raise core.PayloadError("A copy is already running.")
            if self.updating:
                raise core.PayloadError("Payload is installing an update. Wait a moment.")
            config = core.load_config()
            flow = self._plan(config, source, device, folder, assign)
            if flow["unassigned"]:
                raise core.PayloadError("Some files are not assigned to a device yet.")
            if not flow["folders"]:
                raise core.PayloadError("No footage found on this card.")
            self.cancel_requested.clear()
            self.job = {"state": "running", "phase": "Starting", "done": 0, "total": 1, "file": ""}
            self.worker = threading.Thread(target=self._offload,
                                           args=(source, config, flow, folder))
            self.worker.start()
        return {}

    def _offload(self, source, config, flow, folder):
        names = {d["name"]: d for d in config["devices"]}
        results, steps = [], len(flow["folders"])

        try:
            for step, batch in enumerate(flow["folders"], 1):
                device = names[batch["device"]]

                def progress(phase, done, total, name, step=step, device=device):
                    where = f" ({device['name']}, {step} of {steps})" if steps > 1 else ""
                    self.job = {"state": "running", "phase": phase + where, "done": done,
                                "total": total or 1, "file": name}
                result = core.offload(source, config["destination"], device, config["delete_after"],
                                      progress, self.cancel_requested.is_set, config["devices"],
                                      folder, only={Path(p) for p in batch["only"]})
                results.append(result)
                # Remember the number so it is not reused on a different external drive.
                if result["number"] is not None:  # not a name typed by hand
                    device["next"] = result["number"] + 1
                keys = {g["key"] for g in flow["groups"] if g["device"] == device["name"]}
                recognize.remember(config["learned"], device["name"], keys)
                # Sending files somewhere other than what was taught takes that lesson back.
                for other, taught in config["taught"].items():
                    if other != device["name"]:
                        config["taught"][other] = [k for k in taught if k not in keys]
                self._save_progress(config, result)
        except core.PayloadError as e:
            text = str(e)
            if results:
                text = ("Finished " + "; ".join(r["folder"] for r in results) + " before this "
                        "stopped. " + text)
            self.job = {"state": "error", "message": text}
            return
        except Exception as e:  # card pulled, drive full, etc.
            self.job = {"state": "error",
                        "message": f"{e}. Check the card and the drive before trying again."}
            return
        total = {"folder": ", ".join(r["folder"] for r in results),
                 "number": results[0]["number"] if len(results) == 1 else None,
                 "count": sum(r["count"] for r in results),
                 "deleted": sum(r["deleted"] for r in results),
                 "bytes": sum(r["bytes"] for r in results),
                 "problems": [p for r in results for p in r["problems"]]}
        self.job = {"state": "done", "result": total, "message": done_message(total)}

    def _save_progress(self, config, result):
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
            if self.busy() or self.updating or updater.disabled():
                if manual and updater.disabled():
                    self._set_update(state="error", manual=True, id=self.update["id"] + 1,
                                     message="Update checks are switched off.")
                return {}
            if not manual and not core.load_config()["check_updates"]:
                return {}
            self.updating = True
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
        self._set_update(id=self.update["id"] + 1, **fields)
        self.updating = False

    def update_install(self):
        with self.lock:
            if self.busy() or self.updating:
                raise core.PayloadError("Wait for the current copy to finish.")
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
            "update_install", "learn_scan", "learn_apply"}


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
