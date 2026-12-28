"""The theme itself: settings file, colours and the text of every themed config file.

No display and no gi imports, so it can be tested anywhere.
"""
import colorsys
import json
import os
import re
import tempfile

DEFAULT_THEME = {"accent": "#0a84ff", "mode": "dark", "wallpaper": None, "rotate": "never",
                 "natural_touchpad": True, "natural_mouse": False}
ROTATIONS = ("never", "daily", "weekly", "monthly")
MODES = ("dark", "light")
SYSTEM_THEME = "/etc/xdg/heap/theme.json"
PICTURE_TYPES = (".png", ".jpg", ".jpeg")

PALETTES = {
    "dark": {"bg": "#1e1e20", "surface": "#2a2a2d", "fg": "#f2f2f7", "muted": "#a1a1a8",
             "border": "#47474c", "urgent": "#ff453a"},
    "light": {"bg": "#f4f6f4", "surface": "#ffffff", "fg": "#1c211e", "muted": "#5f6863",
              "border": "#d5dbd7", "urgent": "#c4302b"},
}

# the nine accent colours libadwaita knows by name, for apps that cannot take any colour
NAMED_ACCENTS = {
    "blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a", "yellow": "#c88800",
    "orange": "#ed5b00", "red": "#e62d42", "pink": "#d56199", "purple": "#9141ac",
    "slate": "#6f8396",
}

OWNER_MARK = "Managed by heap-theme"
OWNER_NOTE = OWNER_MARK + ". Delete this line to keep your own edits."
BLOCK_BEGIN = "/* >>> heap-theme: colours (this block is rewritten automatically) */"
BLOCK_END = "/* <<< heap-theme */"
IMPORT_NAME = "heap-theme.css"


class ThemeError(ValueError):
    """A value that cannot be used; the message is meant for the user."""


# ---------------------------------------------------------------- values

def normalize_color(value):
    """'#7DDB3B' or '7ddb3b' -> '#7ddb3b'."""
    text = str(value).strip()
    if not re.fullmatch(r"#?[0-9A-Fa-f]{6}", text):
        raise ThemeError("Not a colour: %s (use the form #RRGGBB)" % value)
    return "#" + text.lstrip("#").lower()


def normalize_mode(value):
    text = str(value).strip().lower()
    if text not in MODES:
        raise ThemeError("The mode must be dark or light, not %s" % value)
    return text


def normalize_wallpaper(value, base_dir=None):
    """None = a national park photo, 'none' = theme background, '#rrggbb' = colour, else a picture path."""
    if value is None:
        return None
    text = str(value)
    if text.strip().lower() in ("", "default", "null"):
        return None
    if text.strip().lower() == "none":
        return "none"
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", text.strip()):
        return text.strip().lower()
    path = os.path.expanduser(text)
    if not os.path.isabs(path):
        path = os.path.abspath(os.path.join(base_dir or os.getcwd(), path))
    if not path.lower().endswith(PICTURE_TYPES):
        raise ThemeError("Choose a PNG or JPEG picture, not %s" % os.path.basename(path))
    return path


def normalize_rotate(value):
    text = str(value).strip().lower()
    if text not in ROTATIONS:
        raise ThemeError("Change the photo never, daily, weekly or monthly, not %s" % value)
    return text


def normalize_switch(value):
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text not in ("true", "false", "on", "off"):
        raise ThemeError("Use on or off, not %s" % value)
    return text in ("true", "on")


_NORMALIZERS = {"accent": normalize_color, "mode": normalize_mode, "wallpaper": normalize_wallpaper,
                "rotate": normalize_rotate, "natural_touchpad": normalize_switch,
                "natural_mouse": normalize_switch}


def normalize(key, value):
    if key not in _NORMALIZERS:
        raise ThemeError("Unknown theme setting: %s" % key)
    return _NORMALIZERS[key](value)


def _read_json(path, warnings):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        warnings.append("Could not read %s (%s), using the defaults" % (path, error))
        return {}
    if not isinstance(data, dict):
        warnings.append("%s does not contain theme settings, using the defaults" % path)
        return {}
    return data


def load_theme(user_path, system_path=SYSTEM_THEME):
    """Defaults, then the system file, then the user's file. Returns (theme, warnings)."""
    theme, warnings = dict(DEFAULT_THEME), []
    for path in (system_path, user_path):
        for key, value in _read_json(path, warnings).items():
            if key not in _NORMALIZERS:
                continue
            try:
                theme[key] = normalize(key, value)
            except ThemeError as error:
                warnings.append("%s in %s" % (error, path))
    return theme, warnings


def save_theme(path, theme):
    write_file(path, json.dumps({key: theme[key] for key in DEFAULT_THEME}, indent=2) + "\n")


