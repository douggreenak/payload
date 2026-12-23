"""The Linux app: GTK 4 and libadwaita."""

import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gsk, Gtk, Pango  # noqa: E402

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
    """A drop-down of detected volumes. A folder chosen in Settings joins the list."""

    def __init__(self, title, on_chosen):
        self.on_chosen = on_chosen
        self.path, self.volumes, self.paths, self.empty, self.filling = "", [], [""], "", False
        self.combo = Adw.ComboRow(title=title)
        self.combo.connect("notify::selected", self._selected)

    def fill(self, volumes, empty):
        self.volumes, self.empty = volumes, empty
        self._rebuild()

    def show(self, path):
        self.path = path
        self._rebuild()

    def choose(self, path):
        self.show(path)
        self.on_chosen()

    def _rebuild(self):
        self.filling = True
        known = [v["path"] for v in self.volumes]
        labels = ["Choose one…" if self.volumes else self.empty] + [v["label"] for v in self.volumes]
        self.paths = [""] + known
        if self.path and self.path not in known:
            self.paths.append(self.path)
            labels.append(self.path)
        self.combo.set_model(Gtk.StringList.new(labels))
        self.combo.set_selected(self.paths.index(self.path) if self.path in self.paths else 0)
        self.filling = False

    def _selected(self, *_):
        index = self.combo.get_selected()
        if not self.filling and 0 < index < len(self.paths):
            self.choose(self.paths[index])


def choose_folder(window, title, done):
    """Ask for any folder, then call done(path)."""
    def picked(dialog, result):
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return  # closed without choosing
        if folder.get_path():
            done(folder.get_path())
    Gtk.FileDialog(title=title).select_folder(window, None, picked)


PALETTE = ["#3584e4", "#e66100", "#26a269", "#9141ac", "#c01c28", "#1c71d8", "#865e3c", "#613583"]
ROW, COMPACT, GAP = 64, 46, 10
MANY = 6  # more groups than this and the rows get shorter


def size_text(n):
    if n >= 1e12:
        return f"{n / 1e12:.2f} TB"
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.1f} MB"


def files_text(n):
    return "1 file" if n == 1 else f"{n:,} files"


class Lines(Gtk.Widget):
    """The curves joining each group of files to the folder it is going to."""

    def __init__(self):
        super().__init__(hexpand=False)
        self.set_size_request(70, -1)
        self.links = []  # (left row, right row, colour, solid)
        self.row = ROW

    def set_links(self, links, row):
        self.links, self.row = links, row
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if not hasattr(Gsk, "PathBuilder"):
            return  # GTK older than 4.14 has no curves; the boxes still say it all
        width = self.get_width()
        for left, right, colour, solid in self.links:
            y1, y2 = left * (self.row + GAP) + self.row / 2, right * (self.row + GAP) + self.row / 2
            builder = Gsk.PathBuilder.new()
            builder.move_to(0, y1)
            builder.cubic_to(width * 0.55, y1, width * 0.45, y2, width, y2)
            stroke = Gsk.Stroke.new(3.0)
            if not solid:
                stroke.set_dash([6.0, 5.0])
            rgba = Gdk.RGBA()
            rgba.parse(colour)
            snapshot.append_stroke(builder.to_path(), stroke, rgba)


