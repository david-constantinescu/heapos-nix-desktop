"""The system menu in the corner, where a Mac has its apple."""
import os
import shutil

from gi.repository import Gtk

import wm as hypr
from widgets import Mark

# (label, shortcut, command, ask first)
ITEMS = (
    ("About This Computer", "", "heap-settings --page about", False),
    None,
    ("Settings…", "⌘ ,", "heap-settings", False),
    ("Store…", "⌘ S", "heap-store", False),
    ("All Apps", "⌘", "heap-apps", False),
    None,
    ("Sleep", "", "systemctl suspend", False),
    ("Restart…", "", "systemctl reboot", True),
    ("Shut Down…", "", "systemctl poweroff", True),
    None,
    ("Lock Screen", "⌘ L", "hyprlock -c /etc/xdg/hypr/hyprlock.conf", False),
    ("Log Out…", "", "uwsm stop", True),
)


def items(live, installed):
    """The menu's rows on this computer. The USB stick has no password (so no locking) and no store."""
    rows = [row for row in ITEMS
            if row is None or not (live and row[0] == "Lock Screen") and (row[2] != "heap-store" or installed(row[2]))]
    return rows


class SystemMenu(Gtk.Button):
    def __init__(self):
        super().__init__(valign=Gtk.Align.CENTER, child=Mark(), tooltip_text="HeapOS menu")
        self.add_css_class("system")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["HeapOS menu"])
        self.popover = Gtk.Popover(has_arrow=False, halign=Gtk.Align.START)
        self.popover.add_css_class("panel")
        self.popover.add_css_class("menu")
        self.popover.set_parent(self)
        self.stack = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)
        self.popover.set_child(self.stack)

        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for row in items(os.path.exists("/etc/heap-live"), shutil.which):
            if row is None:
                rows.append(Gtk.Separator())
                continue
            text, shortcut, line, ask = row
            inside = Gtk.Box(spacing=32)
            inside.append(Gtk.Label(label=text, xalign=0, hexpand=True))
            hint = Gtk.Label(label=shortcut)
            hint.add_css_class("dim")
            inside.append(hint)
            button = Gtk.Button(child=inside)
            button.add_css_class("flat")
            button.connect("clicked", lambda _b, t=text, c=line, a=ask: self._confirm(t, c) if a else self._leave(c))
            rows.append(button)
        self.stack.add_named(rows, "items")

        sure = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.question = Gtk.Label(xalign=0)
        self.question.add_css_class("tile-title")
        sure.append(self.question)
        answers = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _b: self.popover.popdown())
        self.yes = Gtk.Button()
        self.yes.add_css_class("suggested-action")
        self.yes.connect("clicked", lambda _b: self._leave(self.confirmed))
        answers.append(cancel)
        answers.append(self.yes)
        sure.append(answers)
        self.stack.add_named(sure, "sure")
        self.connect("clicked", lambda _b: self._open())

    def _open(self):
        self.stack.set_visible_child_name("items")
        self.popover.popup()

    def _confirm(self, text, line):
        self.confirmed = line
        what = text.rstrip("…")
        self.question.set_label("%s now?" % what)
        self.yes.set_label(what)
        self.stack.set_visible_child_name("sure")

    def _leave(self, line):
        self.popover.popdown()
        hypr.run(line)
