"""The panel's colours, taken from the HeapOS theme."""
import json
import os
import re

DEFAULT_ACCENT = "#0A84FF"  # only used when no theme file says otherwise
SYSTEM_THEME = "/etc/xdg/heap/theme.json"


def load_theme(home, system=SYSTEM_THEME):
    theme = {"accent": DEFAULT_ACCENT, "mode": "dark"}
    for path in (system, os.path.join(home, ".config/heap/theme.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if re.fullmatch(r"#[0-9a-fA-F]{6}", str(data.get("accent", ""))):
            theme["accent"] = data["accent"]
        if data.get("mode") in ("dark", "light"):
            theme["mode"] = data["mode"]
    return theme


def text_on(color):
    """Black or white, whichever reads better on the accent."""
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return "#0d100e" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.179 else "#ffffff"


def css(theme):
    accent = theme["accent"]
    colors = {
        "dark": {"bg": "#161a18", "fg": "#e8ece9", "dim": "#98a29c", "line": "#2e3531",
                 "hover": "#222825", "shade": "rgba(0,0,0,0.35)", "error": "#ff8a80"},
        "light": {"bg": "#f7f8f7", "fg": "#1b1f1d", "dim": "#5f6863", "line": "#d5dad7",
                  "hover": "#e9ecea", "shade": "rgba(0,0,0,0.18)", "error": "#b3261e"},
    }[theme["mode"]]
    colors.update(accent=accent, on=text_on(accent))
    return """
window.heap-launcher { background: %(shade)s; }
.cl-panel {
  background: %(bg)s; color: %(fg)s; border: 1px solid %(line)s; border-radius: 16px;
  padding: 8px; box-shadow: 0 16px 40px rgba(0,0,0,0.45);
}
.cl-search { padding: 0 8px; }
.cl-search > image { color: %(dim)s; }
entry.cl-entry, entry.cl-entry:focus-within {
  background: transparent; border: none; box-shadow: none; outline: none;
  color: %(fg)s; caret-color: %(accent)s; font-size: 20px; min-height: 44px;
}
entry.cl-entry > text > placeholder { color: %(dim)s; }
entry.cl-entry > text > selection { background: %(accent)s; color: %(on)s; }
.cl-list { background: transparent; }
.cl-list > row { background: transparent; color: %(fg)s; border-radius: 10px; padding: 6px 10px; }
.cl-list > row:hover { background: %(hover)s; }
.cl-list > row:selected { background: %(accent)s; color: %(on)s; }
.cl-small { color: %(dim)s; font-size: 12px; }
.cl-list > row:selected .cl-small { color: %(on)s; opacity: 0.8; }
.cl-status { color: %(dim)s; font-size: 12px; padding: 6px 10px 2px 10px; }
.cl-status.cl-error { color: %(error)s; }
""" % colors
