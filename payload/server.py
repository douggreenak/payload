"""Local web interface. Listens on this computer only."""

import json
import os
import secrets
import socketserver
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, core

PAGE = Path(__file__).with_name("ui.html")
ICON = Path(__file__).with_name("icon.png")
CLOSE_AFTER = 5  # seconds after the page is closed
IDLE_AFTER = 15 * 60  # fallback if the browser vanished without saying goodbye


class App:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.job = {"state": "idle"}
        self.worker = None
        self.url = None
        self.shutdown = lambda: None
        self.closed_at = None
        self.last_seen = time.monotonic()

    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def state(self, _):
        return {"config": core.load_config(), "volumes": core.list_volumes(), "job": self.job,
                "version": __version__}

    def save(self, data):
        with self.lock:
            if self.busy():
                raise core.PayloadError("Wait for the current copy to finish.")
            devices = [{"name": core.clean_name(d["name"]), "next": max(1, int(d.get("next") or 1))}
                       for d in data["devices"]]
            if not devices:
                raise core.PayloadError("Keep at least one device.")
            if len({d["name"].lower() for d in devices}) != len(devices):
                raise core.PayloadError("Two devices have the same name.")
            core.save_config({"destination": str(data["destination"]).strip(),
                              "delete_after": bool(data["delete_after"]),
                              "devices": devices})
        return {}

    def _device(self, config, name):
        for device in config["devices"]:
            if device["name"] == name:
                return device
        raise core.PayloadError("Choose which device this card came from.")

    def preview(self, data):
        config = core.load_config()
        return core.preview(data["source"], config["destination"],
                            self._device(config, data["device"]))

    def start(self, data):
        with self.lock:
            if self.busy():
                raise core.PayloadError("A copy is already running.")
            config = core.load_config()
            device = self._device(config, data["device"])
            self.cancel.clear()
            self.job = {"state": "running", "phase": "Starting", "done": 0, "total": 1, "file": ""}
            self.worker = threading.Thread(
                target=self._run, args=(data["source"], config, device))
            self.worker.start()
        return {}

    def _run(self, source, config, device):
        self._offload(source, config, device)
        if self.closed_at is not None and self.url:  # show the result to whoever left
            self.closed_at, self.last_seen = None, time.monotonic()
            webbrowser.open(self.url)

    def _offload(self, source, config, device):
        def progress(phase, done, total, name):
            self.job = {"state": "running", "phase": phase, "done": done,
                        "total": total or 1, "file": name}
        try:
            result = core.offload(source, config["destination"], device,
                                  config["delete_after"], progress, self.cancel.is_set)
        except core.PayloadError as e:
            self.job = {"state": "error", "message": str(e)}
            return
        except Exception as e:  # card pulled, drive full, etc.
            self.job = {"state": "error", "message":
                        f"{e}. Check the card and the drive before trying again."}
            return
        # Remember the number so it is not reused on a different external drive.
        device["next"] = result["number"] + 1
        try:
            core.save_config(config)
        except OSError as e:
            result["problems"].append(f"Could not save the folder number: {e}")
        self.job = {"state": "done", "result": result}

    def stop(self, _):
        self.cancel.set()
        return {}

    def quit(self, _):
        with self.lock:
            if self.busy():
                raise core.PayloadError("Cancel or finish the copy before quitting.")
            threading.Timer(0.3, self.shutdown).start()
        return {}

    def closed(self, _):
        self.closed_at = time.monotonic()
        return {}

    def should_exit(self, now):
        if self.busy():
            return False
        if self.closed_at is not None:
            return now - self.closed_at > CLOSE_AFTER
        return now - self.last_seen > IDLE_AFTER


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer also looks up its own host name here. We never use it, and
        # on macOS that lookup can stall the installed app for over 30 seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make_server(app, port=0):
    routes = {"/api/state": app.state, "/api/save": app.save, "/api/preview": app.preview,
              "/api/start": app.start, "/api/cancel": app.stop, "/api/quit": app.quit,
              "/api/closed": app.closed}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _local(self):
            port_ = self.server.server_address[1]
            return self.headers.get("Host") in {f"127.0.0.1:{port_}", f"localhost:{port_}"}

        def do_GET(self):
            if self._local() and self.path.split("?")[0] == "/":
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif self._local() and self.path == "/icon.png":
                self._send(200, ICON.read_bytes(), "image/png")
            else:
                self._send(404, b"{}")

        def do_POST(self):
            # The token stops other web pages from driving this app.
            token = self.headers.get("X-Token", "")
            if not (self._local() and secrets.compare_digest(token.encode(), app.token.encode())):
                return self._send(403, b'{"error": "Open Payload from its launcher."}')
            route = routes.get(self.path)
            if not route:
                return self._send(404, b"{}")
            app.last_seen = time.monotonic()
            if self.path != "/api/closed":
                app.closed_at = None
            try:
                length = int(self.headers.get("Content-Length") or 0)
                reply, status = route(json.loads(self.rfile.read(length) or b"{}")), 200
            except Exception as e:
                reply, status = {"error": str(e)}, 400
            self._send(status, json.dumps(reply).encode())

    return LocalServer(("127.0.0.1", port), Handler)


def instance_path():
    return core.config_path().with_name(".payload-instance.json")


def running_instance():
    """URL of a Payload that is already running, or None."""
    try:
        url = json.loads(instance_path().read_text(encoding="utf-8"))["url"]
        base, token = url.split("/#")
        request = urllib.request.Request(base + "/api/state", b"{}", {"X-Token": token})
        # Never send a request for this computer through a system proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=5) as response:
            response.read()
        return url
    except (OSError, ValueError, KeyError):
        return None


def _watch(app):
    while not app.should_exit(time.monotonic()):
        time.sleep(1)
    app.shutdown()


def run(open_browser=True, idle_exit=True):
    existing = running_instance()
    if existing:
        print(f"Payload is already running:\n\n  {existing}\n", flush=True)
        if open_browser:
            webbrowser.open(existing)
        return
    app = App()
    server = make_server(app)
    app.url = url = f"http://127.0.0.1:{server.server_address[1]}/#{app.token}"
    app.shutdown = server.shutdown
    # The URL holds the access token, so keep the file private to this user.
    instance = instance_path()
    with open(os.open(instance, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w",
              encoding="utf-8") as f:
        json.dump({"url": url, "pid": os.getpid()}, f)
    print(f"Payload is running. Open this if your browser did not:\n\n  {url}\n", flush=True)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    if idle_exit:
        threading.Thread(target=_watch, args=(app,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if app.busy():
            print("\nStopping the copy safely...", file=sys.stderr)
            app.cancel.set()
            app.worker.join()
    finally:
        server.server_close()
        instance.unlink(missing_ok=True)
