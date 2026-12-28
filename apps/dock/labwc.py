"""Talking to labwc (HeapOS Lite): the window list, its changes, and the few things the dock asks it to do.

Same interface as hypr.py. labwc has no socket of its own for this; it speaks the wlr-foreign-toplevel
protocols, which two small programs read: `lswt` lists the windows (and with -w keeps telling), `wlrctl`
says which one is active, focuses and closes one. A window has no number there, so its address is "app id, a tab, its title".
"""
import os
import subprocess

from gi.repository import GLib

from docklib import SAFE_ID

LIST = ["lswt", "-c", "ait"]  # app id, identifier, title: one line each, comma between (the title last: it may hold commas)
WATCH = ["lswt", "-w"]  # prints a line for every change; `-w -j` does not exist
SEP = "\t"


def parse_list(text):
    """lswt -c ait output -> [{app, id, title, activated, minimized}]. (`lswt -j` prints an unquoted identifier,
    which is not JSON, and neither output says which window is active: see active().)"""
    out = []
    for line in text.splitlines():
        parts = line.split(",", 2)
        if len(parts) < 3:
            continue
        out.append({"app": parts[0], "id": parts[1], "title": parts[2], "activated": False, "minimized": False})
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


def active(windows, run=subprocess.run):
    """Marks the window that has the keyboard: wlrctl can only be asked "is this one active?", so one question each."""
    for w in windows:
        if not w["app"]:
            continue
        try:
            done = run(["wlrctl", "toplevel", "find", *_selector(address(w["app"], w["title"])), "state:active"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            return windows
        w["activated"] = done.returncode == 0
        if w["activated"]:
            break  # only one window has the keyboard
    return windows


def clients():
    try:
        done = subprocess.run(LIST, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return to_clients(active(parse_list(done.stdout)))


def _ctl(*args):
    try:
        subprocess.run(["wlrctl", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _selector(value):
    app, title = split_address(value)
    if not app:
        return []
    found = ["app_id:" + app]  # wlrctl compares these letter for letter: no patterns
    if title:
        found.append("title:" + title)
    return found


def place(value, entry):
    """labwc does not say where windows are: apps come back where it puts them."""


def focus(value):
    """Give a window the keyboard and bring it to the front."""
    selector = _selector(value)
    if selector:
        _ctl("toplevel", "focus", *selector)


def close(value):
    selector = _selector(value)
    if selector:
        _ctl("toplevel", "close", *selector)


_hidden = []  # what show_desktop put away


def show_desktop():
    """Minimizes every window; the next call brings back those it minimized."""
    if _hidden:
        for value in reversed(_hidden):
            focus(value)
        _hidden.clear()
        return
    for window in sorted(clients(), key=lambda w: w["focusHistoryID"]):
        selector = _selector(window["address"])
        if selector:
            _ctl("toplevel", "minimize", *selector)
            _hidden.append(window["address"])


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
    """Calls changed() shortly after windows open or close: when `lswt -w` prints, or every three seconds. (Focus changes
    do not make lswt print: the dock's own two-second look and its clicks catch those.)"""

    def __init__(self, changed, env=os.environ):
        self.changed = changed
        self.pending = None
        self.channel = None
        GLib.timeout_add_seconds(3, self._poll)  # focus changes make no line: look every three seconds as well
        try:
            self.process = subprocess.Popen(WATCH, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        except OSError:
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
        if not data:  # lswt ended: only the slow look is left
            return False
        if self.pending is None:
            self.pending = GLib.timeout_add(60, self._fire)
        return True

    def _fire(self):
        self.pending = None
        self.changed()
        return False
