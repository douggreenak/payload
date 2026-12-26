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
        labels = [v["name"] for v in self.volumes]
        self.paths = list(known)
        if not self.path:  # never leave "Choose one…" showing while something is chosen
            labels.insert(0, "Choose one…" if self.volumes else self.empty)
            self.paths.insert(0, "")
        if self.path and self.path not in known:
            self.paths.append(self.path)
            labels.append(self.path)
        self.combo.set_model(Gtk.StringList.new(labels))
        self.combo.set_selected(self.paths.index(self.path) if self.path in self.paths else 0)
        room = next((f" · {size_text(v['free'])} free" for v in self.volumes
                     if v["path"] == self.path and not v["card"]), "")
        self.combo.set_subtitle(GLib.markup_escape_text(self.path + room))
        self.filling = False

    def _selected(self, *_):
        index = self.combo.get_selected()
        if not self.filling and index < len(self.paths) and self.paths[index] != self.path:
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
CHOOSE, LEAVE, NEW = "Choose a device…", "Leave on card", "New device…"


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

    def __init__(self, on_assign, on_new):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.on_assign, self.on_new = on_assign, on_new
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
        card = Gtk.Box(tooltip_text="\n".join([title, *lines]), spacing=8, css_classes=["card", style], height_request=self.row,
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
        self.count.set_text(f"{len(flow['groups'])} kinds of file · {files_text(total)} · # is any digit"
                            if len(flow["groups"]) > 1 else "# is any digit")
        groups, folders = flow["groups"], flow["folders"]
        self.row = COMPACT if len(groups) > MANY else ROW
        self.set_visible(bool(groups))
        colour = {n: i % len(PALETTE) for i, n in enumerate(names)}
        row_of = {f["device"]: i for i, f in enumerate(folders)}
        has_left = flow["left"] > 0
        links = []
        for i, g in enumerate(groups):
            options = [*names, LEAVE, NEW]
            if not g["device"] and g["how"] != "skipped":
                options = [CHOOSE] + options
            if g["device"]:
                chosen = options.index(g["device"])
            else:
                chosen = options.index(LEAVE) if g["how"] == "skipped" else 0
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
        if choice == NEW:
            self.on_new(key)
        elif choice != CHOOSE:
            self.on_assign(key, "" if choice == LEAVE else choice)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Payload", default_width=640, default_height=860)
        self.engine = Engine()
        self.device = ""
        self.config = None
        self.volumes = None  # not looked for yet
        self.running = False
        self.delete_after = False
        self.info = None  # the preview on screen
        self.awake = 0
        self.finished = False  # showing what the last copy did, until the user moves on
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

        self.welcome = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, visible=False)
        self.welcome.append(Gtk.Label(label="Welcome to Payload", css_classes=["title-2"]))
        intro = self._label()
        intro.set_text(
            "Payload copies a camera card to your external drive, with a new numbered folder for "
            "each drone or camera. First it needs to know your devices.\n\n"
            "Already have sorted footage? Let Payload learn from it. If not, just put in a card: "
            "Payload will ask what recorded it.")
        self.welcome.append(intro)
        choices = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        teach = Gtk.Button(label="Learn from my footage…", css_classes=["suggested-action", "pill"])
        teach.connect("clicked", lambda _: self.open_learn())
        by_hand = Gtk.Button(label="Add devices by hand…", css_classes=["pill"])
        by_hand.connect("clicked", lambda _: self.open_settings(at_devices=True))
        choices.append(teach)
        choices.append(by_hand)
        self.welcome.append(choices)
        page.append(self.welcome)

        self.devices_group = Adw.PreferencesGroup(title="Which device recorded this card?")
        self.device_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8,
                                      row_spacing=8, homogeneous=True, max_children_per_line=4,
                                      min_children_per_line=2)
        self.devices_group.add(self.device_box)
        page.append(self.devices_group)

        self.card = Picker("Copy from (SD card)", self.card_chosen)
        self.drive = Picker("Copy to (external drive)", self.settings_changed)
        self.places = Adw.PreferencesGroup()
        self.places.add(self.card.combo)
        self.places.add(self.drive.combo)
        page.append(self.places)

        self.flow = Flow(self._assigned, self.new_device)
        page.append(self.flow)
        self.summary = self._label()
        self.summary.set_selectable(True)
        self.summary.set_focusable(False)
        self.warning = self._label()
        self.warning.add_css_class("warning")

        # Always in view, however long the map is: the full paths, what happens to the
        # card, and the button.
        foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10,
                       margin_bottom=14, margin_start=12, margin_end=12)
        foot.append(self.summary)
        foot.append(self.warning)
        self.after = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.after.append(Gtk.Label(label="After copying", css_classes=["heading"]))
        radios = Gtk.Box(spacing=18, halign=Gtk.Align.CENTER)
        self.keep_radio = Gtk.CheckButton(label="Keep the files on the card", active=True)
        self.delete_radio = Gtk.CheckButton(label="Delete them from the card", group=self.keep_radio)
        self.delete_radio.connect("toggled", self._after_chosen)
        radios.append(self.keep_radio)
        radios.append(self.delete_radio)
        self.after.append(radios)
        self.fate = self._label()
        self.after.append(self.fate)
        foot.append(self.after)
        self.go = Gtk.Button(label="Copy", sensitive=False)
        self.go.add_css_class("suggested-action")
        self.go.add_css_class("pill")
        self.go.connect("clicked", lambda _: self.offload())
        foot.append(self.go)

        self.job_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.note = self._label()
        self.status = Gtk.Label(ellipsize=Pango.EllipsizeMode.MIDDLE)
        self.bar = Gtk.ProgressBar(show_text=True)
        self.cancel_button = Gtk.Button(label="Cancel", halign=Gtk.Align.CENTER)
        self.cancel_button.connect("clicked", lambda _: self.engine.cancel())
        for widget in (self.note, self.status, self.bar, self.cancel_button):
            self.job_box.append(widget)
        foot.append(self.job_box)
        self.message = self._label()
        self.message.set_selectable(True)
        self.message.set_focusable(False)
        self.message.set_visible(False)
        foot.append(self.message)
        self.done_box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, visible=False)
        show = Gtk.Button(label="Open folder")
        show.connect("clicked", lambda _: self.open_result())
        self.done_box.append(show)
        again = Gtk.Button(label="Copy another card")
        again.connect("clicked", lambda _: self.card_chosen())
        self.done_box.append(again)
        foot.append(self.done_box)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroller.set_child(Adw.Clamp(maximum_size=640, child=page))
        view = Adw.ToolbarView(content=scroller, bottom_bar_style=Adw.ToolbarStyle.RAISED_BORDER)
        view.add_top_bar(header)
        view.add_bottom_bar(Adw.Clamp(maximum_size=640, child=foot))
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
        self.message.set_visible(bool(text))

    def open_result(self):
        Gtk.FileLauncher(file=Gio.File.new_for_path(self.result_folder)).launch(self, None, None)

    def _after_chosen(self, button):
        """Remember what to do with the card; the plan itself does not change."""
        self.show_fate()
        if button.get_active() != self.delete_after:
            self.delete_after = button.get_active()
            self.save_settings()

    def show_fate(self):
        """Say what this offload does to the card, and put it on the button too."""
        delete = self.delete_radio.get_active()
        self.fate.remove_css_class("error")
        self.fate.remove_css_class("dim-label")
        self.fate.add_css_class("error" if delete and self.ready else "dim-label")
        if self.info:
            words = self.info["delete" if delete else "keep"]
            self.fate.set_text(words["fate"])
            self.go.set_label(words["button"])
        else:
            self.fate.set_text("")
            self.go.set_label("Copy")

    def draw_devices(self):
        self.device_box.remove_all()
        names = [d["name"] for d in self.config["devices"]]
        self.welcome.set_visible(not names)
        self.devices_group.set_visible(bool(names))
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
            self.card_chosen(keep_name=True)

    def _assigned(self, key, device):
        if self.assign.get(key) != device:
            self.assign[key] = device
            self.refresh_preview()

    def new_device(self, key):
        """Ask for the name of a device that is not listed yet, and give it these files."""
        entry = Gtk.Entry(placeholder_text="For example DJI Mini 2", activates_default=True)
        ask = Adw.AlertDialog(heading="What recorded these files?",
                              body="Payload will add it as a device and remember how it names files.",
                              extra_child=entry)
        ask.add_response("cancel", "Cancel")
        ask.add_response("add", "Add device")
        ask.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        ask.set_default_response("add")
        ask.set_response_enabled("add", False)
        entry.connect("changed", lambda _: ask.set_response_enabled("add", bool(entry.get_text().strip())))
        self.device_dialog, self.device_entry = ask, entry

        def answered(_, response):
            if response == "add":
                try:
                    name = self.engine.add_device(entry.get_text())["name"]
                    self.config = core.load_config()
                    self.assign[key] = name
                    self.draw_devices()
                    self.say("")
                except (core.PayloadError, OSError) as e:
                    self.say(str(e), "error")
            self.refresh_preview()  # also puts the drop-down back if nothing was added
        ask.connect("response", answered)
        ask.present(self)
        entry.grab_focus()

    def card_chosen(self, keep_name=False):
        """A different card: choices made for the last one do not apply to it."""
        self.assign = {}
        if not keep_name:
            self.folder_name = ""
        self.finished = False
        self.say("")
        self.show_job({"state": "idle"})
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
        (self.delete_radio if self.delete_after else self.keep_radio).set_active(True)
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
        if volumes != self.volumes:
            was = {v["path"]: v for v in self.volumes or []}
            now = {v["path"]: v for v in volumes}
            self.volumes = volumes
            replugged = list(was) != list(now)
            before = self.card.path
            path = before
            if not self.running and replugged:
                if path in was and path not in now:
                    path = ""  # the card was taken out
                cards = [v["path"] for v in volumes if v["card"]]
                if len(cards) == 1:
                    path = cards[0]
            self.card.path = path
            self.card.fill([v for v in volumes if not v["drive"]], "No card found yet")
            self.drive.fill([v for v in volumes if not v["card"]], "No drive found yet")
            if path != before:
                self.assign, self.folder_name = {}, ""
                if path:  # the last card's result does not belong to this one
                    self.finished = False
                    self.say("")
            # A different card can turn up under the same name.
            if replugged or was.get(path, {}).get("free") != now.get(path, {}).get("free"):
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
        if was and job["state"] == "done":
            self.finished = True
        idle = not self.running and not self.finished
        self.go.set_visible(idle)
        self.done_box.set_visible(self.finished)
        self.summary.set_visible(idle)
        if not idle:
            self.warning.set_visible(False)
        self.after.set_visible(idle)
        for widget in (self.device_box, self.places, self.edit_button, self.learn_button,
                       self.flow, self.welcome):
            widget.set_sensitive(not self.running)
        if self.running and not self.awake:
            self.awake = self.get_application().inhibit(
                self, Gtk.ApplicationInhibitFlags.SUSPEND, "Copying footage")
        elif not self.running and self.awake:
            self.get_application().uninhibit(self.awake)
            self.awake = 0
        if self.running:
            self.job = job
            self.note.set_text(job["note"])
            self.cancel_button.set_sensitive(job["phase"] != "Stopping…")
            self.status.set_text(f"{job['phase']} {job['file']}")
            self.bar.set_fraction(job["done"] / job["total"])
            self.say("")
        elif was:
            result = job.get("result", {})
            good = job["state"] == "done" and not result.get("problems")
            self.say(job["message"], "success" if good else "error")
            self.config = core.load_config()
            if job["state"] == "done":
                self.result_folder = result["open"]
                self.folder_name = ""
                self.assign = {}
            self.refresh_preview()

    def save_settings(self):
        self.finished = False
        try:
            self.engine.save(self.drive.path, self.delete_after, self.config["devices"])
            self.say("")
        except (core.PayloadError, OSError) as e:
            self.say(str(e), "error")
        self.config = core.load_config()
        self.drive.show(self.config["destination"])  # what is on screen is what is saved

    def settings_changed(self):
        if getattr(self, "loading", False) or self.config is None:
            return
        self.save_settings()
        self.refresh_preview()

    def refresh_preview(self):
        self.sequence += 1
        mine = self.sequence
        self.ready = False
        self.go.set_sensitive(False)
        if self.running or not self.config:
            return
        if self.finished:  # do not offer the same card again right beside "Done"
            self.flow.set_visible(False)
            self.summary.set_text("")
            self.warning.set_visible(False)
            return
        self.summary.set_text("Reading the card…" if self.card.path else "")
        source, device, folder = self.card.path, self.device, self.folder_name
        assign = dict(self.assign)
        names = [d["name"] for d in self.config["devices"]]

        def show(info, error):
            if mine != self.sequence or self.running:
                return
            self.info = info
            self.summary.set_text(error or info["text"])
            self.warning.set_text(info["warning"] if info else "")
            self.warning.set_visible(bool(self.warning.get_text()))
            self.ready = bool(info and info["ready"])
            self.go.set_sensitive(self.ready)
            self.show_fate()
            if info:
                self.flow.show(info["flow"], names)
            else:
                self.flow.set_visible(False)
        in_background(lambda: self.engine.preview(source, device, folder, assign), show)

    def offload(self):
        """Start the copy. If files would be deleted, say so first and offer to keep them."""
        if not self.ready:
            return
        if not self.delete_radio.get_active():
            self.begin(False)
            return
        words = self.info["confirm"]
        details = Gtk.Label(label=words["body"], wrap=True, xalign=0)
        details.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        ask = Adw.AlertDialog(heading=words["title"], extra_child=details)
        ask.add_response("delete", "Copy, then delete from card")
        ask.add_response("keep", "Copy only, delete nothing")
        ask.add_response("cancel", "Cancel")
        ask.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_default_response("keep")
        ask.set_close_response("cancel")
        self.confirm_dialog = ask

        def answered(_, response):
            if response != "cancel":
                self.begin(response == "delete")
        ask.connect("response", answered)
        ask.present(self)

    def begin(self, delete):
        self.ready = False
        self.go.set_sensitive(False)
        source, device, folder = self.card.path, self.device, self.folder_name
        assign, token = dict(self.assign), self.info["token"]

        def started(_, error):
            if error:
                self.say(error, "error")
                self.refresh_preview()
            else:
                self.running = True  # so a very quick job still reports its result
                self.show_job(self.engine.job)
        in_background(lambda: self.engine.start(source, device, folder, assign, delete, token), started)

    # ---------------------------------------------------------------- learning

    def open_learn(self):
        """Say what Learn does before a bare folder picker appears."""
        ask = Adw.AlertDialog(
            heading="Learn from your footage",
            body="Choose a folder of footage you have already sorted, such as your whole external "
                 "drive. Payload looks at the file names to learn which device each kind came from, "
                 "then shows you what it found.\n\nIt only looks. Nothing is copied, moved or deleted.")
        ask.add_response("cancel", "Cancel")
        ask.add_response("choose", "Choose folder…")
        ask.set_response_appearance("choose", Adw.ResponseAppearance.SUGGESTED)
        ask.set_default_response("choose")
        ask.connect("response", lambda _, response: response == "choose" and choose_folder(
            self, "Choose a folder of footage you have already sorted", self.learn_from))
        ask.present(self)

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
        save = Gtk.Button(label="Remember these", sensitive=bool(entries))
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
            self.finished = False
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

    def open_settings(self, at_devices=False):
        dialog = Adw.Dialog(title="Settings", content_height=720, content_width=620)
        page = Adw.PreferencesPage()
        chosen = {"card": self.card.path, "drive": self.drive.path}

        group = Adw.PreferencesGroup(
            title="Devices and folder names",
            description="Open a device to change its folder names or the files it is recognised by. "
                        "Folder names follow how the drive is already organised. For your own style, "
                        "type a pattern such as {device} {n}. You can use {n:03} {date} {year} {month} "
                        "{day}, and / for folders inside folders.\n\n"
                        "Looking at the drive…")
        plain = group.get_description().removesuffix("Looking at the drive…")
        in_background(self.engine.found, lambda found, problem: group.set_description(
            plain + GLib.markup_escape_text(found["text"] if found else problem)))
        page.add(group)
        rows = []

        def add(device, expanded=False, known=False):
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
            item = (name, number, pattern, skip, keep, recognise, device["name"] if known else None)
            remove = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Remove device")
            remove.add_css_class("flat")
            remove.connect("clicked", lambda _: (group.remove(row), rows.remove(item)))
            row.add_suffix(remove)
            group.add(row)
            rows.append(item)

        for device in self.config["devices"]:
            add(device, known=True)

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
                        "keep_folders": keep.get_active(), "recognise": recognise.get_text(),
                        "was": was}
                       for name, number, pattern, skip, keep, recognise, was in rows]
            try:
                self.engine.save(chosen["drive"], self.delete_after, devices,
                                 marker.get_text(), card_names.get_text(), ignore_names.get_text(),
                                 check_updates.get_active())
            except (core.PayloadError, OSError) as problem:
                error.set_text(str(problem))
                error.set_visible(True)
                return
            self.config = core.load_config()
            if chosen["card"] != self.card.path:
                self.assign = {}
            self.folder_name = name_once.get_text().strip()
            self.finished = False
            self.drive.show(self.config["destination"])
            self.card.show(chosen["card"])
            self.draw_devices()
            self.refresh_preview()
            dialog.close()
        save.connect("clicked", commit)
        buttons.append(more)
        buttons.append(common)
        actions.add(buttons)
        page.add(actions)

        once = Adw.PreferencesGroup(
            title="Next copy only",
            description="Name the folder yourself, just this once. Leave blank for automatic.")
        name_once = Adw.EntryRow(title="Folder name", text=self.folder_name)
        once.add(name_once)
        page.add(once)

        places = Adw.PreferencesGroup(
            title="Locations",
            description="Cards and drives are found automatically. Pick a folder here to use "
                        "somewhere else.")
        for key, title in (("card", "Copy from (SD card)"), ("drive", "Copy to (external drive)")):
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

        advanced = Adw.PreferencesGroup(
            title="Advanced",
            description="For drives, type words from the drive's name, separated by spaces.")
        marker = Adw.EntryRow(title="Tag added to a folder while it is copying",
                              text=self.config["marker"].strip())
        card_names = Adw.EntryRow(title="Always treat drives named like this as cards",
                                  text=self.config["card_names"])
        ignore_names = Adw.EntryRow(title="Never list drives named like this",
                                    text=self.config["ignore_names"])
        for row in (marker, card_names, ignore_names):
            advanced.add(row)
        page.add(advanced)

        # Save stays in view: changes made higher up are lost without it.
        foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=8,
                       margin_bottom=12, margin_start=12, margin_end=12)
        error.set_visible(False)
        foot.append(error)
        ends = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        cancel = Gtk.Button(label="Cancel", css_classes=["pill"])
        cancel.connect("clicked", lambda _: dialog.close())
        save.add_css_class("pill")
        ends.append(cancel)
        ends.append(save)
        foot.append(ends)
        view = Adw.ToolbarView(content=page, bottom_bar_style=Adw.ToolbarStyle.RAISED_BORDER)
        view.add_top_bar(Adw.HeaderBar())
        view.add_bottom_bar(foot)
        dialog.set_child(view)
        dialog.present(self)
        if at_devices:
            GLib.timeout_add(300, lambda: more.grab_focus() and False)

    # ---------------------------------------------------------------- closing

    def _on_close(self, _):
        if not self.engine.busy():
            return False
        ask = Adw.AlertDialog(heading="Stop the copy?",
                              body=self.job["closing"])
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
