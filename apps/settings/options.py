"""The options Settings keeps beyond its first pages: what they are, where each is stored and how it is applied.

No display needed here, so all of it can be tested. The choices live in ~/.config/heap/options.json;
what the desktop reads is written out from them:

  hypr    ~/.config/heap/hypr-options.lua   read by desktop/hyprland.lua at every start and reload
  idle    ~/.config/heap/hypridle.conf      read by hypridle when the session starts
  gsets   gsettings keys                    read by apps as they run
  mako    makoctl                           the notification daemon
  helper  heap-helper set KEY VALUE         things that belong to the whole computer
"""
import json
import os
import tempfile
from dataclasses import dataclass

SWITCH, CHOICE = "switch", "choice"


@dataclass
class Option:
    id: str
    page: str
    group: str
    title: str
    subtitle: str
    kind: str                       # switch or choice
    default: object
    target: str                     # hypr idle gsets mako helper
    choices: tuple = ()             # (value, label), for a choice
    keywords: tuple = ()            # what else someone might type to find it
    key: str = ""                   # the name it has where it is applied (gsettings key, helper key)


# page name, title, icon, one line about it
PAGES = (
    ("input", "Mouse & Trackpad", "input-mouse-symbolic", "How the pointer and the trackpad behave"),
    ("typing", "Typing", "input-keyboard-symbolic", "Key repeat and the number lock"),
    ("windows", "Windows & Animations", "view-restore-symbolic", "How windows open, move and look"),
    ("energy", "Energy", "battery-symbolic", "When the screen locks and the computer sleeps"),
    ("notifications", "Notifications", "preferences-system-notifications-symbolic", "Alerts and Do Not Disturb"),
    ("privacy", "Privacy & Security", "preferences-system-privacy-symbolic", "Who can get in, and how"),
    ("access", "Accessibility", "preferences-desktop-accessibility-symbolic", "Text size, cursor and motion"),
)

_SPEED = ((0.5, "Fast"), (0.75, "Quick"), (1.0, "Normal"), (1.5, "Slow"))
_MINUTES = tuple((m, "%d minute%s" % (m, "" if m == 1 else "s")) for m in (1, 2, 3, 5, 10, 15, 20, 30)) + (
    (60, "1 hour"), (0, "Never"))

