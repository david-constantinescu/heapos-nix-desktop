"""Talking to labwc (HeapOS Lite): the window list, its changes, and the few things the dock asks it to do.

Same interface as hypr.py. labwc has no socket of its own for this; it speaks the wlr-foreign-toplevel
protocol, which two small programs read: `lswt` lists the windows (and with -w keeps telling), `wlrctl`
focuses and closes one. A window has no number there, so its address is "app id, a tab, its title".
"""
import json
import os
import re
import subprocess

from gi.repository import GLib

from docklib import SAFE_ID

LIST = ["lswt", "-j"]
WATCH = ["lswt", "-w", "-j"]
SEP = "\t"


def parse_list(text):
    """lswt -j output (one JSON document, or one per change when watching) -> [{app id, title, activated, ...}]."""
    out = []
    decoder = json.JSONDecoder()
    text = text.strip()
    last = []
    while text:  # in watch mode the output is several documents, one after the other: the last is the current list
        try:
            doc, end = decoder.raw_decode(text)
        except ValueError:
            break
        last = doc.get("toplevels", []) if isinstance(doc, dict) else doc
        text = text[end:].lstrip()
    for item in last or []:
        if not isinstance(item, dict):
            continue
        state = item.get("state") or {}
        out.append({
            "app": str(item.get("app-id") or item.get("app_id") or ""),
            "title": str(item.get("title") or ""),
            "activated": bool(state.get("activated", item.get("activated", False))),
            "minimized": bool(state.get("minimized", item.get("minimized", False))),
        })
    return out


def address(app, title):
    return app + SEP + title


def split_address(value):
    app, _sep, title = value.partition(SEP)
    return app, title


class History:
    """Who had the keyboard last: hyprland numbers it (0 = now), labwc only says who has it now."""

    def __init__(self):
        self.order = []  # addresses, most recent first

    def number(self, windows):
        present = [address(w["app"], w["title"]) for w in windows]
        self.order = [a for a in self.order if a in present]
        for w, key in zip(windows, present):
            if w["activated"]:
                if key in self.order:
                    self.order.remove(key)
                self.order.insert(0, key)
        for key in present:
            if key not in self.order:
                self.order.append(key)
        return {key: n for n, key in enumerate(self.order)}


_history = History()


def to_clients(windows, history=_history):
    """The windows in the shape the dock reads (the same keys hyprland gives)."""
    numbers = history.number(windows)
    clients = []
    for w in windows:
        if not w["app"]:
            continue
        key = address(w["app"], w["title"])
        # nobody has the keyboard (the desktop is in front): then nothing is "focused"
        focus = numbers[key] if any(x["activated"] for x in windows) else numbers[key] + 1
        clients.append({"class": w["app"], "title": w["title"], "address": key, "mapped": not w["minimized"],
                        "focusHistoryID": focus})
    return clients


def clients():
    try:
        done = subprocess.run(LIST, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return to_clients(parse_list(done.stdout))


def _ctl(*args):
    try:
        subprocess.run(["wlrctl", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _selector(value):
    app, title = split_address(value)
    if not app:
        return []
    found = ["app_id:^" + re.escape(app) + "$"]
    if title:
        found.append("title:^" + re.escape(title) + "$")
    return found


def focus(value):
    """Give a window the keyboard and bring it to the front."""
    selector = _selector(value)
    if selector:
        _ctl("toplevel", "focus", *selector)


def close(value):
    selector = _selector(value)
    if selector:
        _ctl("toplevel", "close", *selector)


def launch(app_id):
    if SAFE_ID.match(app_id):
        try:
            subprocess.Popen(["gtk-launch", app_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            pass


def run(command):
    """command is one of HeapOS's own fixed command lines, never text from outside."""
    try:
        subprocess.Popen(["sh", "-c", command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


class Events:
    """Calls changed() shortly after windows open, close or get focus: when `lswt -w` prints, or every two seconds."""

    def __init__(self, changed, env=os.environ):
        self.changed = changed
        self.pending = None
        self.channel = None
        try:
            self.process = subprocess.Popen(WATCH, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        except OSError:
            GLib.timeout_add_seconds(2, self._poll)
            return
        os.set_blocking(self.process.stdout.fileno(), False)
        GLib.io_add_watch(self.process.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                          GLib.IOCondition.IN | GLib.IOCondition.HUP, self._read)

    def _poll(self):
        self.changed()
        return True

    def _read(self, _fd, condition):
        try:
            data = self.process.stdout.read(65536)
        except OSError:
            data = b""
        if data is None:
            return True
        if not data:  # lswt ended: fall back to looking
            GLib.timeout_add_seconds(2, self._poll)
            return False
        if self.pending is None:
            self.pending = GLib.timeout_add(60, self._fire)
        return True

    def _fire(self):
        self.pending = None
        self.changed()
        return False
