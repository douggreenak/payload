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

from payload import __version__, core, patterns, updater


def size_text(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def files_text(n):
    return "1 file" if n == 1 else f"{n} files"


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
                "keep_folders": bool(device.get("keep_folders"))}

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

    def _device(self, config, name):
        for device in config["devices"]:
            if device["name"] == name:
                return device
        raise core.PayloadError("Choose which device this card came from.")

    def preview(self, source, device, folder=""):
        config = core.load_config()
        info = core.preview(source, config["destination"], self._device(config, device),
                            config["devices"], folder)
        if not info["count"]:
            info["text"] = "No footage found on this card."
        else:
            they = "It" if info["count"] == 1 else "They"
            fate = (f"{they} will be deleted from the card once verified." if config["delete_after"]
                    else f"{they} will stay on the card.")
            lines = [f"{files_text(info['count'])} ({size_text(info['bytes'])})",
                     f"From: {info['from']}",
                     f"To: {info['to']}",
                     info["why"], fate]
            if info["skipped"]:
                lines.append(f"{files_text(info['skipped'])} of a skipped type will stay on the card.")
            info["text"] = "\n".join(lines)
        return info

    def start(self, source, device, folder=""):
        with self.lock:
            if self.busy():
                raise core.PayloadError("A copy is already running.")
            if self.updating:
                raise core.PayloadError("Payload is installing an update. Wait a moment.")
            config = core.load_config()
            chosen = self._device(config, device)
            self.cancel_requested.clear()
            self.job = {"state": "running", "phase": "Starting", "done": 0, "total": 1, "file": ""}
            self.worker = threading.Thread(target=self._offload,
                                           args=(source, config, chosen, folder))
            self.worker.start()
        return {}

    def _offload(self, source, config, device, folder):
        def progress(phase, done, total, name):
            self.job = {"state": "running", "phase": phase, "done": done,
                        "total": total or 1, "file": name}
        try:
            result = core.offload(source, config["destination"], device, config["delete_after"],
                                  progress, self.cancel_requested.is_set,
                                  config["devices"], folder)
        except core.PayloadError as e:
            self.job = {"state": "error", "message": str(e)}
            return
        except Exception as e:  # card pulled, drive full, etc.
            self.job = {"state": "error",
                        "message": f"{e}. Check the card and the drive before trying again."}
            return
        # Remember the number so it is not reused on a different external drive.
        if result["number"] is not None:  # not a name typed by hand
            device["next"] = result["number"] + 1
        try:
            core.save_config(config)
        except OSError as e:
            result["problems"].append(f"Could not save the folder number: {e}")
        self.job = {"state": "done", "result": result, "message": done_message(result)}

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
            "update_install"}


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
