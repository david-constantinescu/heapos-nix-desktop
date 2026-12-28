"""Everything the dock decides without drawing anything: apps, windows, status. No gi imports."""
import glob
import json
import os
import re
import tempfile
import time
from urllib.parse import urlsplit

# windows that belong to the desktop itself, not to an app the user runs
NOT_APPS = {"org.gnome.NautilusPreviewer",  # the Space preview is a panel over Files
            "polkit-gnome-authentication-agent-1", "polkit-mate-authentication-agent-1", "gcr-prompter", "nm-applet", "nm-openconnect-auth-dialog"}
SAFE_ID = re.compile(r"^[A-Za-z0-9._+-]+$")


def simple_name(app_id, name):
    """What an app is called everywhere in HeapOS: short and in lower case."""
    short = SHORT_NAMES.get(app_id)
    if short:
        return short
    plain = re.sub(r"\s*\([^)]*\)", "", name.lower())
    plain = re.sub(r"\b(developer edition|web browser|media player|desktop client)\b|^gnome ", "", plain)
    return " ".join(plain.split()) or name.lower()


# where an app's own name is long or says little, what it is
SHORT_NAMES = {
    "firefox": "firefox", "firefox-devedition": "firefox-dev", "firefox-developer-edition": "firefox-dev",
    "org.mozilla.firefox": "firefox", "org.mozilla.firefox.devedition": "firefox-dev",
    "google-chrome": "chrome", "chromium-browser": "chromium", "chromium": "chromium",
    "org.gnome.Ptyxis": "terminal", "org.gnome.Nautilus": "files", "org.gnome.TextEditor": "textedit", "gedit": "textedit", "org.gnome.gedit": "textedit",
    "org.gnome.Papers": "preview", "org.gnome.Evince": "preview", "org.gnome.Loupe": "images", "org.gnome.Calculator": "calculator", "org.gnome.Calendar": "calendar",
    "org.gnome.Contacts": "contacts", "org.gnome.Weather": "weather", "org.gnome.Maps": "maps",
    "org.gnome.SystemMonitor": "activity-monitor", "org.gnome.Characters": "characters",
    "org.gnome.Console": "terminal", "org.gnome.Totem": "videos", "org.gnome.Showtime": "videos", "org.gnome.Snapshot": "camera",
    "org.gnome.SoundRecorder": "recorder", "org.gnome.FileRoller": "archives", "org.gnome.Geary": "mail",
    "org.gnome.Shotwell": "photos", "shotwell": "photos", "code": "vs code", "vscode": "vs code", "com.microsoft.VSCode": "vs code", "com.visualstudio.code": "vs code", "com.google.Chrome": "chrome",
    "org.heapos.Store": "store", "org.heapos.Settings": "settings", "org.heapos.Installer": "installer",
    "org.heapos.Welcome": "welcome", "org.gnome.World.Iotas": "notes", "io.github.mrvladus.List": "reminders",
    "com.github.johnfactotum.Foliate": "books", "apple-music": "music",
    "startcenter": "office", "libreoffice-startcenter": "office", "libreoffice-writer": "writer",
    "libreoffice-calc": "calc", "libreoffice-impress": "impress", "libreoffice-draw": "draw",
    "libreoffice-base": "base", "libreoffice-math": "math",
}


# ---------------------------------------------------------------- installed apps

def data_dirs(env):
    home = env.get("HOME") or os.path.expanduser("~")
    user = env.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
    system = env.get("XDG_DATA_DIRS") or "/run/current-system/sw/share"
    return [user] + [d for d in system.split(":") if d]


def read_entry(path):
    """The [Desktop Entry] keys of a .desktop file, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return None
    values, inside = {}, False
    for line in lines:
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def window_classes(app_id, values):
    """The window classes (lower case) this app's windows may have."""
    names = {app_id.lower()}
    if values.get("StartupWMClass"):
        names.add(values["StartupWMClass"].lower())
    for word in values.get("Exec", "").split():
        if word.startswith("--app="):
            names.add("chrome-%s__-default" % urlsplit(word[6:]).hostname)
    return names


