"""One class per page. Each has .widget, refresh() and set_busy(busy)."""
import glob
import json
import os
import platform
import shutil
import time

from gi.repository import GdkPixbuf, Adw, Gdk, Gio, GLib, Gtk

import settingslib
from window_tools import last_line, read_file, run_command

MACHINE_FILE = "/etc/heap/local/machine.json"
DRIVERS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "drivers.json")
STATUS_FILE = "/var/lib/heap-update/status.json"


def date_words(timestamp):
    when = time.localtime(timestamp)
    return "%s %d, %d at %d:%02d %s" % (time.strftime("%B", when), when.tm_mday, when.tm_year,
                                        when.tm_hour % 12 or 12, when.tm_min, "PM" if when.tm_hour >= 12 else "AM")


def button(label, on_click, suggested=False, destructive=False):
    widget = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    if suggested:
        widget.add_css_class("suggested-action")
    if destructive:
        widget.add_css_class("destructive-action")
    widget.connect("clicked", lambda _b: on_click())
    return widget


def row(title, subtitle="", *suffixes):
    """A row whose text is shown as written (network names may contain & or <)."""
    widget = Adw.ActionRow()
    widget.set_use_markup(False)
    widget.set_title(title)
    widget.set_subtitle(subtitle)
    for suffix in suffixes:
        widget.add_suffix(suffix)
    return widget


def searchable_combo(title, labels):
    combo = Adw.ComboRow(title=title, model=Gtk.StringList.new(labels))
    combo.set_use_markup(False)
    combo.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
    combo.set_enable_search(True)
    return combo


class Page:
    def __init__(self, window):
        self.window = window
        self.widget = Adw.PreferencesPage()
        self.build()

    def group(self, title="", description=""):
        group = Adw.PreferencesGroup(title=title, description=description)
        self.widget.add(group)
        return group

    def build(self):
        raise NotImplementedError

    def refresh(self):
        pass

    def set_busy(self, busy):
        pass


# ---------------------------------------------------------------- dock and control center

class DockPage(Page):
    def build(self):
        self.updating = True
        self.path = settingslib.dock_path(os.environ)
        self.switches = {}
        for title, description, rows in (
                ("Clock", "The date and time in the right corner", (
                    ("clock24", "24-hour time", "18:41 instead of 6:41 PM, here and on the lock screen"),
                    ("date", "Show the date", ""),
                    ("seconds", "Show seconds", ""))),
                ("Dock", "The bar along the top", (
                    ("player", "Now playing", "What is playing, in the middle"),
                    ("battery_percent", "Battery percentage", "The number inside the battery"))),
                ("After a restart", "", (
                    ("reopen_windows", "Reopen apps and windows", "What was open comes back when you log in"),))):
            group = self.group(title, description)
            for key, name, hint in rows:
                switch = Adw.SwitchRow(title=name, subtitle=hint)
                switch.connect("notify::active", self.on_switch, key)
                group.add(switch)
                self.switches[key] = switch
        center = self.group("Control Center", "It hangs from the top right corner. Right-click inside it, or use "
                                              "the button here, to add, remove, resize or rearrange controls.")
        center.add(row("Arrange the controls", "Opens the Control Center ready to edit",
                       button("Edit…", self.edit_controls, suggested=True)))
        center.add(row("Restore the usual controls", "Puts every control back where it started",
                       button("Restore", self.restore)))
        self.updating = False

    def refresh(self):
        self.updating = True
        saved = settingslib.read_dock(self.path)
        for key, switch in self.switches.items():
            switch.set_active(settingslib.dock_value(saved, key))
        self.updating = False

    def on_switch(self, switch, _property, key):
        if self.updating:
            return
        value = switch.get_active()
        try:
            settingslib.write_dock(self.path, key, value)
            if key == "clock24":
                with open(os.path.join(os.path.dirname(self.path), "clock-format"), "w") as handle:
                    handle.write(settingslib.clock_format(value) + "\n")
        except OSError as error:
            self.window.toast("Could not save that: %s" % error)
            return
        if key == "clock24":  # and the apps that show a time of their own
            format = "24h" if value else "12h"
            schemas = ("org.gnome.desktop.interface", "org.gtk.Settings.FileChooser",
                       "org.gtk.gtk4.Settings.FileChooser")
            self.window.background(lambda: [run_command(["gsettings", "set", schema, "clock-format", format])
                                            for schema in schemas], lambda _results: None)

    def edit_controls(self):
        self.window.command(["gapplication", "action", "org.heapos.Dock", "edit-controls"], None,
                            "The Control Center could not be opened")

    def restore(self):
        try:
            settingslib.write_dock(self.path, "controls", None)
        except OSError as error:
            self.window.toast("Could not save that: %s" % error)
            return
        self.window.toast("The Control Center is as it was at first")


# ---------------------------------------------------------------- appearance