class Flow(Gtk.Box):
    """Shows which files go to which device, and which new folder each device gets."""

    def __init__(self, on_assign):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.on_assign = on_assign
        top = Gtk.Box(spacing=8)
        top.append(Gtk.Label(label="Where the files go", xalign=0, css_classes=["heading"]))
        self.count = Gtk.Label(xalign=0, css_classes=["dim-label"])
        top.append(self.count)
        self.append(top)
        body = Gtk.Box(spacing=0)
        self.left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True,
                            homogeneous=False)
        self.lines = Lines()
        self.right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True)
        for column in (self.left, self.lines, self.right):
            body.append(column)
        # A card can have dozens of groups: the map scrolls instead of pushing Offload away.
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=True, min_content_height=200,
                                    max_content_height=380)
        scroll.set_child(body)
        self.append(scroll)
        self.provider = Gtk.CssProvider()
        self.provider.load_from_string("\n".join(
            f".flow-{i} {{ border-left: 6px solid {c}; }}" for i, c in enumerate(PALETTE))
            + ".flow-none { border-left: 6px solid alpha(currentColor, 0.3); }"
            + ".flow-warn { border-left: 6px solid #e5a50a; }")
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    @staticmethod
    def _clear(box):
        while child := box.get_first_child():
            box.remove(child)

    def _node(self, style, title, lines, extra=None):
        if self.row < ROW:  # compact: one caption line
            lines = [" · ".join(line for line in lines if line)]
        card = Gtk.Box(spacing=8, css_classes=["card", style], height_request=self.row,
                       margin_top=0, valign=Gtk.Align.START)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                       valign=Gtk.Align.CENTER, margin_start=10, margin_end=6)
        head = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE,
                         css_classes=["heading"])
        text.append(head)
        for line in lines:
            text.append(Gtk.Label(label=line, xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                  css_classes=["caption", "dim-label"]))
        card.append(text)
        if extra:
            extra.set_margin_end(8)
            card.append(extra)
        return card

    def show(self, flow, names, enabled=True):
        for box in (self.left, self.right):
            self._clear(box)
        self.last = flow
        total = sum(g["count"] for g in flow["groups"])
        self.count.set_text(f"{len(flow['groups'])} groups · {files_text(total)}"
                            if len(flow["groups"]) > 1 else "")
        groups, folders = flow["groups"], flow["folders"]
        self.row = COMPACT if len(groups) > MANY else ROW
        self.set_visible(bool(groups))
        colour = {n: i % len(PALETTE) for i, n in enumerate(names)}
        row_of = {f["device"]: i for i, f in enumerate(folders)}
        has_left = flow["left"] > 0
        links = []
        for i, g in enumerate(groups):
            options = ["Leave on card"] + names
            if not g["device"] and g["how"] != "skipped":
                options = ["Choose a device…"] + options
            if g["device"]:
                chosen = options.index(g["device"])
            else:
                chosen = options.index("Leave on card") if g["how"] == "skipped" else 0
            drop = Gtk.DropDown.new_from_strings(options)
            drop.set_selected(chosen)
            drop.set_valign(Gtk.Align.CENTER)
            drop.set_sensitive(enabled)
            drop.connect("notify::selected", self._picked, g["key"], options)
            style = ("flow-warn" if not g["device"] and g["how"] != "skipped"
                     else "flow-none" if not g["device"] else f"flow-{colour[g['device']]}")
            self.left.append(self._node(
                style, g["label"], [f"{files_text(g['count'])} · {size_text(g['bytes'])}", g["why"]],
                drop))
            if g["device"] in row_of:
                links.append((i, row_of[g["device"]], PALETTE[colour[g["device"]]], True))
            elif g["how"] == "skipped":
                links.append((i, len(folders), "#9a9996", False))
        for f in folders:
            more = f" · {files_text(f['skipped'])} stay on the card" if f["skipped"] else ""
            self.right.append(self._node(
                f"flow-{colour[f['device']]}", f["device"],
                [f"New folder: {f['folder']}", f"{files_text(f['count'])} · {size_text(f['bytes'])}{more}"]))
        if has_left and any(g["how"] == "skipped" for g in groups):
            self.right.append(self._node("flow-none", "Stays on the card",
                                         [f"{files_text(flow['left'])}"]))
        self.lines.set_links(links, self.row)
        self.lines.set_size_request(70, max(len(groups), len(folders) + 1) * (self.row + GAP))

    def _picked(self, drop, _, key, options):
        choice = options[drop.get_selected()]
        if choice == "Choose a device…":
            return
        self.on_assign(key, "" if choice == "Leave on card" else choice)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Payload", default_width=620, default_height=820)
        self.engine = Engine()
        self.device = ""
        self.config = None
        self.volumes = []
        self.running = False
        self.delete_after = True
        self.assign = {}  # file group -> device ("" = leave on card), chosen by the user
        self.folder_name = ""  # a name typed in Settings, for the next offload only
        self.ready = False
        self.sequence = 0
        self.update_seen = 0
        self._build()
        self.connect("close-request", self._on_close)
        self.load()
        self.tick()
        GLib.timeout_add_seconds(3, lambda: self.engine.update_check() and False)

    # ---------------------------------------------------------------- layout

    def _build(self):
        header = Adw.HeaderBar()
        edit = Gtk.Button(label="Settings")
        edit.connect("clicked", lambda _: self.open_settings())
        header.pack_end(edit)
        self.edit_button = edit
        learn = Gtk.Button(label="Learn", tooltip_text="Set up devices from a folder of footage")
        learn.connect("clicked", lambda _: self.open_learn())
        header.pack_start(learn)
        self.learn_button = learn

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_top=18,
                       margin_bottom=18, margin_start=12, margin_end=12)

        devices = Adw.PreferencesGroup(title="Which device recorded this card?")
        self.device_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8,
                                      row_spacing=8, homogeneous=True, max_children_per_line=4,
                                      min_children_per_line=2)
        devices.add(self.device_box)
        page.append(devices)

        self.card = Picker("SD card", self.refresh_preview)
        self.drive = Picker("External drive", self.settings_changed)
        self.places = Adw.PreferencesGroup()
        self.places.add(self.card.combo)
        self.places.add(self.drive.combo)
        page.append(self.places)

        self.flow = Flow(self._assigned)
        page.append(self.flow)
        self.summary = self._label()
        self.summary.set_selectable(True)
        self.summary.set_focusable(False)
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
            self.device = ""
        group = None
        for name in ["", *names]:
            button = Gtk.ToggleButton(label=name or "Auto-detect", active=name == self.device)
            if group:
                button.set_group(group)
            group = group or button
            button.connect("toggled", self._device_toggled, name)
            self.device_box.append(button)

    def _device_toggled(self, button, name):
        if button.get_active():
            self.device = name
            self.folder_name = ""
            self.assign = {}
            self.refresh_preview()

    def _assigned(self, key, device):
        if self.assign.get(key) != device:
            self.assign[key] = device
            self.refresh_preview()

    # ---------------------------------------------------------------- state

    def load(self):
        try:
            self.config = core.load_config()
        except core.PayloadError as e:
            self.say(str(e), "error")
            self.config = dict(core.DEFAULT_CONFIG)
        self.loading = True
        self.delete_after = self.config["delete_after"]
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
                    self.folder_name = ""
                    self.assign = {}
                self.refresh_preview()
        self.show_job(state["job"])
        self.show_update(state["update"])

    def show_update(self, update):
        if update["state"] in ("downloading", "installing"):
            percent = int(update.get("done", 0) * 100)
            self.say("Downloading the update… %d%%" % percent if update["state"] == "downloading"
                     else "Installing the update…")
        elif update["state"] == "ready":
            self.engine.close()
            self.get_application().quit()
        elif update["id"] != self.update_seen and not self.running:
            self.update_seen = update["id"]
            if update["state"] == "available":
                self.offer_update(update)
            elif update["manual"] and update["state"] in ("none", "error"):
                self.say(update["message"], "error" if update["state"] == "error" else None)

    def offer_update(self, update):
        notes = update.get("notes", "")[:600]
        ask = Adw.AlertDialog(
            heading=f"Payload {update['version']} is available",
            body=f"You have {__version__}. Download and install it now? Payload will restart."
                 + (f"\n\n{notes}" if notes else ""))
        ask.add_response("later", "Not now")
        ask.add_response("update", "Update")
        ask.set_response_appearance("update", Adw.ResponseAppearance.SUGGESTED)

        def answered(_, response):
            if response == "update":
                try:
                    self.engine.update_install()
                except core.PayloadError as e:
                    self.say(str(e), "error")
        ask.connect("response", answered)
        ask.present(self)

    def show_job(self, job):
        was, self.running = self.running, job["state"] == "running"
        self.job_box.set_visible(self.running)
        self.go.set_visible(not self.running)
        for widget in (self.device_box, self.places, self.edit_button, self.learn_button,
                       self.flow):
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
            if job["state"] == "done":
                self.folder_name = ""
                self.assign = {}
            self.refresh_preview()

    def settings_changed(self):
        if getattr(self, "loading", False) or self.config is None:
            return
        try:
            self.engine.save(self.drive.path, self.delete_after, self.config["devices"])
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
        if self.config and not self.config["devices"]:
            self.summary.set_text("No devices yet. Press Learn and pick the folder your footage is in, "
                                  "or add one in Settings.")
            return
        if not (self.config and self.card.path and self.config["destination"]):
            self.flow.set_visible(False)
            self.summary.set_text("Choose the card and the drive.")
            return
        self.summary.set_text("Reading the card…")
        source, device, folder = self.card.path, self.device, self.folder_name
        assign = dict(self.assign)
        names = [d["name"] for d in self.config["devices"]]

        def show(info, error):
            if mine != self.sequence:
                return
            self.summary.set_text(error or info["text"])
            self.ready = bool(info and info["ready"])
            self.go.set_sensitive(self.ready)
            if info:
                self.flow.show(info["flow"], names)
            else:
                self.flow.set_visible(False)
        in_background(lambda: self.engine.preview(source, device, folder, assign), show)

    def offload(self):
        if not self.ready:
            return
        self.go.set_sensitive(False)
        try:
            self.engine.start(self.card.path, self.device, self.folder_name, dict(self.assign))
        except core.PayloadError as e:
            self.say(str(e), "error")
            return
        self.running = True  # so a very quick job still reports its result
        self.show_job(self.engine.job)

    # ---------------------------------------------------------------- learning

    def open_learn(self):
        choose_folder(self, "Choose a folder that holds footage you have sorted before", self.learn_from)

    def learn_from(self, folder):
        self.say("Looking through the folder…")

        def show(found, error):
            self.say(error or "", "error" if error else None)
            if found:
                self.show_learned(folder, found)
        in_background(lambda: self.engine.learn_scan(folder), show)

    def show_learned(self, folder, found):
        """One row for each kind of file name, with the device it seems to belong to."""
        dialog = Adw.Dialog(title="Learn", content_width=580, content_height=640)
        self.learn_dialog = dialog
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="What recorded these?",
                                     description=GLib.markup_escape_text(found["text"]))
        page.add(group)
        entries = []
        for row in found["rows"]:
            about = f"{files_text(row['count'])} · {row['types']} · in {row['folders']}"
            if row["also"]:
                about += f"\nAlso used by {row['also']}, so Payload will ask when both are possible."
            line = Adw.ActionRow(title=GLib.markup_escape_text(row["label"]),
                                 subtitle=GLib.markup_escape_text(about),
                                 subtitle_lines=3, title_lines=1)
            entry = Gtk.Entry(text=row["device"], placeholder_text="Ignore", width_chars=14,
                              valign=Gtk.Align.CENTER)
            pick = Gtk.MenuButton(valign=Gtk.Align.CENTER, tooltip_text="Choose a device")
            choices = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            popover = Gtk.Popover(child=choices)
            for name in ["", *found["names"]]:
                button = Gtk.Button(label=name or "Ignore", css_classes=["flat"])

                def chosen(_, name=name, entry=entry, popover=popover):
                    entry.set_text(name)
                    popover.popdown()
                button.connect("clicked", chosen)
                choices.append(button)
            pick.set_popover(popover)
            line.add_suffix(entry)
            line.add_suffix(pick)
            group.add(line)
            entries.append((entry, row))

        error = self._label()
        error.add_css_class("error")
        save = Gtk.Button(label="Save", sensitive=bool(entries))
        save.add_css_class("suggested-action")
        self.learn_save = save

        def commit(_):
            answers = [{"keys": row["keys"], "device": entry.get_text(), "suggested": row["device"]}
                       for entry, row in entries]
            try:
                message = self.engine.learn_apply(folder, answers)["message"]
            except (core.PayloadError, OSError) as problem:
                error.set_text(str(problem))
                return
            self.config = core.load_config()
            self.assign = {}
            self.loading = True
            self.drive.show(self.config["destination"])
            self.loading = False
            self.draw_devices()
            self.say(message, "success")
            self.refresh_preview()
            dialog.close()
        save.connect("clicked", commit)

        foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8,
                       margin_bottom=12, margin_start=12, margin_end=12)
        foot.append(error)
        save.set_halign(Gtk.Align.CENTER)
        save.add_css_class("pill")
        foot.append(save)
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        view.add_bottom_bar(foot)
        dialog.set_child(view)
        dialog.present(self)

    # ---------------------------------------------------------------- devices

    def open_settings(self):
        dialog = Adw.PreferencesDialog(title="Settings", content_height=680, content_width=620)
        page = Adw.PreferencesPage()
        chosen = {"card": self.card.path, "drive": self.drive.path}

        places = Adw.PreferencesGroup(
            title="Locations",
            description="Cards and drives are found automatically. Pick a folder here to use "
                        "somewhere else.")
        for key, title in (("card", "SD card folder"), ("drive", "External drive folder")):
            row = Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(chosen[key] or "Not chosen"))
            row.set_subtitle_selectable(True)
            button = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)

            def browse(_, key=key, row=row, title=title):
                def done(path):
                    chosen[key] = path
                    row.set_subtitle(GLib.markup_escape_text(path))
                choose_folder(self, title, done)
            button.connect("clicked", browse)
            row.add_suffix(button)
            places.add(row)
        page.add(places)

        safety = Adw.PreferencesGroup(title="After copying")
        delete = Adw.SwitchRow(title="Delete from card after verifying",
                               subtitle="Only once every copy has been checked",
                               active=self.delete_after)
        safety.add(delete)
        page.add(safety)

        updates = Adw.PreferencesGroup(
            title="Updates",
            description="Payload only goes online to look for a new version, and never while "
                        "copying. Nothing about you or your files is sent.")
        check_updates = Adw.SwitchRow(title="Check for updates when Payload starts",
                                      active=self.config["check_updates"])
        check_now = Adw.ActionRow(title="Check now", subtitle=f"You have {__version__}")
        check_button = Gtk.Button(label="Check", valign=Gtk.Align.CENTER)

        def check_clicked(_):
            self.engine.update_check(manual=True)
            check_now.set_subtitle("Checking…")

            def poll():
                state = self.engine.update
                if state["state"] == "checking":
                    return True
                check_now.set_subtitle(GLib.markup_escape_text(
                    state.get("message") or f"Payload {state.get('version', '')} is available"))
                return False
            GLib.timeout_add(500, poll)
        check_button.connect("clicked", check_clicked)
        check_now.add_suffix(check_button)
        updates.add(check_updates)
        updates.add(check_now)
        page.add(updates)

        once = Adw.PreferencesGroup(
            title="Next offload",
            description="Name the folder yourself, just this once. Leave blank for automatic.")
        name_once = Adw.EntryRow(title="Folder name", text=self.folder_name)
        once.add(name_once)
        page.add(once)

        advanced = Adw.PreferencesGroup(
            title="Advanced",
            description="Words are matched against the drive's name. Separate them with spaces.")
        marker = Adw.EntryRow(title="Tag added to a folder while it is copying",
                              text=self.config["marker"].strip())
        card_names = Adw.EntryRow(title="Always treat drives named like this as cards",
                                  text=self.config["card_names"])
        ignore_names = Adw.EntryRow(title="Never list drives named like this",
                                    text=self.config["ignore_names"])
        for row in (marker, card_names, ignore_names):
            advanced.add(row)
        page.add(advanced)

        group = Adw.PreferencesGroup(
            title="Devices and folder names",
            description="Leave the pattern blank to follow how the drive is already organised. "
                        "Or write your own with {device} {n} {n:03} {date} {year} {month} {day}; "
                        "use / for folders inside folders.\n\n"
                        + GLib.markup_escape_text(self.engine.found()["text"]))
        page.add(group)
        rows = []

        def add(device, expanded=False):
            row = Adw.ExpanderRow(expanded=expanded)
            name = Adw.EntryRow(title="Device name", text=device["name"])
            number = Adw.SpinRow.new_with_range(1, 100000, 1)
            number.set_title("Next folder number (at least)")
            number.set_value(device["next"])
            pattern = Adw.EntryRow(title="Folder pattern (blank = follow the drive)",
                                   text=device["pattern"])
            skip = Adw.EntryRow(title="File types to leave on the card, e.g. LRF THM",
                                text=device["skip"])
            recognise = Adw.EntryRow(title="Always recognise files named, e.g. DJI_* *.CR3",
                                     text=device["recognise"])
            keep = Adw.SwitchRow(title="Keep the card's folder layout", active=device["keep_folders"])
            for child in (name, number, recognise, pattern, skip, keep):
                row.add_row(child)

            def retitle(*_):
                row.set_title(GLib.markup_escape_text(name.get_text() or "New device"))
            name.connect("changed", retitle)
            retitle()
            item = (name, number, pattern, skip, keep, recognise)
            remove = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Remove device")
            remove.add_css_class("flat")
            remove.connect("clicked", lambda _: (group.remove(row), rows.remove(item)))
            row.add_suffix(remove)
            group.add(row)
            rows.append(item)

        for device in self.config["devices"]:
            add(device)

        actions = Adw.PreferencesGroup()
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        more = Gtk.Button(label="Add device")
        more.connect("clicked", lambda _: add({**core.DEVICE_DEFAULTS, "name": ""}, True))
        common = Gtk.Button(label="Add common devices")

        def add_common(_):
            have = {item[0].get_text().lower() for item in rows}
            for device in core.TEMPLATES:
                if device["name"].lower() not in have:
                    add(device)
        common.connect("clicked", add_common)
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        error = self._label()
        error.add_css_class("error")

        def commit(_):
            devices = [{"name": name.get_text(), "next": int(number.get_value()),
                        "pattern": pattern.get_text(), "skip": skip.get_text(),
                        "keep_folders": keep.get_active(), "recognise": recognise.get_text()}
                       for name, number, pattern, skip, keep, recognise in rows]
            try:
                self.engine.save(chosen["drive"], delete.get_active(), devices,
                                 marker.get_text(), card_names.get_text(), ignore_names.get_text(),
                                 check_updates.get_active())
            except (core.PayloadError, OSError) as problem:
                error.set_text(str(problem))
                return
            self.config = core.load_config()
            self.delete_after = delete.get_active()
            self.folder_name = name_once.get_text().strip()
            self.drive.show(chosen["drive"])
            self.card.show(chosen["card"])
            self.draw_devices()
            self.refresh_preview()
            dialog.close()
        save.connect("clicked", commit)
        buttons.append(more)
        buttons.append(common)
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