def readable(window_class):
    """A name for a window no installed app claims: "org.example.paint" -> "Paint"."""
    web = re.match(r"chrome-(?:www\.)?(.+?)__", window_class)
    if web:
        return web.group(1)
    if re.fullmatch(r"[A-Za-z][\w-]*(\.[\w-]+){2,}", window_class):
        window_class = window_class.rsplit(".", 1)[-1]
    return window_class[:1].upper() + window_class[1:]


class Apps:
    """The installed apps, and which app a window belongs to."""

    def __init__(self, env):
        self.entries = {}
        for folder in data_dirs(env):
            for path in sorted(glob.glob(os.path.join(glob.escape(folder), "applications", "*.desktop"))):
                app_id = os.path.basename(path)[:-len(".desktop")]
                if app_id not in self.entries:
                    values = read_entry(path)
                    if values is not None:
                        self.entries[app_id] = values
        self.classes = {}
        # apps that show in menus win over hidden helpers that claim the same windows
        for app_id, values in sorted(self.entries.items(), key=lambda kv: kv[1].get("NoDisplay") == "true"):
            for name in window_classes(app_id, values):
                self.classes.setdefault(name, app_id)
        for app_id in self.entries:  # "org.gnome.Nautilus" also answers to "nautilus"
            self.classes.setdefault(app_id.rsplit(".", 1)[-1].lower(), app_id)

    def installed(self, app_id):
        return app_id in self.entries

    def name(self, app_id):
        return simple_name(app_id, self.entries.get(app_id, {}).get("Name") or readable(app_id))

    def icon(self, app_id):
        return self.entries.get(app_id, {}).get("Icon") or app_id

    def for_class(self, window_class):
        lower = window_class.lower()
        return self.classes.get(lower) or self.classes.get(lower.rsplit(".", 1)[-1]) or window_class


# ---------------------------------------------------------------- windows

def recency(window):
    """0 is the window used last."""
    value = window.get("focusHistoryID", -1)
    return value if value >= 0 else 1 << 30


def group_windows(clients, apps):
    """{app id: its windows, most recently used first}."""
    groups = {}
    for window in clients:
        name = str(window.get("class") or window.get("initialClass") or "")
        if not name or name in NOT_APPS or window.get("mapped") is False:
            continue
        groups.setdefault(apps.for_class(name), []).append(window)
    for windows in groups.values():
        windows.sort(key=recency)
    return groups


def dock_items(groups, seen, order=()):
    """App ids for the bar: what is open, in the order it first appeared.

    seen is a list kept by the caller between calls.
    """
    seen[:] = [a for a in seen if a in groups]
    for app_id in arrange([a for a in groups if a not in seen], list(order)):
        # before the first app already there that was placed after it
        later = [n for n, other in enumerate(seen) if app_id in order and other in order
                 and order.index(other) > order.index(app_id)]
        seen.insert(later[0] if later else len(seen), app_id)
    return list(seen)


def arrange(new, order):
    """Apps just opened, in the places last given to them by hand; the others after, by name."""
    return sorted(new, key=lambda a: (order.index(a) if a in order else len(order), a))


def order_path(env):
    return os.path.join(os.path.dirname(prefs_path(env)), "dock-order.json")


def load_order(path):
    try:
        with open(path, encoding="utf-8") as handle:
            found = json.load(handle)
        return [a for a in found if isinstance(a, str)] if isinstance(found, list) else []
    except (OSError, ValueError):
        return []


def save_order(path, order, shown):
    """The places on the bar now, then the apps that were placed before and are closed at the moment."""
    order = list(shown) + [a for a in order if a not in shown]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(order, handle)
    return order


def nearest_place(widths, left):
    """The place among apps of these widths whose start is closest to where the dragged one's left edge is."""
    starts = [sum(widths[:n]) for n in range(len(widths) + 1)]
    return min(range(len(starts)), key=lambda n: abs(starts[n] - left))


def move(items, item, place):
    """items with item moved to a place (0 is the first)."""
    rest = [a for a in items if a != item]
    place = max(0, min(place, len(rest)))
    return rest[:place] + [item] + rest[place:]