class AppearancePage(Page):
    def build(self):
        self.updating = True

        accent = self.group("Accent color",
                            "Used for highlights, buttons and window borders. Apps that are already "
                            "open show the new color the next time you start them.")
        swatches = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9,
                               min_children_per_line=5, column_spacing=6, row_spacing=6,
                               margin_bottom=12, homogeneous=True)
        self.checks = {}
        for name, color in settingslib.ACCENTS:
            check = Gtk.Image.new_from_icon_name("object-select-symbolic")
            check.set_opacity(0)
            swatch = Gtk.Button(child=check, tooltip_text=name, halign=Gtk.Align.CENTER,
                                valign=Gtk.Align.CENTER)
            swatch.add_css_class("swatch")
            swatch.add_css_class("swatch-" + color[1:])
            swatch.connect("clicked", self.on_swatch, color)
            swatches.append(swatch)
            self.checks[color] = check
        accent.add(swatches)
        self.custom_accent = self.color_button("Choose an accent color", self.on_custom_accent)
        accent.add(row("Custom color", "Pick any color you like", self.custom_accent))

        wallpaper = self.group("Wallpaper")
        self.preview = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.COVER,
                                   height_request=190, margin_bottom=12)
        self.preview.add_css_class("card")
        wallpaper.add(self.preview)
        self.marks = {}
        for kind in ("default", "picture", "color", "none"):
            mark = Gtk.Image.new_from_icon_name("object-select-symbolic")
            mark.set_opacity(0)
            self.marks[kind] = mark
        self.picture_row = row("Your own picture", "PNG or JPEG", self.marks["picture"],
                               button("Choose…", self.choose_picture))
        self.plain = self.color_button("Choose a background color", self.on_plain_color)
        wallpaper.add(row("National parks", "A photo from the collection below", self.marks["default"],
                          button("Use", lambda: self.set_wallpaper("default"))))
        self.rotate = Adw.ComboRow(title="Change the park photo", model=Gtk.StringList.new(
            ["Never", "Every day", "Every week", "Every month"]))
        self.rotate.connect("notify::selected", self.on_rotate)
        wallpaper.add(self.rotate)
        wallpaper.add(self.photo_grid())
        wallpaper.add(self.picture_row)
        wallpaper.add(row("Plain color", "One color, no picture", self.marks["color"], self.plain,
                          button("Use", self.use_plain_color)))
        wallpaper.add(row("No picture", "The plain dark background", self.marks["none"],
                          button("Use", lambda: self.set_wallpaper("none"))))
        self.updating = False

    def color_button(self, title, on_change):
        widget = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(title=title, with_alpha=False),
                                       valign=Gtk.Align.CENTER)
        widget.connect("notify::rgba", lambda w, _p: None if self.updating else on_change(self.hex_of(w)))
        return widget

    @staticmethod
    def hex_of(color_button):
        color = color_button.get_rgba()
        return "#%02x%02x%02x" % tuple(round(v * 255) for v in (color.red, color.green, color.blue))

    def photo_grid(self):
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                           min_children_per_line=3, column_spacing=6, row_spacing=6,
                           margin_top=6, margin_bottom=6, homogeneous=True)
        folder = os.environ.get("HEAP_WALLPAPER_DIR") or ""
        names = sorted(n for n in os.listdir(folder)
                       if n.endswith(".jpg")) if os.path.isdir(folder) else []
        for name in names:
            path = os.path.join(folder, name)
            small = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 320, 200, True)
            picture = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(small))
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_size_request(120, 75)
            choose = Gtk.Button(child=picture, tooltip_text=name[:-4].replace("-", " ").title())
            choose.add_css_class("flat")
            choose.connect("clicked", lambda _b, p=path: self.set_wallpaper(p))
            grid.append(choose)
        return grid

    def on_rotate(self, combo, _param):
        if not self.updating:
            self.window.theme_command(["rotate", ("never", "daily", "weekly", "monthly")[combo.get_selected()]])

    def on_swatch(self, _button, color):
        self.window.theme_command(["accent", color])

    def on_custom_accent(self, color):
        self.window.theme_command(["accent", color])

    def set_wallpaper(self, value):
        self.window.theme_command(["wallpaper", value])

    def on_plain_color(self, color):
        self.set_wallpaper(color)

    def use_plain_color(self):
        self.set_wallpaper(self.hex_of(self.plain))

    def choose_picture(self):
        pictures = Gtk.FileFilter(name="Pictures")
        pictures.add_mime_type("image/png")
        pictures.add_mime_type("image/jpeg")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(pictures)
        dialog = Gtk.FileDialog(title="Choose a wallpaper", filters=filters, default_filter=pictures)
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder and os.path.isdir(folder):
            dialog.set_initial_folder(Gio.File.new_for_path(folder))
        dialog.open(self.window, None, self.on_picture_chosen)

    def on_picture_chosen(self, dialog, result):
        try:
            chosen = dialog.open_finish(result)
        except GLib.Error as error:
            closed = error.domain == "gtk-dialog-error-quark" and error.code != 0  # 0 = it failed
            if not closed:
                self.window.toast("Could not open the picture: %s" % error.message)
            return
        path = chosen.get_path()
        if not path:
            self.window.toast("Choose a picture stored on this computer")
            return
        self.set_wallpaper(path)

    def show_theme(self, theme):
        self.updating = True
        self.rotate.set_selected(("never", "daily", "weekly", "monthly").index(theme.get("rotate", "never")))
        for color, check in self.checks.items():
            check.set_opacity(1 if color == theme["accent"] else 0)
        rgba = Gdk.RGBA()
        rgba.parse(theme["accent"])
        self.custom_accent.set_rgba(rgba)

        choice = theme.get("wallpaper")
        if choice is None:
            kind = "default"
        elif choice == "none":
            kind = "none"
        elif choice.startswith("#"):
            kind = "color"
            plain = Gdk.RGBA()
            plain.parse(choice)
            self.plain.set_rgba(plain)
        else:
            kind = "picture"
        for name, mark in self.marks.items():
            mark.set_opacity(1 if name == kind else 0)
        self.picture_row.set_subtitle(os.path.basename(choice) if kind == "picture" else "PNG or JPEG")
        self.show_preview()
        self.updating = False

    def show_preview(self):
        """Ask what swaybg was started with: that is what is really on the screen."""
        def work():
            try:
                names = os.listdir("/proc")
            except OSError:
                return None
            for name in names:
                if not name.isdigit():
                    continue
                try:
                    if os.stat("/proc/" + name).st_uid != os.getuid():
                        continue
                    with open("/proc/%s/cmdline" % name, "rb") as handle:
                        argv = handle.read().decode("utf-8", "replace").split("\0")
                except OSError:
                    continue
                if "swaybg" in os.path.basename(argv[0]) and "-i" in argv[:-1]:
                    return argv[argv.index("-i") + 1]
            return None

        def done(path):
            picture = path and os.path.isfile(path)
            self.preview.set_visible(bool(picture))
            if picture:
                self.preview.set_filename(path)

        # swaybg needs a moment to be replaced after a change
        GLib.timeout_add(900, lambda: self.window.background(work, done) or False)

    def refresh(self):
        if self.window.theme:
            self.window.theme_command([])


