"""The dock's Claude meter: the mark and the session's share in the bar, the rest one click away."""
import os
import threading
import time

from gi.repository import GLib, Gtk

import usage

EVERY = 300  # seconds; Claude turns away anything that asks much more often
MARK = "heap-claude-symbolic"


def label(text, *classes, **options):
    options.setdefault("xalign", 0)
    widget = Gtk.Label(label=text, **options)
    for name in classes:
        widget.add_css_class(name)
    return widget


def card(title, icon=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.add_css_class("card")
    head = Gtk.Box(spacing=8)
    if icon:
        head.append(Gtk.Image.new_from_icon_name(icon))
    head.append(label(title, "tile-title"))
    box.append(head)
    return box


def meter(name, used, reset):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    top = Gtk.Box(spacing=8)
    top.append(label(name, hexpand=True))
    top.append(label("%d%% used" % round(used), "numeric"))
    box.append(top)
    bar = Gtk.ProgressBar(fraction=used / 100)
    bar.update_property([Gtk.AccessibleProperty.LABEL], [name])
    box.append(bar)
    if reset:
        box.append(label(usage.resets(reset).capitalize(), "dim"))
    return box


def count(tokens):
    row = Gtk.Box(spacing=6)
    row.append(label(usage.amount(tokens), "figure", "numeric", valign=Gtk.Align.BASELINE_CENTER))
    row.append(label("tokens today", "dim", valign=Gtk.Align.BASELINE_CENTER))
    return row


class UsageButton(Gtk.MenuButton):
    def __init__(self, home=None):
        super().__init__(valign=Gtk.Align.CENTER)
        self.home = home or os.path.expanduser("~")
        self.add_css_class("usage")
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Claude usage"])
        self.busy = False
        Gtk.IconTheme.get_for_display(self.get_display()).add_search_path(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons"))
        face = Gtk.Box(spacing=4)
        face.append(Gtk.Image.new_from_icon_name(MARK))
        self.share = label("–", "numeric")
        face.append(self.share)
        self.set_child(face)
        self.cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.cards.set_size_request(300, -1)
        popover = Gtk.Popover(has_arrow=False)
        popover.add_css_class("panel")
        popover.add_css_class("usage-panel")
        popover.set_child(self.cards)
        popover.connect("show", lambda _p: self.count_again())
        self.set_popover(popover)
        self.last = None
        self.set_visible(usage.present(self.home))
        GLib.timeout_add_seconds(EVERY, self.refresh)
        self.refresh()

    def refresh(self):
        self.set_visible(usage.present(self.home))
        if self.get_visible() and not self.busy:
            self.busy = True
            threading.Thread(target=self._ask, daemon=True).start()
        return True

    def _ask(self):
        GLib.idle_add(self.show_results, usage.read(self.home))

    def count_again(self):
        """Opening the panel: today's counts are local, so they can be fresh without asking Claude again."""
        def work():
            counted = {name: usage.today(entries, self.home) for name, entries in
                       (("claude", usage.claude_entries), ("opencode", usage.opencode_entries))}
            GLib.idle_add(lambda: self.last and self.show_results({**self.last, **counted}, False))
        threading.Thread(target=work, daemon=True).start()

    def show_results(self, result, asked=True):
        if asked:
            self.busy = False
        self.last = result
        self.share.set_label(usage.short(result))
        while self.cards.get_first_child():
            self.cards.remove(self.cards.get_first_child())
        claude = card("Claude", MARK)
        for name, used, reset in result["windows"]:
            claude.append(meter(name, used, reset))
        if result["problem"]:
            text = result["problem"]
            if result.get("as_of"):
                text = "Last read %s. %s" % (time.strftime("%a %H:%M", time.localtime(result["as_of"])), text)
            claude.append(label(text, "dim", wrap=True, max_width_chars=36))
        claude.append(count(result["claude"]))
        self.cards.append(claude)
        opencode = card("OpenCode")
        opencode.append(count(result["opencode"]))
        self.cards.append(opencode)
        return False