def numbered(items, number):
    """The app at place 1, 2, 3... on the bar, or None when there is none there."""
    return items[number - 1] if 1 <= number <= len(items) else None


def dots(windows):
    return min(len(windows), 4)


def focused_app(groups):
    for app_id, windows in groups.items():
        if windows and windows[0].get("focusHistoryID") == 0:
            return app_id
    return None


def switch_order(groups):
    """Apps for the switcher, the one in use first, then by when each was last used."""
    return sorted(groups, key=lambda a: recency(groups[a][0]))


def step(index, delta, count):
    return (index + delta) % count if count else 0


def raise_order(windows):
    """Addresses to focus one after another so the app's newest window ends on top with focus."""
    return [w["address"] for w in sorted(windows, key=recency, reverse=True)]


def next_window(windows):
    """Cycling through one app's windows: the one that has waited longest."""
    return max(windows, key=recency)["address"] if len(windows) > 1 else None


# ---------------------------------------------------------------- text

def clock_time(microseconds):
    total = max(0, int(microseconds // 1_000_000))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return "%d:%02d:%02d" % (hours, minutes, seconds) if hours else "%d:%02d" % (minutes, seconds)


def marquee_offset(elapsed, text_width, area_width, gap=40, speed=30, pause=2.0):
    """How far a title too long for its space has scrolled, after elapsed seconds."""
    if text_width <= area_width:
        return 0
    distance = text_width + gap
    lap = pause + distance / speed
    moving = elapsed % lap - pause
    return 0 if moving <= 0 else moving * speed


def clock_text(when, prefs):
    """The date and time in the corner, written as a Mac does: "Thu Dec 17  6:41 PM"."""
    text = "%d:%02d" % (when.tm_hour if prefs["clock24"] else when.tm_hour % 12 or 12, when.tm_min)
    if prefs["seconds"]:
        text += ":%02d" % when.tm_sec
    if not prefs["clock24"]:
        text += " PM" if when.tm_hour >= 12 else " AM"
    if prefs["date"]:
        text = "%s %d  %s" % (time.strftime("%a %b", when), when.tm_mday, text)
    return text


def recording_path(home, when):
    name = "Screen Recording %s at %d.%02d.%02d %s.mp4" % (
        time.strftime("%Y-%m-%d", when), when.tm_hour % 12 or 12, when.tm_min, when.tm_sec,
        "PM" if when.tm_hour >= 12 else "AM")
    return os.path.join(home, "Videos", name)


# ---------------------------------------------------------------- what the user chose

# the bar's options; Settings writes them, the control center keeps its layout in the same file
PREFS = {"clock24": False, "date": True, "seconds": False, "player": True,
         "battery_percent": True, "reopen_windows": True}


def prefs_path(env):
    home = env.get("HOME") or os.path.expanduser("~")
    return os.path.join(env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "heap", "dock.json")


def load_prefs(path):
    """Every option with a value, whatever the file holds; "controls" is as written, or None."""
    try:
        with open(path, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    found = {key: saved[key] if isinstance(saved.get(key), bool) else value for key, value in PREFS.items()}
    found["controls"] = saved.get("controls")
    return found


def save_prefs(path, changes):
    """Change some keys and keep the rest; the file is replaced whole."""
    try:
        with open(path, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    saved.update(changes)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as output:
        json.dump(saved, output, indent=2)
    os.replace(temporary, path)


# ---------------------------------------------------------------- status

def split_terse(line):
    """One line of `nmcli -t`, where ':' separates and '\\:' is a colon."""
    return [part.replace("\\:", ":").replace("\\\\", "\\") for part in re.split(r"(?<!\\):", line)]


def parse_wifi(output):
    """`nmcli -t -f IN-USE,SIGNAL,SECURITY,SSID device wifi list` as one row per network, strongest first."""
    best = {}
    for line in output.splitlines():
        parts = split_terse(line)
        if len(parts) < 4 or not parts[3]:
            continue
        used, signal, security, ssid = parts[0] == "*", int(parts[1] or 0), parts[2], parts[3]
        old = best.get(ssid)
        if old is None or (used, signal) > (old["active"], old["signal"]):
            best[ssid] = {"ssid": ssid, "signal": signal, "secure": security not in ("", "--"), "active": used,
                          "enterprise": "802.1X" in security}
    return sorted(best.values(), key=lambda n: (not n["active"], -n["signal"], n["ssid"].lower()))


def parse_saved_wifi(output):
    """Names of the saved Wi-Fi networks from `nmcli -t -f NAME,TYPE connection show`."""
    names = set()
    for line in output.splitlines():
        parts = split_terse(line)
        if len(parts) >= 2 and parts[1] in ("802-11-wireless", "wifi"):
            names.add(parts[0])
    return names


def parse_devices(output):
    """`nmcli -t -f TYPE,STATE,CONNECTION device` -> (kind of the connection in use, its name)."""
    found = {}
    for line in output.splitlines():
        parts = split_terse(line)
        if len(parts) >= 3 and parts[1].startswith("connected") and "externally" not in parts[1]:
            found.setdefault(parts[0], parts[2])
    for kind in ("ethernet", "wifi", "gsm", "bt"):
        if kind in found:
            return kind, found[kind]
    return None, ""


def vpn_connections(output):
    """(name, is it up) of every VPN in `nmcli -t -f NAME,TYPE,ACTIVE connection show`, up ones first."""
    found = [(parts[0], parts[2] == "yes") for parts in map(split_terse, output.splitlines())
             if len(parts) >= 3 and parts[1] in ("vpn", "wireguard")]
    return sorted(found, key=lambda v: not v[1])


def signal_level(signal):
    for limit, name in ((75, "excellent"), (50, "good"), (25, "ok")):
        if signal >= limit:
            return name
    return "weak"


def parse_volume(output):
    """`wpctl get-volume` -> (0.0..1.5, muted), or None."""
    match = re.search(r"Volume:\s*([0-9.]+)(\s*\[MUTED\])?", output)
    return (float(match.group(1)), bool(match.group(2))) if match else None


def sound_event(line):
    """Does this line of `pactl subscribe` mean the loudness may have changed?"""
    return " on sink #" in line or " on server" in line


def volume_icon(volume, muted):
    if muted or volume <= 0:
        name = "muted"
    else:
        name = "high" if volume > 0.66 else "medium" if volume > 0.33 else "low"
    return "audio-volume-%s-symbolic" % name


def _number(path):
    try:
        with open(path, encoding="ascii") as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return None


def _word(path):
    try:
        with open(path, encoding="ascii") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def battery(root="/sys/class/power_supply"):
    """{"percent", "charging", "full", "seconds"} of the computer's battery, or None."""
    for folder in sorted(glob.glob(os.path.join(root, "*"))):
        if _word(os.path.join(folder, "type")) != "Battery" or _word(os.path.join(folder, "scope")) == "Device":
            continue  # a mouse's or a phone's battery is not this computer's
        percent = _number(os.path.join(folder, "capacity"))
        if percent is None:
            continue
        status = _word(os.path.join(folder, "status"))
        seconds = None
        for now, full, rate in (("charge_now", "charge_full", "current_now"),
                                ("energy_now", "energy_full", "power_now")):
            have, top, flow = (_number(os.path.join(folder, name)) for name in (now, full, rate))
            if have is not None and top is not None and flow:
                left = top - have if status == "Charging" else have
                seconds = int(max(0, left) * 3600 / abs(flow))
                break
        return {"percent": max(0, min(100, percent)), "charging": status == "Charging",
                "full": status == "Full", "seconds": seconds}
    return None


class Steady:
    """The battery, with plugging in and out believed only once it has stayed that way for a moment.

    A power flicker that is over within `hold` seconds never shows; the percentage is always the latest.
    """

    def __init__(self, hold=2.0):
        self.hold, self.shown, self.since = hold, None, None

    def read(self, state, now):
        if state is None:
            return None
        power = (state["charging"], state["full"])
        if self.shown is None or power == (self.shown["charging"], self.shown["full"]):
            self.shown, self.since = state, None
        elif self.since is None or self.since[0] != power:
            self.since = (power, now)
        elif now - self.since[1] >= self.hold:
            self.shown, self.since = state, None
        return dict(state, charging=self.shown["charging"], full=self.shown["full"],
                    seconds=state["seconds"] if self.since is None else self.shown["seconds"])


# ---- the hardware quick look

def _text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def cpu_times(proc="/proc"):
    """(busy, total) processor time so far; two readings give the load between them."""
    fields = [int(x) for x in _text(os.path.join(proc, "stat")).split("\n", 1)[0].split()[1:9]]
    if len(fields) < 5:
        return 0, 0
    return sum(fields) - fields[3] - fields[4], sum(fields)


def cpu_percent(before, after):
    total = after[1] - before[1]
    return round(100 * (after[0] - before[0]) / total) if total > 0 else 0


def memory(proc="/proc"):
    """{"used", "total", "swap_used", "swap_total"} in bytes."""
    values = {}
    for line in _text(os.path.join(proc, "meminfo")).splitlines():
        name, _, rest = line.partition(":")
        if rest.split():
            values[name] = int(rest.split()[0]) * 1024
    total, swap = values.get("MemTotal", 0), values.get("SwapTotal", 0)
    return {"used": total - values.get("MemAvailable", total), "total": total,
            "swap_used": swap - values.get("SwapFree", swap), "swap_total": swap}


def temperature(root="/sys/class/hwmon"):
    """The processor's temperature in degrees, or None."""
    for folder in sorted(glob.glob(os.path.join(root, "hwmon*"))):
        if _word(os.path.join(folder, "name")) not in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu_thermal_zone"):
            continue
        read = [_number(path) for path in glob.glob(os.path.join(folder, "temp*_input"))]
        read = [value for value in read if value is not None]
        if read:
            return round(max(read) / 1000)
    return None


def fans(root="/sys/class/hwmon"):
    """Speeds of the fans that report one, in turns per minute."""
    found = (_number(path) for path in sorted(glob.glob(os.path.join(root, "hwmon*", "fan*_input"))))
    return [int(value) for value in found if value is not None]


def net_bytes(proc="/proc"):
    """(received, sent) over the real network cards, not the loopback or virtual ones."""
    received = sent = 0
    for line in _text(os.path.join(proc, "net", "dev")).splitlines()[2:]:
        name, _, rest = line.partition(":")
        if name.strip().startswith(("lo", "veth", "docker", "podman", "br-", "virbr", "tailscale", "tun")):
            continue
        fields = rest.split()
        if len(fields) >= 9:
            received += int(fields[0])
            sent += int(fields[8])
    return received, sent


def size_text(count):
    for unit in ("B", "KB", "MB", "GB"):
        if count < 1024:
            return ("%.1f %s" if unit == "GB" else "%.0f %s") % (count, unit)
        count /= 1024
    return "%.1f TB" % count


def rate_text(count):
    """Bytes a second, short, for the bar: 0 KB, 999 KB, 1.2 MB, 35 MB."""
    count /= 1024
    for unit in ("KB", "MB"):
        if count < 999.5:
            return ("%.1f %s" if unit == "MB" and count < 9.95 else "%.0f %s") % (count, unit)
        count /= 1024
    return "%.1f GB" % count


def battery_text(state):
    if state["full"]:
        return "Fully charged"
    text = "Charging" if state["charging"] else "On battery"
    if state["seconds"]:
        hours, minutes = divmod(state["seconds"] // 60, 60)
        left = "%d h %02d min" % (hours, minutes) if hours else "%d min" % minutes
        text += ", %s %s" % (left, "until full" if state["charging"] else "left")
    return text


def light(root, pattern):
    """(device name, share from 0 to 1) of the first light under root matching pattern, or None."""
    for folder in sorted(glob.glob(os.path.join(root, pattern))):
        now = _number(os.path.join(folder, "brightness"))
        top = _number(os.path.join(folder, "max_brightness"))
        if now is not None and top:
            return os.path.basename(folder), now / top
    return None
