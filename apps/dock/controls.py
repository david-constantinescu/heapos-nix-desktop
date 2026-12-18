"""What can be in the control center, where each control goes, and what is remembered about it. No gi."""
from collections import namedtuple

COLUMNS = 4
SMALL, TILE, FULL = 1, 2, 4  # how many of the four columns a control takes

Control = namedtuple("Control", "id title caption icon sizes size")


def _control(id, title, icon, sizes=(SMALL, TILE), size=SMALL, caption=None):
    return Control(id, title, caption or title, icon, sizes, size)


# in the order a new user sees them
CATALOG = (
    _control("wifi", "Wi-Fi", "network-wireless-symbolic", size=TILE),
    _control("bluetooth", "Bluetooth", "bluetooth-active-symbolic", size=TILE),
    _control("focus", "Do Not Disturb", "notifications-disabled-symbolic", size=TILE, caption="Focus"),
    _control("night", "Night Shift", "night-light-symbolic", caption="Night"),
    _control("airplane", "Airplane Mode", "airplane-mode-symbolic", caption="Airplane"),
    _control("display", "Display", "display-brightness-symbolic", sizes=(FULL,), size=FULL),
    _control("sound", "Sound", "audio-volume-high-symbolic", sizes=(FULL,), size=FULL),
    _control("keyboard", "Keyboard Light", "keyboard-brightness-symbolic", sizes=(FULL,), size=FULL),
    _control("mic", "Microphone", "audio-input-microphone-symbolic", sizes=(FULL,), size=FULL),
    _control("screenshot", "Screenshot", "applets-screenshooter-symbolic", caption="Capture"),
    _control("record", "Screen Recording", "media-record-symbolic", caption="Record"),
    _control("awake", "Keep Awake", "view-reveal-symbolic", caption="Awake"),
    _control("lock", "Lock Screen", "system-lock-screen-symbolic", caption="Lock"),
    _control("calculator", "Calculator", "accessories-calculator-symbolic"),
    _control("timer", "Timer", "alarm-symbolic"),
    _control("picker", "Color Picker", "color-select-symbolic", caption="Color"),
    _control("clipboard", "Clipboard History", "edit-paste-symbolic", caption="Clipboard"),
    _control("power", "Low Power Mode", "power-profile-power-saver-symbolic", caption="Low Power"),
    _control("vpn", "VPN", "network-vpn-symbolic"),
    _control("battery", "Battery", "battery-symbolic", sizes=(TILE, FULL), size=FULL),
    # off until added
    _control("zoom", "Zoom", "zoom-in-symbolic"),
    _control("sleep", "Sleep", "weather-clear-night-symbolic"),
    _control("displays", "Screen Mirroring", "video-display-symbolic", caption="Mirroring"),
    _control("notes", "Quick Note", "accessories-text-editor-symbolic", caption="Note"),
    _control("files", "Files", "folder-symbolic"),
    _control("settings", "Settings", "preferences-system-symbolic"),
)
BY_ID = {control.id: control for control in CATALOG}
OFF_AT_FIRST = ("zoom", "sleep", "displays", "notes", "files", "settings")


def default_layout():
    """{"shown": [[id, size], ...], "hidden": [id, ...]}"""
    return {"shown": [[c.id, c.size] for c in CATALOG if c.id not in OFF_AT_FIRST],
            "hidden": list(OFF_AT_FIRST)}


def clean_layout(saved):
    """A usable layout from whatever was in the file.

    Unknown ids and sizes are dropped; a control that did not exist when the file was written
    shows up where a new user would find it (at the end, or among the hidden ones).
    """
    base = default_layout()
    if not isinstance(saved, dict) or not isinstance(saved.get("shown"), list):
        return base
    shown, seen = [], set()
    for entry in saved["shown"]:
        if not (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str)):
            continue
        control = BY_ID.get(entry[0])
        if control and control.id not in seen:
            seen.add(control.id)
            shown.append([control.id, entry[1] if entry[1] in control.sizes else control.size])
    hidden = []
    listed = saved.get("hidden")
    for name in listed if isinstance(listed, list) else []:
        if isinstance(name, str) and name in BY_ID and name not in seen:
            seen.add(name)
            hidden.append(name)
    for name, size in base["shown"]:
        if name not in seen:
            shown.append([name, size])
    hidden += [name for name in base["hidden"] if name not in seen]
    return {"shown": shown, "hidden": hidden}


def pack(layout, missing=()):
    """[(id, column, row, width)]: controls in order, each on the next row when it does not fit."""
    cells, column, row = [], 0, 0
    for name, width in layout["shown"]:
        if name in missing:
            continue
        if column + width > COLUMNS:
            column, row = 0, row + 1
        cells.append((name, column, row, width))
        column += width
    return cells


# ---- editing; each returns a new layout

def _copy(layout):
    return {"shown": [list(entry) for entry in layout["shown"]], "hidden": list(layout["hidden"])}


def _index(layout, name):
    return next((i for i, entry in enumerate(layout["shown"]) if entry[0] == name), None)


def move(layout, name, delta, missing=()):
    """One place earlier (-1) or later (+1) among the controls that can be seen here."""
    new = _copy(layout)
    seen = [i for i, entry in enumerate(new["shown"]) if entry[0] not in missing]
    index = _index(new, name)
    if index not in seen:
        return new
    place = seen.index(index) + delta
    if 0 <= place < len(seen):
        other = seen[place]
        new["shown"][index], new["shown"][other] = new["shown"][other], new["shown"][index]
    return new


def drop(layout, name, onto):
    """Drag name onto another control: it takes that place and the others make room."""
    new = _copy(layout)
    start, end = _index(new, name), _index(new, onto)
    if start is None or end is None or start == end:
        return new
    new["shown"].insert(end, new["shown"].pop(start))
    return new


def remove(layout, name):
    new = _copy(layout)
    index = _index(new, name)
    if index is not None:
        del new["shown"][index]
        new["hidden"].append(name)
    return new


def add(layout, name):
    new = _copy(layout)
    if name in BY_ID and _index(new, name) is None:
        new["hidden"] = [n for n in new["hidden"] if n != name]
        new["shown"].append([name, BY_ID[name].size])
    return new


def resize(layout, name):
    """The next size this control can be."""
    new = _copy(layout)
    index = _index(new, name)
    if index is not None:
        sizes = BY_ID[name].sizes
        current = new["shown"][index][1]
        new["shown"][index][1] = sizes[(sizes.index(current) + 1) % len(sizes)] if current in sizes else sizes[0]
    return new
