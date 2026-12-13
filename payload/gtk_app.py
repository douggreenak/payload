"""The Linux app: GTK 4 and libadwaita."""

import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from payload import __version__, core  # noqa: E402
from payload.engine import Engine  # noqa: E402

APP_ID = "io.github.douggreenak.payload"


def in_background(work, done):
    """Run work() off the UI thread, then done(result, error) on it."""
    def run():
        try:
            result, error = work(), None
        except Exception as e:
            result, error = None, str(e)
        GLib.idle_add(lambda: done(result, error) and False)
    threading.Thread(target=run, daemon=True).start()


class Picker:
    """A drop-down of detected volumes plus a button to choose any folder."""

    def __init__(self, window, title, on_chosen):
        self.window, self.on_chosen = window, on_chosen
        self.path, self.paths, self.filling = "", [""], False
        self.group = Adw.PreferencesGroup(title=title)
        self.combo = Adw.ComboRow(title="Detected")
        self.combo.connect("notify::selected", self._selected)
        self.chosen = Adw.ActionRow(title="Location", subtitle="Nothing chosen")
        self.chosen.set_subtitle_selectable(True)
        self.button = Gtk.Button(label="Choose folder…", valign=Gtk.Align.CENTER)
        self.button.connect("clicked", self._browse)
        self.chosen.add_suffix(self.button)
        self.group.add(self.combo)
        self.group.add(self.chosen)

    def fill(self, volumes, empty):
        self.filling = True
        self.paths = [""] + [v["path"] for v in volumes]
        labels = ["Choose a drive…" if volumes else empty] + [v["label"] for v in volumes]
        self.combo.set_model(Gtk.StringList.new(labels))
        self.combo.set_selected(self.paths.index(self.path) if self.path in self.paths else 0)
        self.filling = False

    def show(self, path):
        self.path = path
        self.chosen.set_subtitle(GLib.markup_escape_text(path) if path else "Nothing chosen")
        self.filling = True
        self.combo.set_selected(self.paths.index(path) if path in self.paths else 0)
        self.filling = False

    def choose(self, path):
        self.show(path)
        self.on_chosen()

    def _selected(self, *_):
        index = self.combo.get_selected()
        if not self.filling and 0 < index < len(self.paths):
            self.choose(self.paths[index])

    def _browse(self, _):
        def picked(dialog, result):
            try:
                folder = dialog.select_folder_finish(result)
            except GLib.Error:
                return  # closed without choosing
            if folder.get_path():
                self.choose(folder.get_path())
        Gtk.FileDialog(title=self.group.get_title()).select_folder(self.window, None, picked)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Payload", default_width=620, default_height=860)
        self.engine = Engine()
        self.device = None
        self.config = None
        self.volumes = []
        self.running = False
        self.ready = False
        self.sequence = 0
        self._build()
        self.connect("close-request", self._on_close)
        self.load()
        self.tick()

    # ---------------------------------------------------------------- layout

    def _build(self):
        header = Adw.HeaderBar()
        edit = Gtk.Button(label="Devices…")
        edit.connect("clicked", lambda _: self.edit_devices())
        header.pack_end(edit)
        self.edit_button = edit

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=18,
                       margin_bottom=18, margin_start=12, margin_end=12)

        devices = Adw.PreferencesGroup(title="Where did this card come from?")
        self.device_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8,
                                      row_spacing=8, homogeneous=True, max_children_per_line=4,
                                      min_children_per_line=2)
        devices.add(self.device_box)
        page.append(devices)

        self.card = Picker(self, "SD card", self.refresh_preview)
        self.drive = Picker(self, "External drive", self.settings_changed)
        self.delete = Adw.SwitchRow(title="Delete from card after verifying",
                                    subtitle="Only once every copy has been checked")
        self.delete.connect("notify::active", lambda *_: self.settings_changed())
        self.drive.group.add(self.delete)
        page.append(self.card.group)
        page.append(self.drive.group)

        self.summary = self._label()
        page.append(self.summary)
        self.go = Gtk.Button(label="Offload", sensitive=False)
        self.go.add_css_class("suggested-action")
        self.go.add_css_class("pill")
        self.go.connect("clicked", lambda _: self.offload())
        page.append(self.go)

        self.job_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.status = self._label()
        self.status.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.bar = Gtk.ProgressBar(show_text=True)
        cancel = Gtk.Button(label="Cancel", halign=Gtk.Align.CENTER)
        cancel.connect("clicked", lambda _: self.engine.cancel())
        for widget in (self.status, self.bar, cancel):
            self.job_box.append(widget)
        page.append(self.job_box)
        self.message = self._label()
        page.append(self.message)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroller.set_child(Adw.Clamp(maximum_size=600, child=page))
        view = Adw.ToolbarView(content=scroller)
        view.add_top_bar(header)
        self.set_content(view)

    def _label(self):
        label = Gtk.Label(wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return label

    def say(self, text, style=None):
        for name in ("success", "error"):
            self.message.remove_css_class(name)
        if style:
            self.message.add_css_class(style)
        self.message.set_text(text)

    def draw_devices(self):
        self.device_box.remove_all()
        names = [d["name"] for d in self.config["devices"]]
        if self.device not in names:
            self.device = None
        group = None
        for name in names:
            button = Gtk.ToggleButton(label=name, active=name == self.device)
            if group:
                button.set_group(group)
            group = group or button
            button.connect("toggled", self._device_toggled, name)
            self.device_box.append(button)

    def _device_toggled(self, button, name):
        if button.get_active():
            self.device = name
            self.refresh_preview()

    # ---------------------------------------------------------------- state

    def load(self):
        try:
            self.config = core.load_config()
        except core.PayloadError as e:
            self.say(str(e), "error")
            self.config = dict(core.DEFAULT_CONFIG)
        self.loading = True
        self.delete.set_active(self.config["delete_after"])
        self.drive.show(self.config["destination"])
        self.loading = False
        self.draw_devices()
        self.refresh_preview()

    def tick(self):
        def update(state, error):
            if error:
                self.say(error, "error")
            else:
                self.apply(state)
            GLib.timeout_add(300 if self.running else 2000, lambda: self.tick() and False)
        in_background(self.engine.state, update)

    def apply(self, state):
        volumes = state["volumes"]
        if [v["label"] for v in volumes] != [v["label"] for v in self.volumes]:
            replugged = [v["path"] for v in volumes] != [v["path"] for v in self.volumes]
            self.volumes = volumes
            self.card.fill(volumes, "No card detected yet")
            self.drive.fill([v for v in volumes if not v["card"]], "No drive detected")
            if replugged:
                cards = [v["path"] for v in volumes if v["card"]]
                if not self.running and len(cards) == 1:
                    self.card.show(cards[0])
                self.refresh_preview()
        self.show_job(state["job"])

    def show_job(self, job):
        was, self.running = self.running, job["state"] == "running"
        self.job_box.set_visible(self.running)
        self.go.set_visible(not self.running)
        for widget in (self.device_box, self.card.group, self.drive.group, self.edit_button):
            widget.set_sensitive(not self.running)
        if self.running:
            self.summary.set_text("Do not unplug the card or the drive.")
            self.status.set_text(f"{job['phase']} {job['file']}")
            self.bar.set_fraction(job["done"] / job["total"])
            self.say("")
        elif was:
            result = job.get("result", {})
            good = job["state"] == "done" and not result.get("problems")
            self.say(job["message"], "success" if good else "error")
            self.config = core.load_config()
            self.refresh_preview()

    def settings_changed(self):
        if getattr(self, "loading", False) or self.config is None:
            return
        try:
            self.engine.save(self.drive.path, self.delete.get_active(), self.config["devices"])
            self.config = core.load_config()
            self.say("")
        except (core.PayloadError, OSError) as e:
            self.say(str(e), "error")
        self.refresh_preview()

    def refresh_preview(self):
        self.sequence += 1
        mine = self.sequence
        self.ready = False
        self.go.set_sensitive(False)
        if self.running:
            return
        if not (self.config and self.device and self.card.path and self.config["destination"]):
            self.summary.set_text("Pick a device, a card and a folder on the external drive.")
            return
        self.summary.set_text("Reading the card…")
        source, device = self.card.path, self.device

        def show(info, error):
            if mine != self.sequence:
                return
            self.summary.set_text(error or info["text"])
            self.ready = bool(info and info["count"])
            self.go.set_sensitive(self.ready)
        in_background(lambda: self.engine.preview(source, device), show)

    def offload(self):
        if not self.ready:
            return
        self.go.set_sensitive(False)
        try:
            self.engine.start(self.card.path, self.device)
        except core.PayloadError as e:
            self.say(str(e), "error")
            return
        self.running = True  # so a very quick job still reports its result
        self.show_job(self.engine.job)

    # ---------------------------------------------------------------- devices

    def edit_devices(self):
        dialog = Adw.PreferencesDialog(title="Devices and folder names", content_height=520)
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            description="Folders are named after the device plus a number. To continue from "
                        "an existing count, set the next number.")
        page.add(group)
        rows = []

        def add(name, number):
            entry = Adw.EntryRow(title="Device name", text=name)
            spin = Gtk.SpinButton.new_with_range(1, 100000, 1)
            spin.set_value(number)
            spin.set_valign(Gtk.Align.CENTER)
            spin.set_tooltip_text("Next folder number")
            remove = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Remove device")
            remove.add_css_class("flat")
            item = (entry, spin)
            remove.connect("clicked", lambda _: (group.remove(entry), rows.remove(item)))
            entry.add_suffix(spin)
            entry.add_suffix(remove)
            group.add(entry)
            rows.append(item)

        for device in self.config["devices"]:
            add(device["name"], device["next"])

        actions = Adw.PreferencesGroup()
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        more = Gtk.Button(label="Add device")
        more.connect("clicked", lambda _: add("", 1))
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        error = self._label()
        error.add_css_class("error")

        def commit(_):
            devices = [{"name": e.get_text(), "next": s.get_value_as_int()} for e, s in rows]
            try:
                self.engine.save(self.drive.path, self.delete.get_active(), devices)
            except (core.PayloadError, OSError) as problem:
                error.set_text(str(problem))
                return
            self.config = core.load_config()
            self.draw_devices()
            self.refresh_preview()
            dialog.close()
        save.connect("clicked", commit)
        buttons.append(more)
        buttons.append(save)
        actions.add(buttons)
        actions.add(error)
        page.add(actions)
        dialog.add(page)
        dialog.present(self)

    # ---------------------------------------------------------------- closing

    def _on_close(self, _):
        if not self.engine.busy():
            return False
        ask = Adw.AlertDialog(heading="Stop the copy?",
                              body="Nothing will be deleted from the card unless it has "
                                   "already been verified.")
        ask.add_response("keep", "Keep copying")
        ask.add_response("stop", "Stop and close")
        ask.set_response_appearance("stop", Adw.ResponseAppearance.DESTRUCTIVE)

        def answered(_, response):
            if response == "stop":
                self.engine.close()
                self.destroy()
        ask.connect("response", answered)
        ask.present(self)
        return True


class Application(Adw.Application):
    def __init__(self, flags=Gio.ApplicationFlags.DEFAULT_FLAGS):
        super().__init__(application_id=APP_ID, flags=flags)
        self.window = None

    def do_activate(self):
        if not self.window:
            self.window = Window(self)
        self.window.present()


def main():
    if "--version" in sys.argv:
        print(__version__)
        return
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Payload")
    Gtk.Window.set_default_icon_name(APP_ID)
    sys.exit(Application().run(sys.argv[:1]))
