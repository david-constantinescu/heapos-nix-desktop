#!/usr/bin/env python3
"""HeapOS login screen: the wallpaper, a round picture and name, a password field, as on a Mac.

Runs inside cage as greetd's greeter. Settings by environment (the packaging sets them):
  HEAP_GREETER_BG   the wallpaper to show (already blurred and dimmed)
  HEAP_GREETER_CMD  the command that starts the desktop session
"""
import os
import shlex
import shutil
import subprocess
import sys
import threading

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import greetd  # noqa: E402
import users  # noqa: E402

COMMAND = os.environ.get("HEAP_GREETER_CMD", "uwsm start -e -D Hyprland hyprland-uwsm.desktop")
BACKGROUND = os.environ.get("HEAP_GREETER_BG", "")
AVATAR_COLOURS = ("#0a84ff", "#bf5af2", "#ff9f0a", "#30d158", "#ff375f", "#64d2ff")


def numlock(what):
    """Waited for: the greeter quits right after "end", which would take a helper still running with it."""
    if shutil.which("heap-numlock"):
        try:
            subprocess.run(["heap-numlock", what, str(os.getpid())], timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass


def read_passwd():
    try:
        with open("/etc/passwd", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


class Avatar(Gtk.Box):
    """A round picture: the first letter of the name on a colour that belongs to the account."""

    def __init__(self, username, full_name, size):
        super().__init__(halign=Gtk.Align.CENTER)
        self.add_css_class("avatar")
        self.add_css_class("colour-%d" % (sum(map(ord, username)) % len(AVATAR_COLOURS)))
        self.set_size_request(size, size)
        label = Gtk.Label(label=users.initial(full_name), hexpand=True, vexpand=True)
        label.add_css_class("avatar-letter")
        label.add_css_class("avatar-letter-%d" % size)
        self.append(label)


class Greeter(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="HeapOS login")
        self.people = users.login_users(read_passwd())
        self.current = 0
        self.busy = False
        self.set_decorated(False)
        self.fullscreen()

        overlay = Gtk.Overlay()
        if BACKGROUND and os.path.exists(BACKGROUND):
            picture = Gtk.Picture.new_for_filename(BACKGROUND)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            overlay.set_child(picture)
        else:
            overlay.set_child(Gtk.Box())
        self.set_child(overlay)
        overlay.add_css_class("screen")

        # the time and day, high up
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER, valign=Gtk.Align.START,
                      margin_top=64)
        self.day = Gtk.Label()
        self.day.add_css_class("day")
        self.time = Gtk.Label()
        self.time.add_css_class("time")
        top.append(self.day)
        top.append(self.time)
        overlay.add_overlay(top)

        # who is signing in, and the password
        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER, margin_top=90)
        self.avatar_slot = Gtk.Box(halign=Gtk.Align.CENTER)
        middle.append(self.avatar_slot)
        self.name = Gtk.Label()
        self.name.add_css_class("name")
        middle.append(self.name)

        self.field = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=8)
        self.field.add_css_class("field")
        self.entry = Gtk.PasswordEntry(placeholder_text="Enter Password", show_peek_icon=False, hexpand=True)
        self.entry.set_size_request(230, -1)
        self.entry.connect("activate", lambda _e: self.submit())
        self.go = Gtk.Button.new_from_icon_name("go-next-symbolic")
        self.go.add_css_class("go")
        self.go.set_valign(Gtk.Align.CENTER)
        self.go.connect("clicked", lambda _b: self.submit())
        self.field.append(self.entry)
        self.field.append(self.go)
        middle.append(self.field)
        self.message = Gtk.Label(label="")
        self.message.add_css_class("message")
        middle.append(self.message)
        overlay.add_overlay(middle)

        # other accounts, when there are any
        self.others = Gtk.Box(spacing=26, halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=150)
        overlay.add_overlay(self.others)

        # sleep, restart and shut down, at the bottom
        bottom = Gtk.Box(spacing=46, halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=48)
        for icon, label, command in (("weather-clear-night-symbolic", "Sleep", ["systemctl", "suspend"]),
                                     ("view-refresh-symbolic", "Restart", ["systemctl", "reboot"]),
                                     ("system-shutdown-symbolic", "Shut Down", ["systemctl", "poweroff"])):
            bottom.append(self.power_button(icon, label, command))
        overlay.add_overlay(bottom)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

        self.show_person(0)
        self.tick()
        GLib.timeout_add_seconds(5, self.tick)
        self.entry.grab_focus()
        # focus again once the window is really on screen: asked for before that, it does not stick
        self.connect("map", lambda _w: GLib.idle_add(self.ready))
        self.connect("notify::is-active", lambda *_: self.is_active() and self.entry.grab_focus())

    def ready(self):
        self.entry.grab_focus()
        numlock("start")   # on while a password is being typed (modules/numlock.nix)
        return False

    def power_button(self, icon, label, command):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, halign=Gtk.Align.CENTER)
        button = Gtk.Button.new_from_icon_name(icon)
        button.add_css_class("power")
        button.set_can_focus(False)
        button.connect("clicked", lambda _b: subprocess.Popen(command))
        box.append(button)
        caption = Gtk.Label(label=label)
        caption.add_css_class("caption")
        box.append(caption)
        return box

    def tick(self):
        clock, day = users.clock_words()
        self.time.set_label(clock)
        self.day.set_label(day)
        return True

    # ---- accounts

    def show_person(self, index):
        if not self.people:
            self.name.set_label("No accounts")
            self.set_message("No one can sign in on this computer yet.")
            self.field.set_sensitive(False)
            return
        self.current = index % len(self.people)
        username, full = self.people[self.current]
        while (child := self.avatar_slot.get_first_child()) is not None:
            self.avatar_slot.remove(child)
        self.avatar_slot.append(Avatar(username, full, 112))
        self.name.set_label(full)
        self.entry.set_text("")
        self.set_message("")
        while (child := self.others.get_first_child()) is not None:
            self.others.remove(child)
        if len(self.people) > 1:
            for i, (other, other_full) in enumerate(self.people):
                if i == self.current:
                    continue
                button = Gtk.Button()
                button.add_css_class("other")
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                box.append(Avatar(other, other_full, 56))
                caption = Gtk.Label(label=other_full)
                caption.add_css_class("caption")
                box.append(caption)
                button.set_child(box)
                button.connect("clicked", lambda _b, n=i: self.show_person(n))
                self.others.append(button)
        self.entry.grab_focus()

    def on_key(self, _controller, keyval, _keycode, _state):
        if keyval == Gdk.KEY_Escape:
            self.entry.set_text("")
            self.set_message("")
            return True
        return False

    # ---- signing in

    def set_message(self, text):
        self.message.set_label(text)

    def submit(self):
        if self.busy or not self.people:
            return
        password = self.entry.get_text()
        if not password:
            return
        username = self.people[self.current][0]
        self.busy = True
        self.field.set_sensitive(False)
        self.set_message("")
        threading.Thread(target=self.sign_in, args=(username, password), daemon=True).start()

    def sign_in(self, username, password):
        error = None
        try:
            client = greetd.Client()
            try:
                client.log_in(username, password, shlex.split(COMMAND), ["XDG_SESSION_TYPE=wayland"])
            finally:
                client.close()
        except greetd.LoginError as problem:
            error = problem
        except (OSError, KeyError, ValueError) as problem:
            error = greetd.LoginError("The login service could not be reached (%s)" % problem)
        GLib.idle_add(self.finished, error)

    def finished(self, error):
        if error is None:
            numlock("end")
            self.get_application().quit()  # the session runs now
            return False
        self.busy = False
        self.field.set_sensitive(True)
        self.entry.set_text("")
        self.entry.grab_focus()
        self.set_message("Incorrect password" if error.wrong_password else str(error))
        self.shake()
        return False

    def shake(self):
        offsets = [-14, 12, -10, 8, -5, 3, 0]
        state = {"i": 0}

        def step():
            self.field.set_margin_start(max(offsets[state["i"]], 0) * 2)
            self.field.set_margin_end(max(-offsets[state["i"]], 0) * 2)
            state["i"] += 1
            return state["i"] < len(offsets)

        GLib.timeout_add(45, step)


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.heapos.Greeter")

    def do_startup(self):
        Gtk.Application.do_startup(self)
        provider = Gtk.CssProvider()
        provider.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_USER)

    def do_activate(self):
        Greeter(self).present()


if __name__ == "__main__":
    sys.exit(App().run([]))
