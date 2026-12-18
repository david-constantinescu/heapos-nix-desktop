"""heap-theme: one set of colours for the whole desktop.

    heap-theme apply [--startup]
    heap-theme set accent '#RRGGBB'
    heap-theme set mode dark|light
    heap-theme set wallpaper PATH|default|none|'#RRGGBB'
    heap-theme set rotate never|daily|weekly|monthly
    heap-theme set natural_touchpad|natural_mouse on|off
    heap-theme get [accent|mode|wallpaper]
"""
import contextlib
import fcntl
import json
import os
import sys

import live
import themelib

USAGE = __doc__.split("\n", 2)[2]


def homes(env):
    home = env.get("HOME") or os.path.expanduser("~")
    return (env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"),
            env.get("XDG_CACHE_HOME") or os.path.join(home, ".cache"))


@contextlib.contextmanager
def locked(cache_home):
    """One change at a time, so two quick clicks cannot mix their files."""
    folder = os.path.join(cache_home, "heap")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "theme.lock"), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def say(kind, messages):
    for message in messages:
        print("%s: %s" % (kind, message), file=sys.stderr)


def apply(theme, env, desktop, startup=False):
    """Write every file, then update the running desktop. Returns an exit status."""
    config_home, cache_home = homes(env)
    changed, notes, errors = themelib.write_all(theme, config_home)
    try:
        if themelib.ensure_display_layout(config_home):
            changed.add("hyprland")
    except OSError as error:
        errors.append("Screen layouts will not be remembered: %s" % (error.strerror or error))
    warnings = live.apply_gsettings(theme, desktop)

    args, problems = live.resolve_wallpaper(theme, config_home, env.get("HEAP_WALLPAPER_DIR"))
    warnings += problems + live.show_wallpaper(args, desktop)

    if startup and desktop.wayland:
        # the bar and notifications start at the same moment as we do: give them time to
        # settle, repair anything they overwrote with their defaults, then ask them to reload
        desktop.sleep(2.5)
        again, _, _ = themelib.write_all(theme, config_home)
        changed |= again

    warnings += live.reload_surfaces(theme, changed, desktop)
    say("note", notes)
    say("warning", warnings + errors)
    return 1 if errors else 0


def main(argv, env=None, desktop=None):
    env = os.environ if env is None else env
    desktop = desktop or live.Desktop(env)
    config_home, cache_home = homes(env)
    user_file = os.path.join(config_home, "heap", "theme.json")
    system_file = env.get("HEAP_SYSTEM_THEME") or themelib.SYSTEM_THEME

    command, rest = (argv[0], argv[1:]) if argv else ("help", [])
    try:
        if command == "get" and len(rest) <= 1:
            theme, warnings = themelib.load_theme(user_file, system_file)
            say("warning", warnings)
            if not rest:
                print(json.dumps(theme))
            elif rest[0] in theme:
                print(theme[rest[0]] if theme[rest[0]] is not None else "default")
            else:
                raise themelib.ThemeError("Unknown theme setting: %s" % rest[0])
            return 0
        if command == "apply" and rest in ([], ["--startup"]):
            with locked(cache_home):
                theme, warnings = themelib.load_theme(user_file, system_file)
                say("warning", warnings)
                return apply(theme, env, desktop, startup=bool(rest))
        if command == "set" and len(rest) == 2:
            key, value = rest
            value = themelib.normalize(key, value)
            with locked(cache_home):
                theme, warnings = themelib.load_theme(user_file, system_file)
                say("warning", warnings)
                if key == "wallpaper" and value and os.path.isabs(value):
                    value = live.keep_picture(value, config_home)
                theme[key] = value
                themelib.save_theme(user_file, theme)
                return apply(theme, env, desktop)
    except themelib.ThemeError as error:
        print(error, file=sys.stderr)
        return 2
    except OSError as error:
        print("Could not change the theme: %s: %s" % (error.filename or "file", error.strerror or error),
              file=sys.stderr)
        return 1
    print(USAGE, file=sys.stderr)
    return 0 if command in ("help", "--help", "-h") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
