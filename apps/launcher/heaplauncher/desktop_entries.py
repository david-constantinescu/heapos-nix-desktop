"""Finds installed apps (.desktop files), including web apps and Flatpaks."""
import os
import shutil
from dataclasses import dataclass, field


@dataclass
class App:
    id: str
    path: str
    name: str
    generic: str = ""
    icon: str = ""
    keywords: list = field(default_factory=list)
    comment: str = ""
    categories: list = field(default_factory=list)


def data_dirs(env):
    """Data folders in the order that decides which entry wins."""
    home = env.get("HOME") or os.path.expanduser("~")
    user = env.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
    system = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [user, os.path.join(user, "flatpak/exports/share")]
    dirs += [d for d in system.split(":") if d]
    dirs += ["/var/lib/flatpak/exports/share", "/run/current-system/sw/share"]
    seen, out = set(), []
    for d in dirs:
        d = os.path.normpath(d)
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def signature(env):
    """Changes when apps are installed or removed."""
    out = []
    for d in data_dirs(env):
        apps = os.path.join(d, "applications")
        try:
            # everything in /nix/store has the same time, so the real path matters
            out.append((os.path.realpath(apps), os.stat(apps).st_mtime_ns))
        except OSError:
            continue
    return tuple(out)


_ESCAPES = {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\", ";": ";"}


def _unescape(value):
    out, i = [], 0
    while i < len(value):
        if value[i] == "\\" and i + 1 < len(value):
            out.append(_ESCAPES.get(value[i + 1], "\\" + value[i + 1]))
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


def split_list(value):
    items, current, i = [], "", 0
    while i < len(value):
        if value[i] == "\\" and i + 1 < len(value):
            current += value[i:i + 2]
            i += 2
            continue
        if value[i] == ";":
            items.append(current)
            current = ""
        else:
            current += value[i]
        i += 1
    items.append(current)
    return [_unescape(x) for x in items if x]


def parse(text):
    """The [Desktop Entry] group as a dict of raw values."""
    entry, inside = {}, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line == "[Desktop Entry]"
        elif inside and line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            entry[key.rstrip()] = value.lstrip()
    return entry


def locale_names(env):
    value = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    value = value.split(".")[0].split("@")[0]
    if value in ("", "C", "POSIX"):
        return []
    return [value, value.split("_")[0]] if "_" in value else [value]


def _localized(entry, key, locales):
    for loc in locales:
        if f"{key}[{loc}]" in entry:
            return entry[f"{key}[{loc}]"]
    return entry.get(key, "")


def app_from_entry(entry, app_id, path, desktops, locales, which=shutil.which):
    """An App, or None when the entry should not be offered."""
    if entry.get("Type") != "Application":
        return None
    if entry.get("NoDisplay") == "true" or entry.get("Hidden") == "true":
        return None
    only = split_list(entry.get("OnlyShowIn", ""))
    if only and not set(only) & set(desktops):
        return None
    if set(split_list(entry.get("NotShowIn", ""))) & set(desktops):
        return None
    if entry.get("TryExec") and not which(_unescape(entry["TryExec"])):
        return None
    if not entry.get("Exec"):
        return None
    name = _unescape(_localized(entry, "Name", locales))
    if not name:
        return None
    keywords = split_list(_localized(entry, "Keywords", locales))
    # English name and keywords stay searchable on a translated system
    keywords += split_list(entry.get("Keywords", ""))
    english = _unescape(entry.get("Name", ""))
    if english and english != name:
        keywords.append(english)
    program = os.path.basename((entry["Exec"].split() or [""])[0].strip('"'))
    if program not in ("", "env", "sh", "bash", "flatpak", "chromium"):
        keywords.append(program)
    return App(
        id=app_id,
        path=path,
        name=name,
        generic=_unescape(_localized(entry, "GenericName", locales)),
        icon=_unescape(_localized(entry, "Icon", locales)),
        keywords=list(dict.fromkeys(keywords)),
        comment=_unescape(_localized(entry, "Comment", locales)),
        categories=split_list(entry.get("Categories", "")),
    )


def scan(env, which=shutil.which):
    desktops = [d for d in env.get("XDG_CURRENT_DESKTOP", "").split(":") if d]
    locales = locale_names(env)
    seen, apps = set(), []
    for data in data_dirs(env):
        root = os.path.join(data, "applications")
        for folder, subfolders, names in os.walk(root, followlinks=True):
            if os.path.relpath(folder, root).count(os.sep) >= 3:
                subfolders.clear()
            for name in sorted(names):
                if not name.endswith(".desktop"):
                    continue
                path = os.path.join(folder, name)
                app_id = os.path.relpath(path, root).replace(os.sep, "-")
                if app_id in seen:
                    continue
                try:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        entry = parse(f.read(256 * 1024))
                except OSError:
                    continue
                seen.add(app_id)  # a hidden entry still hides the ones below it
                app = app_from_entry(entry, app_id, path, desktops, locales, which)
                if app:
                    apps.append(app)
    return apps