# ---------------------------------------------------------------- displays

class DisplaysPage(Page):
    def build(self):
        self.screens = self.group("Connected screens")
        self.rows = []
        tools = self.group("Arrange", "Change resolution, scale, rotation and where each screen sits. "
                                      "Press Apply in that window; your layout is remembered.")
        tools.add(row("Display arrangement", "Opens the screen layout tool",
                      button("Open", self.open_tool, suggested=True)))

    def open_tool(self):
        if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            self.window.toast("The screen layout tool only works in the HeapOS desktop")
            return
        try:
            os.makedirs(os.path.expanduser("~/.config/hypr"), exist_ok=True)
        except OSError as error:
            self.window.toast("Could not prepare the layout folder: %s" % error.strerror)
            return
        self.window.launch(["nwg-displays"], "The screen layout tool")

    def refresh(self):
        def done(ok, out, err):
            try:
                monitors = json.loads(out) if ok else []
            except ValueError:
                monitors = []
            for old in self.rows:
                self.screens.remove(old)
            self.rows = []
            for monitor in monitors:
                detail = "%sx%s at %.0f Hz, scale %g" % (
                    monitor.get("width"), monitor.get("height"),
                    monitor.get("refreshRate", 0), monitor.get("scale", 1))
                self.rows.append(row(monitor.get("description") or monitor.get("name", "Screen"), detail))
            if not self.rows:
                self.rows.append(row("No screen information", "Could not ask the desktop about screens"))
            for new in self.rows:
                self.screens.add(new)

        self.window.command(["hyprctl", "-j", "monitors"], done)


# ---------------------------------------------------------------- network

