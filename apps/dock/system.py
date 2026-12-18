"""What each control in the control center does to the computer. No drawing here.

A switch has read(done) and set(on); done(on, words, there) says how it stands, and whether this
computer has the thing at all. A slider has read(done) and set(percent); done(percent, icon, there).
A button is just a command line.
"""
import glob
import os
import shutil
import time

import docklib
from run import command

LIGHTS = "/sys/class/backlight"
LEDS = "/sys/class/leds"
SINK, SOURCE = "@DEFAULT_AUDIO_SINK@", "@DEFAULT_AUDIO_SOURCE@"
LIVE = "/etc/heap-live"

# control -> command line run by Hyprland when pressed
BUTTONS = {
    "screenshot": "heap-screenshot area",
    "picker": "hyprpicker --autocopy",
    "clipboard": "heap-clipboard",
    "lock": "hyprlock -c /etc/xdg/hypr/hyprlock.conf",
    "sleep": "systemctl suspend",
    "calculator": "uwsm app -- gnome-calculator",
    "timer": "uwsm app -- gnome-clocks",
    "notes": "uwsm app -- iotas",
    "files": "uwsm app -- nautilus",
    "settings": "uwsm app -- heap-settings",
    "displays": "uwsm app -- heap-settings --page displays",
}
# control -> program that must be installed for it to be offered
NEEDS = {
    "night": "hyprsunset", "record": "wf-recorder", "picker": "hyprpicker", "clipboard": "heap-clipboard",
    "power": "powerprofilesctl", "calculator": "gnome-calculator", "timer": "gnome-clocks", "notes": "iotas",
    "files": "nautilus", "settings": "heap-settings", "displays": "heap-settings",
}


def not_here():
    """Controls this computer cannot have, as far as can be told without waiting."""
    missing = {name for name, program in NEEDS.items() if not shutil.which(program)}
    if os.path.exists(LIVE):
        missing.add("lock")  # the USB stick's user has no password to unlock with
    if docklib.light(LIGHTS, "*") is None:
        missing.add("display")
    if docklib.light(LEDS, "*kbd_backlight*") is None:
        missing.add("keyboard")
    if docklib.battery() is None:
        missing.add("battery")
    if not glob.glob("/sys/class/bluetooth/*"):
        missing.add("bluetooth")
    missing.add("vpn")  # until NetworkManager says there is one
    return missing


# ---- background programs that are "on" while they run

def _running(unit, done):
    command(["systemctl", "--user", "is-active", "--quiet", unit], lambda ok, _o, _e: done(ok))


def _start(unit, argv, after, *properties):
    command(["systemd-run", "--user", "--collect", "--quiet", "--unit=" + unit,
             *("--property=" + p for p in properties), *argv], lambda *_: after())


def _stop(unit, after):
    command(["systemctl", "--user", "stop", unit], lambda *_: after())


class Switch:
    def __init__(self, read, set):
        self.read, self.set = read, set