OPTIONS = (
    # ---- mouse and trackpad
    Option("tap_to_click", "input", "Trackpad", "Tap to click", "Tap the trackpad instead of pressing it",
           SWITCH, True, "hypr", keywords=("tapping", "touchpad", "click")),
    Option("two_finger_right_click", "input", "Trackpad", "Two-finger click",
           "Click with two fingers for a right click", SWITCH, True, "hypr",
           keywords=("secondary click", "right click", "touchpad")),
    Option("disable_while_typing", "input", "Trackpad", "Ignore the trackpad while typing",
           "Stops a palm from moving the pointer", SWITCH, True, "hypr", keywords=("palm", "touchpad")),
    Option("scroll_speed", "input", "Scrolling", "Scrolling speed", "How far one swipe goes", CHOICE, 1.0, "hypr",
           ((0.5, "Slow"), (1.0, "Normal"), (1.5, "Fast"), (2.0, "Faster")), ("scroll", "swipe")),
    Option("pointer_speed", "input", "Pointer", "Tracking speed", "How fast the pointer follows your hand",
           CHOICE, 0.0, "hypr", ((-0.6, "Slow"), (-0.3, "A little slow"), (0.0, "Normal"), (0.3, "Fast"),
                                 (0.6, "Faster")), ("mouse speed", "pointer", "sensitivity")),
    # ---- typing
    Option("repeat_rate", "typing", "Holding a key", "Key repeat", "How fast a held key repeats", CHOICE, 25, "hypr",
           ((10, "Slow"), (15, "A little slow"), (25, "Normal"), (35, "Fast"), (50, "Faster")),
           ("repeat rate", "typing speed")),
    Option("repeat_delay", "typing", "Holding a key", "Delay until repeat", "How long before a held key repeats",
           CHOICE, 600, "hypr", ((300, "Short"), (450, "A little short"), (600, "Normal"), (900, "Long")),
           ("repeat delay",)),
    Option("numlock", "typing", "Keys", "Number lock on at start", "Turns Num Lock on when you sign in",
           SWITCH, False, "hypr", keywords=("numlock", "keypad")),
    # ---- windows and animations
    Option("animations", "windows", "Animations", "Animate windows", "Windows grow in, shrink out and glide",
           SWITCH, True, "hypr", keywords=("animation", "motion", "transitions", "effects")),
    Option("animation_speed", "windows", "Animations", "Animation speed", "How long the animations take",
           CHOICE, 0.5, "hypr", _SPEED, ("animation duration",)),
    Option("open_full", "windows", "Windows", "Open windows full size",
           "New windows fill the screen under the top bar", SWITCH, True, "hypr", keywords=("maximize", "maximise")),
    Option("spacing", "windows", "Windows", "Space between windows", "The gap around and between windows",
           CHOICE, "normal", "hypr", (("tight", "None"), ("small", "Small"), ("normal", "Normal"),
                                      ("roomy", "Large")), ("gaps", "margins")),
    Option("rounding", "windows", "Looks", "Window corners", "How round the corners are", CHOICE, 10, "hypr",
           ((0, "Square"), (6, "Slightly round"), (10, "Round"), (16, "Very round")), ("rounded corners",)),
    Option("blur", "windows", "Looks", "Blur behind windows", "Frosted glass where windows are see-through (slower on older graphics)",
           SWITCH, False, "hypr", keywords=("transparency", "glass", "frosted")),
    Option("shadows", "windows", "Looks", "Window shadows", "A soft shadow under every window (slower on older graphics)",
           SWITCH, False, "hypr", keywords=("shadow",)),
    # ---- energy
    Option("lock_after", "energy", "When you are away", "Lock the screen after",
           "Asks for your password to come back", CHOICE, 10, "idle", _MINUTES, ("lock", "screen lock")),
    Option("display_off_after", "energy", "When you are away", "Turn the display off after",
           "Saves power while you are away", CHOICE, 11, "idle", _MINUTES + ((11, "11 minutes"),),
           ("screen off", "screen timeout", "dim")),
    Option("sleep_after", "energy", "When you are away", "Put the computer to sleep after",
           "It wakes when you press a key", CHOICE, 15, "idle", _MINUTES, ("suspend", "sleep")),
    Option("password_on_wake", "energy", "Waking up", "Ask for a password when waking",
           "Locks the screen before the computer sleeps", SWITCH, True, "idle",
           keywords=("require password", "lock on sleep", "wake")),
    # ---- notifications
    Option("do_not_disturb", "notifications", "Focus", "Do Not Disturb", "Hides alerts until you turn it off",
           SWITCH, False, "mako", keywords=("focus", "silence", "quiet", "notifications off")),
    # ---- privacy and security
    Option("remote_login", "privacy", "Remote access", "Remote login (SSH)",
           "Lets other computers sign in to this one over the network", SWITCH, False, "helper",
           key="ssh", keywords=("ssh", "remote access", "sharing", "network login")),
    Option("remote_password", "privacy", "Remote access", "Allow a password for remote login",
           "Off means only computers with your key can sign in", SWITCH, True, "helper",
           key="sshPassword", keywords=("ssh password", "keys only")),
    Option("auto_login", "privacy", "Signing in", "Sign in automatically", "Skips the password at start-up",
           SWITCH, False, "helper", key="autoLogin", keywords=("autologin", "login", "password")),
    # ---- accessibility
    Option("text_size", "access", "Seeing", "Text size", "Makes the words in apps bigger", CHOICE, 1.0, "gsets",
           ((1.0, "Normal"), (1.15, "Larger"), (1.3, "Large"), (1.5, "Extra large")), ("font size", "zoom"),
           key="text-scaling-factor"),
    Option("cursor_theme", "access", "Seeing", "Pointer style", "The look of the arrow and the other pointers",
           CHOICE, "Adwaita", "gsets", (("Adwaita", "Standard"), ("macOS", "macOS, black"), ("macOS-White", "macOS, white")),
           ("cursor", "mouse pointer", "mac", "apple"), key="cursor-theme"),
    Option("cursor_size", "access", "Seeing", "Pointer size", "Makes the pointer easier to find", CHOICE, 18,
           "gsets", ((18, "Normal"), (24, "Large"), (32, "Larger"), (48, "Largest")), ("cursor", "mouse pointer"),
           key="cursor-size"),
    Option("reduce_motion", "access", "Motion", "Reduce motion", "Turns off animations", SWITCH, False, "gsets",
           keywords=("animations", "motion sickness"), key="enable-animations"),
)

