"""Recently used documents, as GTK apps record them."""
import os
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import unquote, urlparse


def _time(text):
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


def load(path, limit=100):
    """File paths, newest first. A missing or broken list is just empty."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError, ValueError):
        return []
    found = {}
    for bookmark in root.iter("bookmark"):
        url = urlparse(bookmark.get("href", ""))
        if url.scheme != "file":
            continue
        target = unquote(url.path)
        if not target or any(part.startswith(".") for part in target.split("/")):
            continue
        when = max(_time(bookmark.get(k)) for k in ("modified", "visited", "added"))
        found[target] = max(when, found.get(target, 0.0))
    return sorted(found, key=found.get, reverse=True)[:limit]


def default_path(env):
    home = env.get("HOME") or os.path.expanduser("~")
    data = env.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
    return os.path.join(data, "recently-used.xbel")