# ---------------------------------------------------------------- files

def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def write_file(path, content):
    """Atomic write that changes nothing (and says so) when the content is already there.

    A symlinked file is written through the link, so dotfile setups keep their link.
    """
    target = os.path.realpath(path)
    if read_text(target) == content:
        return False
    folder = os.path.dirname(target)
    os.makedirs(folder, exist_ok=True)
    try:
        mode = os.stat(target).st_mode & 0o777
    except OSError:
        mode = 0o644
    handle, partial = tempfile.mkstemp(dir=folder, prefix=".heap-theme-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="surrogateescape", newline="") as out:
            out.write(content)
        os.chmod(partial, mode)
        os.replace(partial, target)
    finally:
        if os.path.exists(partial):
            os.unlink(partial)
    return True


def is_ours(path, default_copy=None):
    """May heap-theme replace this whole file? Yes if it is missing, ours, or an untouched default."""
    text = read_text(path)
    if text is None or not text.strip():
        return True
    if OWNER_MARK in text.split("\n", 1)[0]:
        return True
    if default_copy:
        try:
            return text == read_text(default_copy)
        except OSError:
            return False
    return False


_LEADING = re.compile(
    r"""(?:\s+|/\*.*?\*/|@(?:charset|import)\b(?:"[^"\n]*"|'[^'\n]*'|[^;"'\n])*;)*""", re.S)


def with_import_block(text):
    """Return text with our one-line @import inserted or refreshed, the user's content untouched.

    The block goes after the user's own leading @import lines (CSS ignores imports that follow a
    rule) and before their rules, so anything they define themselves still wins.
    """
    block = '%s\n@import url("%s");\n%s\n' % (BLOCK_BEGIN, IMPORT_NAME, BLOCK_END)
    text = text or ""
    start = text.find(BLOCK_BEGIN)
    if start != -1:
        end = text.find(BLOCK_END, start)
        if end != -1:
            end += len(BLOCK_END)
            if text[end:end + 1] == "\n":
                end += 1
            text = text[:start] + text[end:]
    cut = _LEADING.match(text).end()
    head, tail = text[:cut], text[cut:]
    if head and not head.endswith("\n"):
        head += "\n"
    return head + block + tail


DISPLAYS_BEGIN = "-- >>> heap-theme: your screen layout from Settings, Displays (keep this block)"
DISPLAYS_END = "-- <<< heap-theme"
DISPLAYS_BLOCK = DISPLAYS_BEGIN + """
do
  local layout = (os.getenv("HOME") or "") .. "/.config/hypr/monitors.lua"
  local file = io.open(layout)
  if file then
    file:close()
    require(layout) -- require, not dofile, so Hyprland notices when the file changes
  end
end
""" + DISPLAYS_END + "\n"


def ensure_display_layout(config_home):
    """Let the display tool work and make Hyprland load what it saves. True if something changed.

    The display tool needs ~/.config/hypr to exist, and writes monitors.lua there. The system's
    Hyprland config only reads ~/.config/heap/hyprland.lua, so a marked block at the top of that
    file (the user's own lines stay below it, and win) loads the layout.
    """
    os.makedirs(os.path.join(config_home, "hypr"), exist_ok=True)
    path = os.path.join(config_home, "heap", "hyprland.lua")
    text = read_text(path) or ""
    if DISPLAYS_BEGIN in text:
        return False
    return write_file(path, DISPLAYS_BLOCK + text)


# ---------------------------------------------------------------- colour maths

def rgb(color):
    text = color.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def to_hex(values):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in values)


def mix(first, second, share):
    """share 0 gives first, 1 gives second."""
    a, b = rgb(first), rgb(second)
    return to_hex(a[i] + (b[i] - a[i]) * share for i in range(3))