class NetworkPage(Page):
    def build(self):
        self.updating = False
        self.connecting = False
        status = self.group("Connection")
        self.status = row("Status", "Checking…")
        status.add(self.status)
        self.radio = Adw.SwitchRow(title="Wi-Fi")
        self.radio.connect("notify::active", self.on_radio)
        status.add(self.radio)

        self.networks = self.group("Wi-Fi networks")
        self.scan = button("Scan again", lambda: self.refresh(rescan=True))
        self.networks.set_header_suffix(self.scan)
        self.rows = []

        more = self.group("More")
        more.add(row("Advanced network settings", "Wired, VPN, addresses and saved networks",
                     button("Open", lambda: self.window.launch(["nm-connection-editor"],
                                                              "Network settings"))))

    def on_radio(self, switch, _param):
        if self.updating:
            return
        wanted = "on" if switch.get_active() else "off"

        def done(ok, out, err):
            GLib.timeout_add(2500, lambda: self.refresh() or False)

        self.window.command(["nmcli", "radio", "wifi", wanted], done, "Could not switch Wi-Fi " + wanted)

    def refresh(self, rescan=False):
        self.scan.set_sensitive(False)

        def work():
            return (run_command(["nmcli", "radio", "wifi"]),
                    run_command(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device", "status"]),
                    run_command(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]),
                    run_command(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi",
                                 "list", "--rescan", "yes" if rescan else "auto"], timeout=40))

        def done(result):
            radio, status, saved, wifi = result
            self.scan.set_sensitive(True)
            if status[0] != 0:
                self.status.set_subtitle(last_line(status[2], "The network service is not answering"))
            else:
                self.status.set_subtitle(settingslib.connection_summary(status[1]))
            self.updating = True
            self.radio.set_active(radio[1].strip() == "enabled")
            self.updating = False
            self.show_networks(settingslib.parse_wifi(wifi[1]) if wifi[0] == 0 else [],
                               settingslib.saved_wifi(saved[1]), radio[1].strip() == "enabled")

        self.window.background(work, done)

    def show_networks(self, networks, saved, radio_on):
        for old in self.rows:
            self.networks.remove(old)
        self.rows = []
        for network in networks[:30]:
            lock = "Password needed" if network["security"] else "Open"
            detail = "%s, %s" % (settingslib.signal_words(network["signal"]),
                                 "saved" if network["ssid"] in saved else lock.lower())
            if network["active"]:
                suffix = Gtk.Label(label="Connected", valign=Gtk.Align.CENTER)
                suffix.add_css_class("accent")
            else:
                suffix = button("Connect", lambda n=network: self.connect_to(n, n["ssid"] in saved))
            self.rows.append(row(network["ssid"], detail, suffix))
        if not self.rows:
            self.rows.append(row("No networks to show",
                                 "Press Scan again" if radio_on else "Wi-Fi is off or not available"))
        for new in self.rows:
            self.networks.add(new)

    def connect_to(self, network, known):
        if self.connecting:
            self.window.toast("Already connecting, one moment")
            return
        name = network["ssid"]
        if "802.1X" in network["security"] and not known:
            self.window.toast("This network needs a user name. Use Advanced network settings.")
            return
        if known:
            self.attempt([["nmcli", "--wait", "30", "connection", "up", "id", name]], network, retry=True)
        elif network["security"]:
            self.ask_password(name, lambda password: self.attempt(
                [["nmcli", "--wait", "30", "device", "wifi", "connect", name, "password", password]],
                network, forget_on_failure=True))
        else:
            self.attempt([["nmcli", "--wait", "30", "device", "wifi", "connect", name]], network,
                         forget_on_failure=True)

    def attempt(self, commands, network, retry=False, forget_on_failure=False):
        name = network["ssid"]
        self.connecting = True
        self.window.toast("Connecting to %s…" % name)

        def work():
            result = (0, "", "")
            for command in commands:
                result = run_command(command, timeout=45)
                if result[0] != 0:
                    if forget_on_failure:  # do not keep a network saved with a wrong password
                        run_command(["nmcli", "connection", "delete", "id", name])
                    break
            return result

        def done(result):
            self.connecting = False
            status, out, err = result
            if status == 0:
                self.window.toast("Connected to %s" % name)
            elif retry and network["security"] and "802.1X" not in network["security"]:
                self.ask_password(name, lambda password: self.attempt(
                    [["nmcli", "connection", "modify", "id", name, "wifi-sec.psk", password],
                     ["nmcli", "--wait", "30", "connection", "up", "id", name]], network),
                    "The saved password did not work.")
            else:
                self.window.alert("Could not connect to %s" % name,
                                  "Check the password and try again. The system said: %s"
                                  % last_line(err or out))
            self.refresh()

        self.window.background(work, done)

    def ask_password(self, name, then, reason=""):
        dialog = Adw.AlertDialog(heading="Password for %s" % name, body=reason)
        entry = Gtk.PasswordEntry(show_peek_icon=True, activates_default=True)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("go", "Connect")
        dialog.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("go")
        dialog.set_close_response("cancel")

        def on_response(_dialog, response):
            if response != "go":
                return
            password = entry.get_text()
            if len(password) < 8:
                self.window.toast("Wi-Fi passwords have at least 8 characters")
                return
            then(password)

        dialog.connect("response", on_response)
        dialog.present(self.window)
        entry.grab_focus()


# ---------------------------------------------------------------- bluetooth

class BluetoothPage(Page):
    def build(self):
        self.updating = False
        main = self.group("Bluetooth")
        self.power = Adw.SwitchRow(title="Bluetooth", subtitle="Checking…")
        self.power.connect("notify::active", self.on_power)
        main.add(self.power)
        devices = self.group("Devices")
        devices.add(row("Pair and manage devices", "Headphones, keyboards, mice, controllers",
                        button("Open", lambda: self.window.launch(["blueman-manager"],
                                                                 "The Bluetooth manager"))))

    def refresh(self):
        def done(ok, out, err):
            state = settingslib.parse_bluetooth(out)
            self.updating = True
            self.power.set_sensitive(state["present"])
            self.power.set_active(state["powered"])
            self.power.set_subtitle(("On" if state["powered"] else "Off") if state["present"]
                                    else "No Bluetooth adapter found")
            self.updating = False

        self.window.command(["bluetoothctl", "show"], done, timeout=8)

    def on_power(self, switch, _param):
        if self.updating:
            return
        wanted = "on" if switch.get_active() else "off"

        def work():
            if wanted == "on":
                run_command(["rfkill", "unblock", "bluetooth"])
            return run_command(["bluetoothctl", "power", wanted], timeout=10)

        def done(result):
            if result[0] != 0:
                self.window.toast("Could not switch Bluetooth %s: %s"
                                  % (wanted, last_line(result[1] or result[2])))
            self.refresh()

        self.window.background(work, done)


# ---------------------------------------------------------------- sound