BY_ID = {option.id: option for option in OPTIONS}

SPACING = {"tight": (0, 0), "small": (2, 4), "normal": (4, 8), "roomy": (8, 16)}


def options_for(page):
    return [option for option in OPTIONS if option.page == page]


def defaults():
    return {option.id: option.default for option in OPTIONS}


def _clean(option, value):
    """The value if it is one the option can have, else the default."""
    if option.kind == SWITCH:
        return value if isinstance(value, bool) else option.default
    allowed = [choice[0] for choice in option.choices]
    return value if value in allowed else option.default


def path(env=os.environ):
    home = env.get("HOME") or os.path.expanduser("~")
    return os.path.join(env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "heap", "options.json")


def load(file):
    """Everything, with what was not chosen at its default. A broken file counts as empty."""
    try:
        with open(file, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {option.id: _clean(option, saved.get(option.id, option.default)) for option in OPTIONS}


def write_atomic(file, text):
    folder = os.path.dirname(file)
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(temporary, file)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def save(file, values):
    write_atomic(file, json.dumps({k: values[k] for k in sorted(values)}, indent=1) + "\n")


# ---------------------------------------------------------------- what the desktop reads

def _lua(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return repr(value) if isinstance(value, float) else str(value)


def render_hypr(values):
    """hypr-options.lua: a table desktop/hyprland.lua reads. Only what differs from the defaults is needed,
    but all of it is written so that the file says what the desktop is doing."""
    inner, outer = SPACING[values["spacing"]]
    motion = values["animations"] and not values["reduce_motion"]
    rows = [
        ("animations", motion), ("animation_speed", float(values["animation_speed"])),
        ("open_full", values["open_full"]), ("gaps_in", inner), ("gaps_out", outer),
        ("rounding", values["rounding"]), ("blur", values["blur"]), ("shadows", values["shadows"]),
        ("tap_to_click", values["tap_to_click"]), ("two_finger_right_click", values["two_finger_right_click"]),
        ("disable_while_typing", values["disable_while_typing"]), ("scroll_speed", float(values["scroll_speed"])),
        ("pointer_speed", float(values["pointer_speed"])), ("repeat_rate", values["repeat_rate"]),
        ("repeat_delay", values["repeat_delay"]), ("numlock", values["numlock"]),
        ("cursor_size", values["cursor_size"]),
    ]
    body = "".join("  %s = %s,\n" % (name, _lua(value)) for name, value in rows)
    body += '  cursor_theme = "%s",\n' % values["cursor_theme"]  # one of the choices above, never free text
    return "-- written by heap-settings; change these there\nreturn {\n%s}\n" % body


def render_idle(values):
    """hypridle.conf: lock, display off and sleep at the times chosen (0 means never)."""
    lines = ["general {",
             "    lock_cmd = pidof hyprlock || hyprlock -c /etc/xdg/hypr/hyprlock.conf"]
    if values["password_on_wake"]:
        lines.append("    before_sleep_cmd = loginctl lock-session")
    lines += ["    after_sleep_cmd = hyprctl dispatch 'hl.dsp.dpms({ action = \"enable\" })'",
              "    # sleep waits until the lock screen is really up",
              "    inhibit_sleep = 3", "}"]
    listeners = (
        (values["lock_after"], "on-timeout = loginctl lock-session"),
        (values["display_off_after"], "on-timeout = hyprctl dispatch 'hl.dsp.dpms({ action = \"disable\" })'\n"
                                      "    on-resume = hyprctl dispatch 'hl.dsp.dpms({ action = \"enable\" })'"),
        (values["sleep_after"], "on-timeout = systemctl suspend"),
    )
    for minutes, action in listeners:
        if minutes:
            lines += ["listener {", "    timeout = %d" % (minutes * 60), "    %s" % action, "}"]
    return "\n".join(lines) + "\n"


def gsettings_commands(values):
    """What to run so that apps notice the accessibility choices."""
    return [
        ["gsettings", "set", "org.gnome.desktop.interface", "text-scaling-factor", str(float(values["text_size"]))],
        ["gsettings", "set", "org.gnome.desktop.interface", "cursor-theme", values["cursor_theme"]],
        ["gsettings", "set", "org.gnome.desktop.interface", "cursor-size", str(values["cursor_size"])],
        ["gsettings", "set", "org.gnome.desktop.interface", "enable-animations",
         "false" if values["reduce_motion"] else "true"],
        ["hyprctl", "setcursor", values["cursor_theme"], str(values["cursor_size"])],
    ]


def mako_command(values):
    return ["makoctl", "mode", "-a" if values["do_not_disturb"] else "-r", "do-not-disturb"]


def effects(option, values, env=os.environ):
    """The commands to run after this option changed, so that what is running notices."""
    base = os.path.dirname(path(env))
    steps = []
    if option.target == "hypr" or option.id == "reduce_motion":
        steps.append(["hyprctl", "reload"])
    if option.target == "idle":
        # only when the session runs it: the installer stick does not lock
        steps.append(["sh", "-c", 'pgrep -x hypridle >/dev/null || exit 0; pkill -x hypridle; '
                                  'setsid hypridle -c "$1" >/dev/null 2>&1 </dev/null &',
                      "sh", os.path.join(base, "hypridle.conf")])
    if option.target == "mako":
        steps.append(mako_command(values))
    if option.target == "gsets":
        steps += gsettings_commands(values)
    if option.id in ("cursor_theme", "cursor_size") and env.get("HEAP_WM") == "labwc":
        steps.append(["labwc", "--reconfigure"])
    return steps


def write_outputs(values, env=os.environ):
    """Write the files the desktop reads. Returns their paths."""
    base = os.path.dirname(path(env))
    lua, idle = os.path.join(base, "hypr-options.lua"), os.path.join(base, "hypridle.conf")
    write_atomic(lua, render_hypr(values))
    write_atomic(idle, render_idle(values))
    if env.get("HEAP_WM") == "labwc":
        write_labwc(values, env)
    return lua, idle


LABWC_MARK = "# written by heap-settings; change the pointer there"


def write_labwc(values, env=os.environ, system="/etc/xdg/labwc/environment"):
    """HeapOS Lite: labwc takes its pointer from an environment file, and the user's own replaces the system's.
    So it is the system's with the pointer changed. A file somebody wrote by hand is left alone."""
    home = env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", "/"), ".config")
    file = os.path.join(home, "labwc", "environment")
    try:
        with open(file, encoding="utf-8") as handle:
            if LABWC_MARK not in handle.read():
                return
    except FileNotFoundError:
        pass
    try:
        with open(system, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return
    lines = [line for line in lines if not line.startswith(("XCURSOR_THEME=", "XCURSOR_SIZE="))]
    lines += ["XCURSOR_THEME=%s" % values["cursor_theme"], "XCURSOR_SIZE=%d" % values["cursor_size"]]
    write_atomic(file, "\n".join([LABWC_MARK] + lines) + "\n")


# ---------------------------------------------------------------- finding things

def search_entries():
    """(key, title, subtitle, page, keywords): one for each option, for the search panel."""
    titles = {name: title for name, title, _icon, _about in PAGES}
    return [(option.id, option.title, titles[option.page], option.page,
             tuple(option.keywords) + (option.subtitle.lower(),)) for option in OPTIONS]