def luminance(color):
    def channel(value):
        value /= 255.0
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(first, second):
    a, b = sorted((luminance(first), luminance(second)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def on_color(background):
    """The text colour to put on top of background."""
    return max(("#ffffff", "#101312"), key=lambda fg: contrast(fg, background))


def readable(color, background, ratio=4.5):
    """color, lightened or darkened just enough to be read on background."""
    towards = "#ffffff" if luminance(background) < 0.2 else "#000000"
    for step in range(0, 101, 4):
        candidate = mix(color, towards, step / 100.0)
        if contrast(candidate, background) >= ratio:
            return candidate
    return towards


def nearest_named_accent(color):
    def hls(value):
        return colorsys.rgb_to_hls(*(v / 255.0 for v in rgb(value)))

    hue, _, saturation = hls(color)
    if saturation < 0.2:
        return "slate"

    def distance(name):
        gap = abs(hls(NAMED_ACCENTS[name])[0] - hue)
        return min(gap, 1 - gap)

    return min((name for name in NAMED_ACCENTS if name != "slate"), key=distance)


def rgba_css(color, alpha):
    return "rgba(%d, %d, %d, %.2f)" % (rgb(color) + (alpha,))


def hexa(color, alpha="ff"):
    return color.lstrip("#") + alpha


# ---------------------------------------------------------------- renderers

def _view(theme):
    colors = dict(PALETTES[theme["mode"]])
    colors["accent"] = theme["accent"]
    colors["on_accent"] = on_color(theme["accent"])
    colors["accent_text"] = readable(theme["accent"], colors["bg"])
    return colors


# No title bars, in any app, whenever it is installed. GTK draws them itself (the window manager draws none), so the
# user's stylesheet, which every GTK app reads, pushes them out of sight. Pop-up dialogs keep theirs: the Open, Save
# and Cancel buttons live there. A window that needs its bar (setup assistants) gives it the class "keep".
# (the :not(.keep) on the dialog lines is what makes them outweigh the line that hides)
NO_TITLE_BARS_3 = ("headerbar:not(.keep), .titlebar:not(.keep) { margin-top: -47px; opacity: 0; }\n"
                   "dialog headerbar:not(.keep), .dialog headerbar:not(.keep), dialog .titlebar:not(.keep), "
                   ".dialog .titlebar:not(.keep), messagedialog .titlebar:not(.keep) { margin-top: 0; opacity: 1; }\n")

# GTK 4: the bar is made exactly as tall as what it is pulled up by (some are shorter, and left a sliver), and
# a toolbar view's own spacing and line around it go too (Text Editor showed them as a strip).
NO_TITLE_BARS_4 = ("headerbar:not(.keep) { min-height: 47px; margin-top: -47px; padding-top: 0; padding-bottom: 0; "
                   "border-width: 0; opacity: 0; }\n"
                   "dialog headerbar:not(.keep), window.dialog headerbar:not(.keep), floating-sheet headerbar:not(.keep), "
                   "bottom-sheet headerbar:not(.keep) "
                   "{ min-height: 47px; margin-top: 0; opacity: 1; }\n"
                   "toolbarview > .top-bar .collapse-spacing { padding-top: 0; padding-bottom: 0; }\n"
                   "toolbarview > .top-bar { box-shadow: none; border-bottom-width: 0; }\n"
                   "dialog toolbarview > .top-bar .collapse-spacing, floating-sheet toolbarview > .top-bar .collapse-spacing, "
                   "bottom-sheet toolbarview > .top-bar .collapse-spacing { padding-top: 3px; padding-bottom: 3px; }\n")


def gtk3_css(theme):
    c = _view(theme)
    return ("/* %s */\n"
            "@define-color accent_color %s;\n"
            "@define-color accent_bg_color %s;\n"
            "@define-color accent_fg_color %s;\n"
            "%s") % (OWNER_NOTE, c["accent_text"], c["accent"], c["on_accent"], NO_TITLE_BARS_3)


def gtk4_css(theme):
    # only the accent, which is the same in dark and light, so open apps can still switch mode
    c = _view(theme)
    return ("/* %s */\n"
            ":root {\n"
            "  --accent-bg-color: %s;\n"
            "  --accent-fg-color: %s;\n"
            "}\n"
            "@define-color accent_bg_color %s;\n"
            "@define-color accent_fg_color %s;\n"
            "%s") % (OWNER_NOTE, c["accent"], c["on_accent"], c["accent"], c["on_accent"], NO_TITLE_BARS_4)


def dock_css(theme):
    """Only the accent: the dock itself is always dark."""
    c = _view(dict(theme, mode="dark"))
    return ("/* %s */\n"
            "@define-color accent %s;\n"
            "@define-color on_accent %s;\n"
            "@define-color accent_text %s;\n") % (OWNER_NOTE, c["accent"], c["on_accent"], c["accent_text"])


def hypr_lua(theme):
    c = _view(theme)
    return ('-- %s\n'
            'return { accent = "rgba(%s)", background = "%s", natural_touchpad = %s, natural_mouse = %s }\n') % (
                OWNER_NOTE, hexa(c["accent"]), c["bg"], str(theme["natural_touchpad"]).lower(),
                str(theme["natural_mouse"]).lower())


def hyprlock_conf(theme):
    return "# %s\n$accent = rgba(%s)\n" % (OWNER_NOTE, hexa(theme["accent"]))


def fuzzel_ini(theme):
    c = _view(theme)
    colors = [
        ("background", hexa(c["surface"], "f5")), ("text", hexa(c["fg"])), ("message", hexa(c["muted"])),
        ("prompt", hexa(c["accent_text"])), ("placeholder", hexa(c["muted"])), ("input", hexa(c["fg"])),
        ("match", hexa(c["accent_text"])), ("selection", hexa(c["accent"])),
        ("selection-text", hexa(c["on_accent"])), ("selection-match", hexa(c["on_accent"])),
        ("counter", hexa(c["muted"])), ("border", hexa(c["accent"])),
    ]
    return ("# %s\n"
            "[main]\n"
            "font=Inter:size=13\n"
            "icon-theme=HeapOS\n"
            "width=40\n"
            "horizontal-pad=18\n"
            "vertical-pad=14\n"
            "inner-pad=10\n\n"
            "[colors]\n"
            "%s\n\n"
            "[border]\n"
            "width=1\n"
            "radius=12\n") % (OWNER_NOTE, "\n".join("%s=%s" % pair for pair in colors))


def mako_config(theme):
    c = _view(theme)
    return ("# %s\n"
            "font=Inter 11\n"
            "background-color=#%s\n"
            "text-color=%s\n"
            "border-color=%s\n"
            "progress-color=over #%s\n"
            "border-size=1\n"
            "border-radius=12\n"
            "padding=12\n"
            "margin=10\n"
            "width=360\n"
            "default-timeout=6000\n"
            "anchor=top-right\n\n"
            "[urgency=critical]\n"
            "border-color=%s\n"
            "default-timeout=0\n") % (OWNER_NOTE, hexa(c["surface"], "f5"), c["fg"], c["accent"],
                                      hexa(c["accent"], "55"), c["urgent"])


def drawer_css(theme):
    """The app grid (Super on its own)."""
    c = _view(theme)
    return ("/* %s */\n"
            "window { background-color: %s; color: %s; }\n"
            "button, image { background: none; border: none; box-shadow: none; }\n"
            "button { padding: 14px; border-radius: 18px; color: %s; }\n"
            "button:hover, button:focus { background-color: %s; }\n"
            # the chosen app: a ring that follows the rounded corners (GTK's own outline is square)
            "button:focus { outline: none; box-shadow: inset 0 0 0 2px %s; }\n"
            "entry { border-radius: 12px; border: 1px solid %s; background-color: %s; }\n"
            "entry:focus { border-color: %s; }\n"
            "#status-label { font-size: 0; opacity: 0; }\n") % (
                OWNER_NOTE, rgba_css(c["bg"], 0.88), c["fg"], c["fg"], rgba_css(c["fg"], 0.12), c["accent"],
                c["border"], rgba_css(c["surface"], 0.9), c["accent"])


# ---------------------------------------------------------------- the whole set

def _short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def write_all(theme, config_home):
    """Write every themed file below config_home.

    Returns (changed, notes, errors): the names of the surfaces whose files changed, plain
    remarks about files left alone, and problems the user should hear about.
    """
    changed, notes, errors = set(), [], []

    def put(surface, path, content):
        try:
            if write_file(path, content):
                changed.add(surface)
        except OSError as error:
            errors.append("Could not write %s: %s" % (_short(path), error.strerror or error))

    def at(*parts):
        return os.path.join(config_home, *parts)

    # files of our own that carry only colours
    put("hyprland", at("heap", "hypr-colors.lua"), hypr_lua(theme))
    put("lock", at("heap", "hyprlock-colors.conf"), hyprlock_conf(theme))

    put("dock", at("heap", "dock.css"), dock_css(theme))

    # stylesheets the user may also edit: we only keep one import line in them
    for surface, folder, render in (("gtk3", "gtk-3.0", gtk3_css), ("gtk4", "gtk-4.0", gtk4_css)):
        put(surface, at(folder, IMPORT_NAME), render(theme))
        main_css = at(folder, "gtk.css")
        try:
            current = read_text(main_css)
        except OSError as error:
            errors.append("Could not read %s: %s" % (_short(main_css), error.strerror or error))
            continue
        put(surface, main_css, with_import_block(current))

    # whole files: only when they are ours to replace
    for surface, path, render, default in (
            ("fuzzel", at("fuzzel", "fuzzel.ini"), fuzzel_ini, None),
            ("mako", at("mako", "config"), mako_config, None),
            ("drawer", at("nwg-drawer", "drawer.css"), drawer_css, None)):
        try:
            ours = is_ours(path, default)
        except OSError as error:
            errors.append("Could not read %s: %s" % (_short(path), error.strerror or error))
            continue
        if ours:
            put(surface, path, render(theme))
        else:
            notes.append("Left your own %s as it is" % _short(path))
    return changed, notes, errors