class SoundPage(Page):
    def build(self):
        self.updating = False
        self.sections = {
            "sink": self.section("sink", "Output", "Speakers and headphones"),
            "source": self.section("source", "Input", "Microphone"),
        }
        more = self.group("More")
        more.add(row("Advanced sound settings", "Volume for each app, profiles and ports",
                     button("Open", lambda: self.window.launch(["pavucontrol"], "Sound settings"))))

    def section(self, kind, title, description):
        group = self.group(title, description)
        section = {"devices": [], "timer": 0}
        section["combo"] = Adw.ComboRow(title="Device", model=Gtk.StringList.new([]))
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.LEFT)
        scale.set_size_request(280, -1)
        section["scale"] = scale
        section["mute"] = Adw.SwitchRow(title="Mute")
        volume = row("Volume", "", scale)
        section["rows"] = [section["combo"], volume, section["mute"]]
        for widget in section["rows"]:
            group.add(widget)
        section["combo"].connect("notify::selected", self.on_device, kind)
        scale.connect("value-changed", self.on_volume, kind)
        section["mute"].connect("notify::active", self.on_mute, kind)
        return section

    def current(self, kind):
        section = self.sections[kind]
        index = section["combo"].get_selected()
        return section["devices"][index] if 0 <= index < len(section["devices"]) else None

    def on_device(self, _combo, _param, kind):
        device = self.current(kind)
        if self.updating or not device:
            return
        self.window.command(["pactl", "set-default-" + kind, device["name"]],
                            lambda *_: self.refresh(), "Could not change the device")

    def on_volume(self, scale, kind):
        if self.updating or not self.current(kind):
            return
        section = self.sections[kind]
        if section["timer"]:
            GLib.source_remove(section["timer"])

        def send():
            section["timer"] = 0
            device = self.current(kind)
            if device:
                self.window.command(["pactl", "set-%s-volume" % kind, device["name"],
                                     "%d%%" % scale.get_value()], None, "Could not change the volume")
            return False

        section["timer"] = GLib.timeout_add(120, send)

    def on_mute(self, switch, _param, kind):
        device = self.current(kind)
        if self.updating or not device:
            return
        self.window.command(["pactl", "set-%s-mute" % kind, device["name"],
                             "1" if switch.get_active() else "0"], None, "Could not change mute")

    def refresh(self):
        def work():
            return {kind: (run_command(["pactl", "-f", "json", "list", kind + "s"]),
                           run_command(["pactl", "get-default-" + kind]))
                    for kind in ("sink", "source")}

        def done(result):
            self.updating = True
            for kind, (listing, default) in result.items():
                section = self.sections[kind]
                devices = settingslib.parse_audio_devices(listing[1]) if listing[0] == 0 else []
                section["devices"] = devices
                section["combo"].set_model(Gtk.StringList.new([d["description"] for d in devices]))
                for widget in section["rows"]:
                    widget.set_sensitive(bool(devices))
                section["combo"].set_subtitle("" if devices else "No device found")
                if devices:
                    names = [d["name"] for d in devices]
                    chosen = default[1].strip()
                    index = names.index(chosen) if chosen in names else 0
                    section["combo"].set_selected(index)
                    section["scale"].set_value(min(100, devices[index]["volume"]))
                    section["mute"].set_active(devices[index]["mute"])
            self.updating = False

        self.window.background(work, done)


# ---------------------------------------------------------------- keyboard and time zone

class ChoicePage(Page):
    """A searchable list with an Apply button that goes through heap-helper."""
    title = key = group_title = description = ""

    def build(self):
        self.values = []
        self.current = None
        self.busy = False
        group = self.group(self.group_title, self.description)
        self.holder = group
        self.combo = None
        self.apply = button("Apply", self.on_apply, suggested=True)
        self.apply.set_sensitive(False)
        self.apply_row = row("Apply this choice", "Asks for your password and takes a few minutes",
                             self.apply)

    def load(self):
        """([(value, label)], current value). Runs in a thread."""
        raise NotImplementedError

    def refresh(self):
        def done(result):
            choices, current = result
            if not choices:
                if self.combo is None:
                    self.holder.set_description("The list of choices could not be read on this computer.")
                return
            self.current = current
            if self.combo is None:
                self.values = [value for value, _ in choices]
                self.combo = searchable_combo(self.title, [label for _, label in choices])
                self.combo.connect("notify::selected", lambda *_: self.update_button())
                self.holder.add(self.combo)
                self.holder.add(self.apply_row)
            if current in self.values:
                self.combo.set_selected(self.values.index(current))
            self.update_button()

        self.window.background(self.load, done)

    def chosen(self):
        if self.combo is None:
            return None
        index = self.combo.get_selected()
        return self.values[index] if 0 <= index < len(self.values) else None

    def update_button(self):
        chosen = self.chosen()
        self.apply.set_sensitive(not self.busy and chosen is not None and chosen != self.current)

    def set_busy(self, busy):
        self.busy = busy
        self.update_button()

    def on_apply(self):
        value = self.chosen()
        if value is not None:
            self.window.change_system(["set", self.key, value], self.progress_title, self.success,
                                      self.applied)

    def applied(self, ok):
        self.refresh()


