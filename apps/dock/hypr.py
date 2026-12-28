"""Talking to Hyprland: the window list, its events, and the few things the dock asks it to do."""
import json
import os
import socket
import subprocess

from gi.repository import GLib

from docklib import SAFE_ID

# not windowtitle: terminals and browsers retitle all the time, and the bar shows no titles
EVENTS = ("openwindow", "closewindow", "activewindowv2", "movewindowv2", "fullscreen")


def socket_path(name, env=os.environ):
    return os.path.join(env.get("XDG_RUNTIME_DIR", ""), "hypr", env.get("HYPRLAND_INSTANCE_SIGNATURE", ""), name)


def clients():
    """The windows, asked over Hyprland's own socket: no program to start on an old computer."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as link:
            link.settimeout(1)
            link.connect(socket_path(".socket.sock"))
            link.sendall(b"j/clients")
            reply = b"".join(iter(lambda: link.recv(65536), b""))
        return json.loads(reply)
    except (OSError, ValueError):
        return []


def dispatch(lua):
    try:
        subprocess.run(["hyprctl", "dispatch", lua], stdout=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        pass


DESKTOP = 99  # a workspace nothing is put on: going there shows the bare desktop
_before = [1]


def active_workspace(run=subprocess.run):
    try:
        done = run(["hyprctl", "activeworkspace", "-j"], capture_output=True, text=True, timeout=3)
        return int(json.loads(done.stdout)["id"])
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def show_desktop():
    """Away to the empty workspace, or back to where the apps are. No window is moved or closed."""
    here = active_workspace()
    if here is None:
        return
    if here == DESKTOP:
        dispatch('hl.dsp.focus({ workspace = "%d" })' % _before[0])
    else:
        _before[0] = here
        dispatch('hl.dsp.focus({ workspace = "%d" })' % DESKTOP)


def _window(address):
    return "address:" + address if SAFE_ID.match(address) else ""


def focus(address):
    """Give a window the keyboard and bring it to the front."""
    if _window(address):
        dispatch('hl.dsp.focus({ window = "%s" })' % _window(address))
        dispatch("hl.dsp.window.bring_to_top()")


def close(address):
    if _window(address):
        dispatch('hl.dsp.window.close({ window = "%s" })' % _window(address))


def place(address, entry):
    """Put a window back on the space, at the position and in the size it had."""
    window = _window(address)
    if not window:
        return
    if isinstance(entry.get("workspace"), int):
        dispatch('hl.dsp.window.move({ workspace = "%d", follow = false, window = "%s" })' % (entry["workspace"], window))
    for key, what in (("size", "resize"), ("at", "move")):
        pair = entry.get(key)
        if isinstance(pair, list) and len(pair) == 2 and all(isinstance(n, int) for n in pair):
            dispatch('hl.dsp.window.%s({ x = %d, y = %d, window = "%s" })' % (what, pair[0], pair[1], window))


def launch(app_id):
    """Start an app from the compositor, so it does not inherit the dock's own environment."""
    if SAFE_ID.match(app_id):
        dispatch('hl.dsp.exec_cmd("uwsm app -- %s.desktop")' % app_id)


def run(command):
    """command is one of HeapOS's own fixed command lines, never text from outside."""
    dispatch("hl.dsp.exec_cmd([==[%s]==])" % command)


class Events:
    """Calls changed() shortly after windows open, close, move or get focus."""

    def __init__(self, changed, env=os.environ):
        self.changed = changed
        self.pending = None
        self.buffer = b""
        path = socket_path(".socket2.sock", env)
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.socket.connect(path)
        except OSError:
            self.socket = None
            GLib.timeout_add_seconds(2, self._poll)  # no event socket: look every two seconds
            return
        self.socket.setblocking(False)
        GLib.io_add_watch(self.socket.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, self._read)

    def _poll(self):
        self.changed()
        return True

    def _read(self, _fd, _condition):
        try:
            data = self.socket.recv(65536)
        except BlockingIOError:
            return True
        except OSError:
            return False
        if not data:
            return False
        self.buffer += data
        *lines, self.buffer = self.buffer.split(b"\n")
        if any(line.split(b">>", 1)[0].decode("ascii", "replace") in EVENTS for line in lines):
            if self.pending is None:
                self.pending = GLib.timeout_add(60, self._fire)
        return True

    def _fire(self):
        self.pending = None
        self.changed()
        return False
