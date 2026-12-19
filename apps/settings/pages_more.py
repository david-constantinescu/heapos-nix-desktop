"""The pages that come from options.py, and the Storage and Default Apps pages."""
import json
import os
import shutil

from gi.repository import Adw, Gio, GLib, Gtk

import options
import settingslib
from window_tools import run_command

MACHINE_FILE = "/etc/heap/local/machine.json"
FEDORA = os.path.exists("/usr/share/heapos/edition")


def row(title, subtitle="", *suffixes):
    widget = Adw.ActionRow(title=title, subtitle=subtitle)
    widget.set_subtitle_lines(0)
    for suffix in suffixes:
        widget.add_suffix(suffix)
    return widget


def push_button(label, on_click, suggested=False):
    widget = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    if suggested:
        widget.add_css_class("suggested-action")
    widget.connect("clicked", lambda _b: on_click())
    return widget


class Page:
    def __init__(self, window):
        self.window = window
        self.widget = Adw.PreferencesPage()
        self.build()

    def group(self, title="", description=""):
        group = Adw.PreferencesGroup(title=title, description=description)
        self.widget.add(group)
        return group

    def refresh(self):
        pass

    def set_busy(self, busy):
        pass


# ---------------------------------------------------------------- the pages made from options.py

class OptionsPage(Page):
    name = ""

    def build(self):
        self.updating = True
        self.rows = {}
        about = next(p[3] for p in options.PAGES if p[0] == self.name)
        groups = {}
        for option in options.options_for(self.name):
            if option.group not in groups:
                groups[option.group] = self.group(option.group, about if not groups else "")
            if option.kind == options.SWITCH:
                widget = Adw.SwitchRow(title=option.title, subtitle=option.subtitle)
                widget.connect("notify::active", self.on_switch, option)
            else:
                widget = Adw.ComboRow(title=option.title, subtitle=option.subtitle,
                                      model=Gtk.StringList.new([label for _value, label in option.choices]))
                widget.connect("notify::selected", self.on_choice, option)
            groups[option.group].add(widget)
            self.rows[option.id] = widget
        self.extras()
        self.updating = False

    def extras(self):
        """A page may add more below the options."""

    def current(self):
        """Every option's present value: the saved ones, and for the whole computer what it says itself."""
        values = options.load(options.path(os.environ))
        for option in options.OPTIONS:
            if option.target == "helper":
                values[option.id] = bool(settingslib.machine_value(MACHINE_FILE, option.key, option.default))
        return values

    def refresh(self):
        def work():
            values = self.current()
            if self.name == "notifications":
                status, out, _ = run_command(["makoctl", "mode"])
                values["do_not_disturb"] = status == 0 and "do-not-disturb" in out
            return values

        def done(values):
            self.updating = True
            for option in options.options_for(self.name):
                widget = self.rows[option.id]
                if option.kind == options.SWITCH:
                    widget.set_active(bool(values[option.id]))
                else:
                    wanted = [value for value, _label in option.choices].index(values[option.id])
                    widget.set_selected(wanted)
            self.updating = False

        self.window.background(work, done)

    def on_switch(self, widget, _param, option):
        if not self.updating:
            self.window.set_option(option, widget.get_active(), lambda ok: None if ok else self.refresh())

    def on_choice(self, widget, _param, option):
        if not self.updating:
            self.window.set_option(option, option.choices[widget.get_selected()][0],
                                   lambda ok: None if ok else self.refresh())

    def set_busy(self, busy):
        for option in options.options_for(self.name):
            if option.target == "helper":
                self.rows[option.id].set_sensitive(not busy)


def options_page(page_name):
    return type("%sPage" % page_name.title(), (OptionsPage,), {"name": page_name})


class PrivacyPage(OptionsPage):
    name = "privacy"

    def extras(self):
        disk = self.group("This computer")
        self.encryption = row("Disk encryption", "Checking…")
        disk.add(self.encryption)
        self.lock = row("Lock screen", "Super + L locks at once. The password is asked when waking, see Energy.")
        disk.add(self.lock)

    def refresh(self):
        super().refresh()

        def work():
            status, out, _ = run_command(["lsblk", "-no", "TYPE"])
            return status == 0 and "crypt" in out.split()

        self.window.background(work, lambda on: self.encryption.set_subtitle(
            "On: the drive is locked until you give its passphrase" if on
            else "Off: anyone who takes the drive can read it"))

    def on_switch(self, widget, _param, option):
        if self.updating:
            return
        wanted = widget.get_active()
        if option.id == "remote_login" and wanted:
            self.window.confirm(
                "Allow remote login?",
                "Other computers on the network will be able to sign in as you, with a key or your password. "
                "Turn off the password option below to allow keys only.",
                "Turn on", lambda: self.window.set_option(option, True, lambda ok: self.refresh()),
                destructive=False)
            self.updating = True
            widget.set_active(False)  # until the question is answered
            self.updating = False
            return
        super().on_switch(widget, _param, option)