class KeyboardPage(ChoicePage):
    title = "Layout"
    key = "keyboard"
    group_title = "Keyboard layout"
    description = "The language of your keys. Type in the list to search."
    progress_title = "Changing the keyboard layout"
    success = "Keyboard layout changed"

    def load(self):
        rules = os.environ.get("HEAP_XKB_RULES") or "/run/current-system/sw/share/X11/xkb/rules/evdev.lst"
        current = (read_file("/etc/heap-keyboard") or "us").strip()
        choices = [(code, "%s (%s)" % (name, code))
                   for code, name in settingslib.parse_layouts(read_file(rules) or "")]
        if choices and current not in [code for code, _ in choices]:
            choices.insert(0, (current, "Current: %s" % current))
        return choices, current

    def build(self):
        super().build()
        scrolling = self.group("Scrolling", "Natural: the page follows your fingers, as on a Mac.")
        self.scroll = {}
        for key, title in (("natural_touchpad", "Natural scrolling on the trackpad"),
                           ("natural_mouse", "Natural scrolling with a mouse")):
            switch = Adw.SwitchRow(title=title)
            switch.connect("notify::active", self.on_scroll, key)
            scrolling.add(switch)
            self.scroll[key] = switch
        self.updating_scroll = False

    def on_scroll(self, switch, _param, key):
        if not self.updating_scroll:
            self.window.theme_command([key, "on" if switch.get_active() else "off"])

    def show_theme(self, theme):
        self.updating_scroll = True
        for key, switch in self.scroll.items():
            switch.set_active(bool(theme.get(key)))
        self.updating_scroll = False

    def refresh(self):
        self.window.theme_command([])
        super().refresh()

    def applied(self, ok):
        if ok:  # Hyprland reads the layout when it loads its settings
            self.window.command(["hyprctl", "reload"], None,
                                "The new layout starts after you log in again")
        super().applied(ok)


class TimeZonePage(ChoicePage):
    title = "Time zone"
    key = "timeZone"
    group_title = "Time zone"
    description = "Type a city in the list to search. The clock in the dock may only follow " \
                  "after you log in again."
    progress_title = "Changing the time zone"
    success = "Time zone changed"

    def load(self):
        status, out, _ = run_command(["timedatectl", "list-timezones"])
        if status != 0:
            out = read_file("/etc/zoneinfo/zone1970.tab") or ""
        zones = settingslib.parse_timezones(out)
        try:
            current = settingslib.timezone_from_link(os.readlink("/etc/localtime"))
        except OSError:
            current = None
        if current and current not in zones:
            zones.insert(0, current)
        return [(zone, zone.replace("_", " ")) for zone in zones], current


# ---------------------------------------------------------------- updates

class UpdatesPage(Page):
    def build(self):
        self.updating = False
        self.busy = False
        self.versions = None
        now = self.group("This system")
        self.version = row("Installed version", "Checking…")
        now.add(self.version)
        self.last = row("Last automatic update", "")
        now.add(self.last)

        actions = self.group("Software Update", "Checking is quick and only touches your apps. Upgrading takes "
                                                 "longer and brings the whole system up to date.")
        self.check = button("Check Now", self.on_check, suggested=True)
        actions.add(row("Check for updates", "Brings your apps up to date: Flatpak apps and, on Fedora, the "
                                              "programs you installed. The system itself stays as it is.", self.check))
        self.upgrade = button("Upgrade…", self.on_upgrade)
        actions.add(row("Upgrade the system", "Brings everything up to date: the system and its programs, HeapOS "
                                               "itself, firmware and apps. Restart afterwards if asked.", self.upgrade))

        auto = self.group("Automatic")
        self.automatic = Adw.SwitchRow(title="Keep the system safe automatically",
                                       subtitle="Security patches are installed in the background without asking, "
                                                "whenever there is a connection")
        self.automatic.connect("notify::active", self.on_automatic)
        auto.add(self.automatic)

        undo = self.group("Undo")
        self.rollback = button("Roll back…", self.on_rollback, destructive=True)
        self.rollback_row = row("Go back to the previous version",
                                "If something stopped working after a change", self.rollback)
        undo.add(self.rollback_row)

    def refresh(self):
        def work():
            return (settingslib.automatic_updates(MACHINE_FILE), settingslib.system_versions(),
                    settingslib.last_update(STATUS_FILE, date_words))

        def done(result):
            automatic, self.versions, last = result
            self.last.set_subtitle(last or "None yet")
            self.updating = True
            if automatic is None:
                self.automatic.set_subtitle("The current setting could not be read")
            else:
                self.automatic.set_active(automatic)
            self.updating = False
            if self.versions and self.versions["current"] is None:  # Fedora has no version numbers
                self.version.set_subtitle("Last changed %s" % date_words(self.versions["installed"]))
            elif self.versions:
                self.version.set_subtitle("Version %d, installed %s" % (
                    self.versions["current"], date_words(self.versions["installed"])))
            else:
                self.version.set_subtitle("Unknown")
            self.set_busy(self.busy)

        self.window.background(work, done)

    def set_busy(self, busy):
        self.busy = busy
        self.automatic.set_sensitive(not busy)
        self.check.set_sensitive(not busy)
        self.upgrade.set_sensitive(not busy)
        has_previous = bool(self.versions and self.versions["previous"] is not None)
        self.rollback.set_sensitive(not busy and has_previous)
        self.rollback_row.set_subtitle("If something stopped working after a change" if has_previous
                                       else "There is no earlier version yet")

    def on_automatic(self, switch, _param):
        if self.updating:
            return
        wanted = switch.get_active()

        def done(ok):
            if not ok:  # put the switch back
                self.updating = True
                switch.set_active(not wanted)
                self.updating = False
            self.refresh()

        self.window.change_system(["set", "autoUpdate", "true" if wanted else "false"],
                                  "Turning automatic updates %s" % ("on" if wanted else "off"),
                                  "Automatic updates are %s" % ("on" if wanted else "off"), done)

    def on_check(self):
        self.window.change_system(["update"], "Checking for updates", "Your apps are up to date",
                                  lambda ok: self.refresh())

    def on_upgrade(self):
        self.window.confirm(
            "Upgrade the whole system?",
            "This brings the system, its programs, HeapOS itself and the firmware up to date. It can take a while "
            "and may need a restart afterwards. You can go back with Roll back.",
            "Upgrade", lambda: self.window.change_system(
                ["upgrade"], "Upgrading HeapOS", "HeapOS is up to date", lambda ok: self.refresh()))

    def on_rollback(self):
        self.window.confirm(
            "Go back to the previous version?",
            ("Your files stay as they are. The system goes back to how it was before the last update, "
             "and automatic updates pause until you update by hand. Restart afterwards."
             if os.path.exists("/usr/share/heapos/edition") else
             "Your files stay as they are. The next update or settings change builds the system again "
             "from your current settings, so turn off automatic updates if you want to stay on the "
             "older version."),
            "Roll back",
            lambda: self.window.change_system(["rollback"], "Going back to the previous version",
                                              "Now running the previous version",
                                              lambda ok: self.refresh()),
            destructive=True)


