"""The "now playing" player: whatever app offers media controls on the session bus (MPRIS)."""
import hashlib
import os
import threading
import urllib.request

from gi.repository import Gio, GLib

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
PROPS = "org.freedesktop.DBus.Properties"


class Media:
    """changed(state) gets a dict for the player to show, or None when nothing plays."""

    def __init__(self, changed):
        self.changed = changed
        self.players = {}  # bus name -> properties
        self.last = None
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                                  "/org/freedesktop/DBus", None, Gio.DBusSignalFlags.NONE, self._owner)
        self.bus.signal_subscribe(None, PROPS, "PropertiesChanged", PATH, PLAYER,
                                  Gio.DBusSignalFlags.NONE, self._properties)
        names = self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "ListNames", None)
        for name in names[0] if names else []:
            self._add(name)
        GLib.timeout_add_seconds(1, self._tick)

    def _call(self, name, path, interface, method, args):
        try:
            return self.bus.call_sync(name, path, interface, method, args, None,
                                      Gio.DBusCallFlags.NONE, 700, None).unpack()
        except GLib.Error:
            return None

    def _add(self, name):
        if name.startswith(PREFIX) and name != PREFIX + "playerctld":
            values = self._call(name, PATH, PROPS, "GetAll", GLib.Variant("(s)", (PLAYER,)))
            self.players[name] = values[0] if values else {}
            self._publish()

    def _owner(self, _bus, _sender, _path, _interface, _signal, params):
        name, _old, new = params.unpack()
        if not name.startswith(PREFIX):
            return
        if new:
            self._add(name)
        else:
            self.players.pop(name, None)
            self._publish()

    def _properties(self, _bus, sender, _path, _interface, _signal, _params):
        # signals carry the unique sender name, so simply ask every player again
        for name in list(self.players):
            values = self._call(name, PATH, PROPS, "GetAll", GLib.Variant("(s)", (PLAYER,)))
            if values:
                self.players[name] = values[0]
        self._publish()

    def current(self):
        playing = [n for n, p in self.players.items() if p.get("PlaybackStatus") == "Playing"]
        if playing:
            self.last = self.last if self.last in playing else playing[0]
            return self.last
        usable = [n for n, p in self.players.items()
                  if p.get("PlaybackStatus") == "Paused" and p.get("Metadata", {}).get("xesam:title")]
        if self.last in usable:
            return self.last
        self.last = usable[0] if usable else None
        return self.last

    def _tick(self):
        name = self.current()
        if name and self.players[name].get("PlaybackStatus") == "Playing":
            position = self._call(name, PATH, PROPS, "Get", GLib.Variant("(ss)", (PLAYER, "Position")))
            if position:
                self.players[name]["Position"] = position[0]
                self._publish()
        return True

    def _publish(self):
        name = self.current()
        if not name:
            self.changed(None)
            return
        values = self.players[name]
        data = values.get("Metadata", {})
        artists = data.get("xesam:artist") or []
        title = data.get("xesam:title") or "Unknown title"
        if artists and artists[0]:
            title = "%s  —  %s" % (title, ", ".join(artists))
        self.changed({
            "name": name, "title": title, "art": data.get("mpris:artUrl") or "",
            "length": data.get("mpris:length") or 0, "position": values.get("Position") or 0,
            "playing": values.get("PlaybackStatus") == "Playing",
            "track": str(data.get("mpris:trackid") or ""),
            "next": values.get("CanGoNext", True), "previous": values.get("CanGoPrevious", True),
        })

    def send(self, method):
        name = self.current()
        if name:
            self._call(name, PATH, PLAYER, method, None)

    def seek(self, state, share):
        if state["length"] and state["track"]:
            self._call(state["name"], PATH, PLAYER, "SetPosition",
                       GLib.Variant("(ox)", (state["track"], int(state["length"] * share))))


def art_file(url, cache, done):
    """done(path) with the album picture as a local file, downloading it first if it is on the web."""
    if url.startswith("file://"):
        path = GLib.filename_from_uri(url)[0]
        done(path if os.path.isfile(path) else None)
        return
    if not url.startswith(("https://", "http://")):
        done(None)
        return
    path = os.path.join(cache, hashlib.sha1(url.encode()).hexdigest())
    if os.path.isfile(path):
        done(path)
        return

    def fetch():
        try:
            os.makedirs(cache, exist_ok=True)
            with urllib.request.urlopen(url, timeout=10) as reply:
                data = reply.read(5_000_000)
            with open(path + ".part", "wb") as handle:
                handle.write(data)
            os.replace(path + ".part", path)
            GLib.idle_add(done, path)
        except (OSError, ValueError):
            GLib.idle_add(done, None)

    threading.Thread(target=fetch, daemon=True).start()