# ---------------------------------------------------------------- storage

class StoragePage(Page):
    FOLDERS = (("Documents", "folder-documents-symbolic"), ("Downloads", "folder-download-symbolic"),
               ("Pictures", "folder-pictures-symbolic"), ("Music", "folder-music-symbolic"),
               ("Videos", "folder-videos-symbolic"), ("Desktop", "user-desktop-symbolic"))

    def build(self):
        drive = self.group("This computer")
        self.bar = Gtk.LevelBar(min_value=0, max_value=1, hexpand=True, valign=Gtk.Align.CENTER)
        self.bar.set_size_request(220, -1)
        self.drive = row("Drive", "…", self.bar)
        drive.add(self.drive)
        folders = self.group("Your folders", "Sizes are worked out in the background and may take a moment.")
        self.sizes = {}
        for name, _icon in self.FOLDERS:
            self.sizes[name] = row(name, "…")
            folders.add(self.sizes[name])
        tidy = self.group("Clean up")
        tidy.add(row("Empty Trash", "Deletes what is in the Trash for good",
                     push_button("Empty…", self.empty_trash)))
        tidy.add(row("Open the Files app", "", push_button("Open", lambda: self.window.launch(["nautilus"], "Files"))))

    def refresh(self):
        def work():
            usage = shutil.disk_usage("/")
            home = os.path.expanduser("~")
            sizes = {}
            for name, _icon in self.FOLDERS:
                path = os.path.join(home, name)
                if not os.path.isdir(path):
                    sizes[name] = None
                    continue
                status, out, _ = run_command(["du", "-sb", path], timeout=60)
                sizes[name] = int(out.split()[0]) if status == 0 and out.split() else None
            return usage, sizes

        def done(result):
            usage, sizes = result
            self.drive.set_subtitle("%s free of %s" % (settingslib.size_words(usage.free),
                                                       settingslib.size_words(usage.total)))
            self.bar.set_value(usage.used / usage.total if usage.total else 0)
            for name, size in sizes.items():
                self.sizes[name].set_subtitle(settingslib.size_words(size) if size is not None else "Not there")

        self.window.background(work, done)

    def empty_trash(self):
        self.window.confirm("Empty the Trash?", "Everything in the Trash is deleted for good.", "Empty Trash",
                            lambda: self.window.command(["gio", "trash", "--empty"], None,
                                                        "The Trash could not be emptied"),
                            destructive=True)


# ---------------------------------------------------------------- default apps

class DefaultsPage(Page):
    # what to choose, and every type that choice sets
    KINDS = (
        ("Web browser", "Opens links and web pages", ("x-scheme-handler/https", "x-scheme-handler/http", "text/html")),
        ("Mail", "Opens email addresses", ("x-scheme-handler/mailto",)),
        ("Files", "Opens folders", ("inode/directory",)),
        ("Text editor", "Opens text files", ("text/plain",)),
        ("Documents", "Opens PDF files", ("application/pdf",)),
        ("Photos", "Opens pictures", ("image/png", "image/jpeg")),
        ("Music", "Opens songs", ("audio/mpeg", "audio/flac")),
        ("Video", "Opens movies", ("video/mp4", "video/x-matroska")),
    )

    def build(self):
        group = self.group("Open with", "Which app opens each kind of thing.")
        self.combos, self.choices, self.updating = {}, {}, True
        for title, subtitle, types in self.KINDS:
            combo = Adw.ComboRow(title=title, subtitle=subtitle, model=Gtk.StringList.new([]))
            combo.connect("notify::selected", self.on_choice, title)
            group.add(combo)
            self.combos[title] = combo
        self.updating = False

    def refresh(self):
        self.updating = True
        for title, _subtitle, types in self.KINDS:
            apps = [a for a in Gio.AppInfo.get_all_for_type(types[0]) if a.should_show()]
            default = Gio.AppInfo.get_default_for_type(types[0], False)
            self.choices[title] = apps
            combo = self.combos[title]
            combo.set_model(Gtk.StringList.new([a.get_display_name().lower() for a in apps]))
            if default is not None:
                for index, app in enumerate(apps):
                    if app.get_id() == default.get_id():
                        combo.set_selected(index)
            combo.set_sensitive(bool(apps))
        self.updating = False

    def on_choice(self, combo, _param, title):
        if self.updating:
            return
        apps = self.choices.get(title) or []
        index = combo.get_selected()
        if not 0 <= index < len(apps):
            return
        types = next(kind[2] for kind in self.KINDS if kind[0] == title)
        try:
            for content_type in types:
                apps[index].set_as_default_for_type(content_type)
        except GLib.Error as error:
            self.window.toast("Could not change that: %s" % error.message)
            return
        self.window.toast("%s now opens with %s" % (title, apps[index].get_display_name().lower()))