# ---------------------------------------------------------------- drivers

class DriversPage(Page):
    def build(self):
        self.updating = True
        self.busy = False
        self.saved = None
        main = self.group("Extra drivers and firmware",
                          ("Changing anything here installs or removes packages. " if os.path.exists("/usr/share/heapos/edition")
                           else "Changing anything here rebuilds the system, which can take a few minutes. ") +
                          "Restart afterwards so the new drivers are used.")
        self.nonfree = Adw.SwitchRow(title="Drivers that are not free software",
                                     subtitle="Broadcom Wi-Fi (most Macs), Bluetooth and camera firmware")
        self.nvidia = Adw.SwitchRow(title="NVIDIA driver", subtitle="GeForce GTX 16 series, RTX and newer")
        for switch, key, what in ((self.nonfree, "nonfree", "extra drivers"),
                                  (self.nvidia, "nvidia", "the NVIDIA driver")):
            switch.connect("notify::active", self.on_switch, key, what)
            main.add(switch)

        computer = self.group("This computer")
        self.computer = computer
        self.hardware = []

        self.boxes = {}
        for group_name, drivers in settingslib.driver_catalog(DRIVERS_FILE):
            group = self.group(group_name)
            for driver in drivers:
                about = driver["about"] + (" · not free software" if driver.get("unfree") else "")
                switch = Adw.SwitchRow(title=driver["name"], subtitle=about)
                switch.connect("notify::active", lambda _s, _p: self.changed())
                group.add(switch)
                self.boxes[driver["id"]] = (switch, driver)

        last = self.group()
        self.apply = button("Apply", self.on_apply, suggested=True)
        last.add(row("Install the chosen drivers", "Needs an internet connection", self.apply))
        self.updating = False

    def refresh(self):
        def work():
            return (settingslib.driver_choices(MACHINE_FILE),
                    settingslib.hardware_drivers(run_command(["lspci", "-k"], timeout=10)[1]))

        def done(result):
            self.saved, hardware = result
            for widget in self.hardware:
                self.computer.remove(widget)
            self.hardware = []
            for kind, name, driver in hardware:
                widget = row("%s: %s" % (kind, name), "Driver: %s" % driver if driver else "No driver loaded")
                widget.set_use_markup(False)
                self.computer.add(widget)
                self.hardware.append(widget)
            self.computer.set_visible(bool(self.hardware))
            if self.saved:
                self.updating = True
                self.nonfree.set_active(self.saved["nonfree"])
                self.nvidia.set_active(self.saved["nvidia"])
                for name, (switch, _driver) in self.boxes.items():
                    switch.set_active(name in self.saved["drivers"])
                self.updating = False
            self.set_busy(self.busy)

        self.window.background(work, done)

    def chosen(self):
        return sorted(name for name, (switch, _driver) in self.boxes.items() if switch.get_active())

    def changed(self):
        if not self.updating:
            self.set_busy(self.busy)

    def set_busy(self, busy):
        self.busy = busy
        ready = self.saved is not None and not busy
        self.nonfree.set_sensitive(ready)
        self.nvidia.set_sensitive(ready)
        for switch, driver in self.boxes.values():
            switch.set_sensitive(ready and (self.nonfree.get_active() or not driver.get("unfree")))
        self.apply.set_sensitive(ready and self.chosen() != self.saved["drivers"])

    def on_switch(self, switch, _param, key, what):
        if self.updating:
            return
        wanted = switch.get_active()

        def done(ok):
            if not ok:  # put the switch back
                self.updating = True
                switch.set_active(not wanted)
                self.updating = False
            self.refresh()

        self.window.change_system(["set", key, "true" if wanted else "false"],
                                  "Turning %s %s" % (what, "on" if wanted else "off"),
                                  "Done. Restart the computer to finish.", done)

    def on_apply(self):
        self.window.change_system(["set", "drivers", ",".join(self.chosen())], "Installing drivers",
                                  "Done. Restart the computer to finish.", lambda ok: self.refresh())


# ---------------------------------------------------------------- about