def _wifi_read(done):
    def state(ok, out, _e):
        on = ok and out.strip() == "enabled"

        def name(_ok, devices, _e2):
            kind, connection = docklib.parse_devices(devices)
            done(on, (connection if kind == "wifi" else "Not connected") if on else "Off", True)

        command(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"], name)

    command(["nmcli", "-t", "-f", "WIFI", "general"], state)


def _bluetooth_read(done):
    def show(ok, out, _e):
        if not (ok and "Controller" in out):
            done(False, "Not available", False)
            return
        on = "Powered: yes" in out

        def devices(_ok, listing, _e2):
            names = [line.split(" ", 2)[2] for line in listing.splitlines() if line.startswith("Device ")]
            done(on, (names[0] if names else "On") if on else "Off", True)

        command(["bluetoothctl", "devices", "Connected"], devices)

    command(["bluetoothctl", "show"], show)


def _airplane_read(done):
    def wifi(_ok, out, _e):
        def bluetooth(_ok2, shown, _e2):
            on = out.strip() == "disabled" and "Powered: yes" not in shown
            done(on, "On" if on else "Off", True)

        command(["bluetoothctl", "show"], bluetooth)

    command(["nmcli", "radio", "wifi"], wifi)


def _airplane_set(on, after):
    command(["nmcli", "radio", "all", "off" if on else "on"], lambda *_: after())
    command(["bluetoothctl", "power", "off" if on else "on"])


def _focus_read(done):
    def show(_ok, out, _e):
        on = "do-not-disturb" in out.split()
        done(on, "On" if on else "Off", True)

    command(["makoctl", "mode"], show)


def _unit_read(unit):
    return lambda done: _running(unit, lambda on: done(on, "On" if on else "Off", True))


def _night_set(on, after):
    if on:
        _start("heap-night", ["hyprsunset", "--temperature", "4200"], after)
    else:
        _stop("heap-night", after)


def _awake_set(on, after):
    if on:  # neither hypridle nor the system itself dims, locks or suspends while this is held (a dark screen is not idle)
        _start("heap-awake", ["systemd-inhibit", "--what=idle:sleep", "--who=HeapOS", "--why=Keep Awake",
                              "sleep", "infinity"], after)
    else:
        _stop("heap-awake", after)


def _record_set(on, after):
    if not on:
        _stop("heap-record", lambda: (command(["notify-send", "Screen recording saved", "In your Videos folder"]),
                                      after()))
        return
    path = docklib.recording_path(os.path.expanduser("~"), time.localtime())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # ultrafast: an old processor must keep up. SIGINT lets the file be finished properly
    _start("heap-record", ["wf-recorder", "--file", path, "--codec", "libx264", "--pixel-format", "yuv420p",
                           "--codec-param", "preset=ultrafast"], after, "KillSignal=SIGINT")


def _zoom_read(done):
    def show(ok, out, _e):
        try:
            on = ok and float(out.split("float:", 1)[1].split()[0]) > 1.01
        except (IndexError, ValueError):
            done(False, "Off", ok)
            return
        done(on, "On" if on else "Off", True)

    command(["hyprctl", "getoption", "cursor:zoom_factor"], show)


def _zoom_set(on, after):
    command(["hyprctl", "eval", "hl.config({ cursor = { zoom_factor = %d } })" % (2 if on else 1)],
            lambda *_: after())


def _power_read(done):
    def show(ok, out, _e):
        on = out.strip() == "power-saver"
        done(on, "On" if on else "Off", ok)

    command(["powerprofilesctl", "get"], show)


def _vpn_read(done):
    def show(_ok, out, _e):
        found = docklib.vpn_connections(out)
        if not found:
            done(False, "None set up", False)
        else:
            done(found[0][1], found[0][0], True)

    command(["nmcli", "-t", "-f", "NAME,TYPE,ACTIVE", "connection", "show"], show)


def _vpn_set(on, after):
    def switch(_ok, out, _e):
        found = docklib.vpn_connections(out)
        if found:
            command(["nmcli", "connection", "up" if on else "down", "id", found[0][0]], lambda *_: after())

    command(["nmcli", "-t", "-f", "NAME,TYPE,ACTIVE", "connection", "show"], switch)


def _simple(argv_for):
    return lambda on, after: command(argv_for(on), lambda *_: after())


SWITCHES = {
    "wifi": Switch(_wifi_read, _simple(lambda on: ["nmcli", "radio", "wifi", "on" if on else "off"])),
    "bluetooth": Switch(_bluetooth_read, _simple(lambda on: ["bluetoothctl", "power", "on" if on else "off"])),
    "airplane": Switch(_airplane_read, _airplane_set),
    "focus": Switch(_focus_read, _simple(lambda on: ["makoctl", "mode", "-a" if on else "-r", "do-not-disturb"])),
    "night": Switch(_unit_read("heap-night"), _night_set),
    "awake": Switch(_unit_read("heap-awake"), _awake_set),
    "record": Switch(_unit_read("heap-record"), _record_set),
    "zoom": Switch(_zoom_read, _zoom_set),
    "power": Switch(_power_read, _simple(lambda on: ["powerprofilesctl", "set",
                                                     "power-saver" if on else "balanced"])),
    "vpn": Switch(_vpn_read, _vpn_set),
}


# ---- sliders

def _light_read(root, pattern, icon):
    def read(done):
        state = docklib.light(root, pattern)
        done(state[1] * 100 if state else 0, icon, state is not None)

    return read


def _light_set(root, pattern, lowest):
    def set(percent):
        state = docklib.light(root, pattern)
        if state:
            command(["brightnessctl", "-q", "-d", state[0], "set", "%d%%" % max(lowest, percent)])

    return set


def _volume_read(target, icon_for):
    def read(done):
        def show(_ok, out, _e):
            state = docklib.parse_volume(out)
            done(min(1.0, state[0]) * 100 if state else 0, icon_for(*state) if state else None, state is not None)

        command(["wpctl", "get-volume", target], show)

    return read


def _volume_set(target):
    def set(percent):
        command(["wpctl", "set-volume", target, "%d%%" % percent])
        command(["wpctl", "set-mute", target, "0"])

    return set


def _mic_icon(volume, muted):
    return "microphone-sensitivity-muted-symbolic" if muted or volume <= 0 else "audio-input-microphone-symbolic"


class Level:
    def __init__(self, read, set, mute=None):
        self.read, self.set, self.mute = read, set, mute


LEVELS = {
    "display": Level(_light_read(LIGHTS, "*", "display-brightness-symbolic"), _light_set(LIGHTS, "*", 0)),
    "keyboard": Level(_light_read(LEDS, "*kbd_backlight*", "keyboard-brightness-symbolic"),
                      _light_set(LEDS, "*kbd_backlight*", 0)),
    "sound": Level(_volume_read(SINK, docklib.volume_icon), _volume_set(SINK),
                   lambda after: command(["wpctl", "set-mute", SINK, "toggle"], lambda *_: after())),
    "mic": Level(_volume_read(SOURCE, _mic_icon), _volume_set(SOURCE),
                 lambda after: command(["wpctl", "set-mute", SOURCE, "toggle"], lambda *_: after())),
}