# ---------------------------------------------------------------- ad blocker

class AdblockPage(Page):
    """The system-wide ad blocker (scripts/heap-adblock)."""
    LEVELS = (("light", "Light"), ("normal", "Normal"), ("strict", "Strict"))

    def build(self):
        self.updating = True
        main = self.group("For the whole computer",
                          "Blocks advertising, tracking and malware addresses in every app. "
                          "In Firefox, uBlock Origin and SponsorBlock also take care of video ads and sponsor parts.")
        self.enabled = Adw.SwitchRow(title="Block ads and trackers")
        self.enabled.connect("notify::active", lambda *_a: self.change("on" if self.enabled.get_active() else "off"))
        main.add(self.enabled)
        self.level = Adw.ComboRow(title="How much to block",
                                  subtitle="Strict may break a few websites",
                                  model=Gtk.StringList.new([title for _key, title in self.LEVELS]))
        self.level.connect("notify::selected", lambda *_a: self.change("level", self.LEVELS[self.level.get_selected()][0]))
        main.add(self.level)
        self.list = row("Block list", "…", push_button("Update now", lambda: self.change("update")))
        main.add(self.list)
        self.lists = {}
        for key, title, about in (("allow", "Allowed addresses", "Never blocked, for a site that stops working"),
                                  ("block", "Blocked addresses", "Your own, on top of the list")):
            group = self.group(title, about)
            entry = Adw.EntryRow(title="Add an address, such as example.com", show_apply_button=True)
            entry.connect("apply", self.add, key)
            group.add(entry)
            self.lists[key] = (group, [])
        self.updating = False

    def add(self, entry, key):
        name = entry.get_text().strip().lower()
        if name:
            entry.set_text("")
            self.change(key, name)

    def change(self, *arguments):
        if self.updating:
            return
        self.widget.set_sensitive(False)
        pkexec = "/run/wrappers/bin/pkexec" if os.path.exists("/run/wrappers/bin/pkexec") else "pkexec"

        def done(ok, _out, _err):
            self.widget.set_sensitive(True)
            self.refresh()

        self.window.command([pkexec, "heap-adblock", *arguments], done, "The ad blocker was not changed", timeout=300)

    def refresh(self):
        def done(ok, out, _err):
            try:
                values = json.loads(out) if ok else None
            except ValueError:
                values = None
            self.widget.set_sensitive(values is not None)
            if values is None:
                self.list.set_subtitle("The ad blocker is not installed on this computer")
                return
            self.updating = True
            self.enabled.set_active(values["enabled"])
            self.level.set_selected([key for key, _title in self.LEVELS].index(values["level"]))
            when = GLib.DateTime.new_from_unix_local(values["updated"]).format("%e %B") if values["updated"] else None
            self.list.set_subtitle("{:,} addresses, updated {}".format(values["count"], when.strip())
                                   if when else "Not downloaded yet. It downloads shortly after start-up.")
            for key, (group, rows) in self.lists.items():
                for old in rows:
                    group.remove(old)
                rows.clear()
                for name in values[key]:
                    remove = push_button("Remove", lambda n=name, k=key: self.change("un" + k, n))
                    rows.append(row(name, "", remove))
                    group.add(rows[-1])
            self.updating = False

        self.window.command(["heap-adblock", "status"], done)


PAGE_TYPES = {name: options_page(name) for name, _t, _i, _a in options.PAGES}
PAGE_TYPES["privacy"] = PrivacyPage
PAGE_TYPES["storage"] = StoragePage
PAGE_TYPES["defaults"] = DefaultsPage
PAGE_TYPES["adblock"] = AdblockPage