class AboutPage(Page):
    """What "About This Mac" shows: the logo, the name, the version, then what the computer is."""
    ROWS = (("name", "Name"), ("model", "Model"), ("cpu", "Processor"), ("gpu", "Graphics"),
            ("memory", "Memory"), ("disk", "Startup disk"), ("battery", "Battery health"),
            ("firmware", "Firmware"), ("edition", "Edition"), ("desktop", "Desktop"), ("kernel", "Linux"),
            ("arch", "Architecture"), ("address", "Network address"), ("uptime", "Up for"))

    def build(self):
        group = self.group()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.CENTER,
                      margin_top=24, margin_bottom=16)
        logo = settingslib.logo_file(os.path.exists("/usr/share/heapos/edition"))
        self.logo = Gtk.Image.new_from_file(logo) if logo else Gtk.Image.new_from_icon_name("computer-symbolic")
        self.logo.set_pixel_size(112)
        self.logo.set_margin_bottom(10)
        box.append(self.logo)
        self.title = Gtk.Label(label="HeapOS")
        self.title.add_css_class("title-1")
        box.append(self.title)
        self.release = Gtk.Label(label="")
        self.release.add_css_class("dim-label")
        box.append(self.release)

        grid = Gtk.Grid(column_spacing=14, row_spacing=7, halign=Gtk.Align.CENTER, margin_top=22)
        self.values = {}
        for index, (key, title) in enumerate(self.ROWS):
            name = Gtk.Label(label=title, xalign=1)
            name.add_css_class("dim-label")
            value = Gtk.Label(label="…", xalign=0, selectable=True, wrap=True, max_width_chars=44)
            grid.attach(name, 0, index, 1, 1)
            grid.attach(value, 1, index, 1, 1)
            self.values[key] = value
        box.append(grid)

        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=22)
        buttons.append(button("More Info…", lambda: self.window.open_page("storage")))
        buttons.append(button("Software Update…", lambda: self.window.open_page("updates")))
        box.append(buttons)
        group.add(box)

    def refresh(self):
        def work():
            release = settingslib.parse_os_release(read_file("/etc/os-release") or "")
            product = (read_file("/sys/class/dmi/id/product_name") or "").strip()
            vendor = (read_file("/sys/class/dmi/id/sys_vendor") or "").strip()
            version = (read_file("/sys/class/dmi/id/product_version") or "").strip()
            memory = settingslib.memory_bytes(read_file("/proc/meminfo") or "")
            try:
                disk = shutil.disk_usage("/")
                storage = "%s (%s available)" % (settingslib.size_words(disk.total), settingslib.size_words(disk.free))
            except OSError:
                storage = None
            status, lspci, _ = run_command(["lspci"])
            try:
                uptime = settingslib.uptime_words(float((read_file("/proc/uptime") or "0").split()[0]))
            except (ValueError, IndexError):
                uptime = None
            fedora = os.path.exists("/usr/share/heapos/edition")
            battery = None
            for bat in glob.glob("/sys/class/power_supply/BAT*"):
                full = read_file(bat + "/energy_full") or read_file(bat + "/charge_full")
                design = read_file(bat + "/energy_full_design") or read_file(bat + "/charge_full_design")
                battery = settingslib.battery_health(full, design)
                break
            _st, hyprland, _e = run_command(["hyprctl", "version", "-j"])
            try:
                desktop = "Hyprland " + json.loads(hyprland)["tag"].lstrip("v")
            except (ValueError, KeyError, TypeError):
                desktop = "Hyprland"
            _st, addresses, _e = run_command(["ip", "-4", "-o", "addr", "show", "scope", "global"])
            edition_text = (read_file("/usr/share/heapos/edition") or "").strip()
            return {
                "battery": battery or "No battery",
                "firmware": settingslib.firmware_name((read_file("/sys/class/dmi/id/bios_vendor") or "").strip(),
                                                      (read_file("/sys/class/dmi/id/bios_version") or "").strip(),
                                                      (read_file("/sys/class/dmi/id/bios_date") or "").strip()),
                "edition": "HeapOS Server" if "server" in edition_text else "HeapOS Desktop",
                "desktop": desktop, "arch": platform.machine(),
                "address": settingslib.first_address(addresses),
                "release": "Version %s" % (release.get("VERSION_ID") or release.get("PRETTY_NAME") or "?")
                           + (" · built on Debian" if edition_text.startswith("debian") else " · built on Fedora" if fedora else " · built on NixOS"),
                "name": platform.node(),
                "model": settingslib.model_name(vendor, product, version),
                "cpu": settingslib.processor_name(read_file("/proc/cpuinfo") or ""),
                "gpu": settingslib.graphics_name(lspci) if status == 0 else None,
                "memory": settingslib.size_words(memory) if memory else None,
                "disk": storage, "kernel": platform.release(), "uptime": uptime,
            }

        def done(values):
            self.release.set_label(values.pop("release"))
            for key, value in values.items():
                self.values[key].set_label(value or "Unknown")

        self.window.background(work, done)


PAGE_TYPES = {
    "appearance": AppearancePage,
    "dock": DockPage,
    "displays": DisplaysPage,
    "network": NetworkPage,
    "bluetooth": BluetoothPage,
    "sound": SoundPage,
    "keyboard": KeyboardPage,
    "timezone": TimeZonePage,
    "drivers": DriversPage,
    "updates": UpdatesPage,
    "about": AboutPage,
}

import pages_more  # noqa: E402  (its pages share the look of these)

PAGE_TYPES.update(pages_more.PAGE_TYPES)
