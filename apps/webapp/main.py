"""heap-webapp: a website in a window of its own, with its own icon. Used for Apple's iCloud apps, for which there
is no open Linux program. All of them share one sign-in (cookies in ~/.local/share/heapos/webapps).
Apps marked "firefox" in apps.json run in a Firefox profile of their own instead: Apple Music needs its
copy protection, which only a full browser has.

  heap-webapp ID              open the app
  heap-webapp --add ID        put it in the app grid (the Store's "Install")
  heap-webapp --remove ID     take it out again
  heap-webapp --refresh       rewrite the entries already added (names and icons of this version)
"""
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
# pages that stay inside the window; anything else opens in the web browser
INSIDE = ("apple.com", "icloud.com", "apple-cloudkit.com", "cdn-apple.com")


def apps():
    with open(os.path.join(HERE, "apps.json"), encoding="utf-8") as handle:
        return json.load(handle)


def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def app_id(key):
    return "org.heapos.Web." + key.replace("-", "_")


def entry_path(key):
    return os.path.join(data_home(), "applications", app_id(key) + ".desktop")


def icon_path(key):
    return os.path.join(data_home(), "icons/hicolor/512x512/apps", app_id(key) + ".png")


def fetch_icon(key, app):
    """The maker's own icon, from their app store: fetched once, not shipped with HeapOS (it is theirs)."""
    url, target = app.get("icon_url", ""), icon_path(key)
    if os.path.exists(target) or not url.startswith("https://is1-ssl.mzstatic.com/"):
        return
    try:
        with urllib.request.urlopen(url, timeout=10) as reply:
            data = reply.read(4 * 1024 * 1024)
    except (OSError, ValueError):
        return  # offline: tried again the next time
    if not data.startswith(b"\x89PNG"):
        return
    os.makedirs(os.path.dirname(target), exist_ok=True)
    square = target + ".new"
    with open(square, "wb") as handle:
        handle.write(data)
    if shutil.which("magick"):  # rounded corners and a margin, like the icons around it
        subprocess.run(["magick", square, "-resize", "448x448", "-alpha", "set", "(", "-size", "448x448", "xc:none",
                        "-fill", "white", "-draw", "roundrectangle 0,0,447,447,100,100", ")", "-compose", "DstIn",
                        "-composite", "-compose", "over", "-background", "none", "-gravity", "center", "-extent", "512x512",
                        "PNG32:" + target], check=False)
    if os.path.exists(target):
        os.remove(square)
    else:
        os.replace(square, target)


def icon(key):
    """The maker's icon if it was fetched, else the drawing that comes with this program."""
    if os.path.exists(icon_path(key)):
        return app_id(key)
    drawn = os.path.join(HERE, "icons", key + ".svg")
    return drawn if os.path.exists(drawn) else "applications-internet"


def desktop_entry(key, app):
    return ("[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=heap-webapp %s\nIcon=%s\n"
            "Categories=Network;\nStartupWMClass=%s\n") % (
        app["name"].lower(), app["comment"], key, icon(key), app_id(key))


def add(key):
    fetch_icon(key, apps()[key])
    path = entry_path(key)
    entry = desktop_entry(key, apps()[key])
    try:
        with open(path, encoding="utf-8") as handle:
            if handle.read() == entry:
                return  # an untouched file keeps the app grid from starting over
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(entry)


def remove(key):
    try:
        os.remove(entry_path(key))
    except FileNotFoundError:
        pass


def refresh():
    for key, app in apps().items():
        fetch_icon(key, app)  # all of them, so the Store can show them before an app is added
        if os.path.exists(entry_path(key)):
            add(key)


CHROME = """/* Managed by HeapOS. Delete this line to keep your own edits. */
#TabsToolbar, #nav-bar, #PersonalToolbar, #sidebar-main { visibility: collapse !important; }
"""


def progress_helper(key, profile):
    """Apple Music never says how far into a song it is. An add-on of our own does, so the dock can show it.
    It is not signed by Mozilla, so it takes switching the signature check off in this one profile: only for
    someone who asked, with the file ~/.config/heap/apple-music-progress."""
    if key != "apple-music":
        return {}
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    target = os.path.join(profile, "extensions", "music-progress@heapos.org.xpi")
    if not os.path.exists(os.path.join(config, "heap", "apple-music-progress")):
        if os.path.exists(target):
            os.remove(target)
        return {"xpinstall.signatures.required": True}
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music-progress")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with zipfile.ZipFile(target, "w") as archive:
        for name in ("manifest.json", "progress.js", "rest.js"):
            with open(os.path.join(source, name), "rb") as handle:  # a fixed date: the same add-on every start
                archive.writestr(zipfile.ZipInfo(name), handle.read())
    return {"xpinstall.signatures.required": False, "extensions.autoDisableScopes": 0,
            "extensions.startupScanScopes": 1}


# Apple Music shows no advertising to block, and these two alone held 650 MB there (measured). Off in its own
# profile only; Bitwarden stays, for signing in.
NOT_FOR_MUSIC = ("uBlock0@raymondhill.net", "sponsorBlocker@ajay.app")
LEAN = {"dom.ipc.processPrelaunch.enabled": False, "browser.ml.enable": False,
        "browser.sessionhistory.max_total_viewers": 0, "browser.cache.memory.capacity": 32768}


def quiet_addons(profile):
    """Switch those add-ons off, as about:addons would, while Firefox is not using the profile."""
    if running(profile):
        return
    path = os.path.join(profile, "extensions.json")
    try:
        with open(path, encoding="utf-8") as handle:
            found = json.load(handle)
        on = [a for a in found["addons"] if a.get("id") in NOT_FOR_MUSIC and not a.get("userDisabled")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return  # not there yet on the very first start, or a shape we do not know: leave it
    if not on:
        return
    for addon in on:
        addon["userDisabled"], addon["active"] = True, False
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(found, handle)
    cached = os.path.join(profile, "addonStartup.json.lz4")  # Firefox reads this first, and rebuilds it
    if os.path.exists(cached):
        os.remove(cached)


def firefox_profile(key, app):
    """A profile that shows one page and no browser around it."""
    profile = os.path.join(data_home(), "heapos", key)
    os.makedirs(os.path.join(profile, "chrome"), exist_ok=True)
    prefs = {"toolkit.legacyUserProfileCustomizations.stylesheets": True, "browser.startup.page": 1,
             "browser.startup.homepage": app["url"], "browser.startup.homepage_override.mstone": "ignore",
             "startup.homepage_welcome_url": "", "browser.aboutwelcome.enabled": False,
             "browser.shell.checkDefaultBrowser": False, "datareporting.policy.dataSubmissionEnabled": False,
             "sidebar.revamp": False, "media.eme.enabled": True}
    prefs.update(progress_helper(key, profile))
    if key == "apple-music":
        prefs.update(LEAN)
        quiet_addons(profile)
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as handle:
        handle.writelines("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items())
    css = os.path.join(profile, "chrome", "userChrome.css")
    if not os.path.exists(css):
        with open(css, "w", encoding="utf-8") as handle:
            handle.write(CHROME)
    return profile


def running(profile):
    """Firefox leaves a link "address:+pid" in a profile that is in use."""
    try:
        os.kill(int(os.readlink(os.path.join(profile, "lock")).rsplit("+", 1)[1]), 0)
        return True
    except (OSError, ValueError, IndexError):
        return False


def show_in_firefox(key, app):
    browser = shutil.which("firefox-devedition") or shutil.which("firefox")
    if not browser:
        subprocess.run(["notify-send", app["name"], "Install Firefox from the Store to open this app."], check=False)
        return 1
    profile = firefox_profile(key, app)
    if running(profile):  # a second start would only complain: bring the window forward
        if shutil.which("hyprctl"):
            command = ["hyprctl", "dispatch", 'hl.dsp.focus({ window = "class:%s" })' % app_id(key)]
        else:
            command = ["wlrctl", "toplevel", "focus", "app_id:" + app_id(key)]
        return subprocess.run(command, stdout=subprocess.DEVNULL, check=False).returncode
    os.execv(browser, [browser, "--no-remote", "--profile", profile, "--name", app_id(key), "--class", app_id(key),
                       app["url"]])


def stays_inside(uri):
    from urllib.parse import urlsplit
    parts = urlsplit(uri)
    if parts.scheme in ("about", "blob", "data"):
        return True
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host == d or host.endswith("." + d) for d in INSIDE)


def show(key, app):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Adw, Gio, GLib, Gtk, WebKit

    base = os.path.join(data_home(), "heapos", "webapps")
    cache = os.path.join(GLib.get_user_cache_dir(), "heapos", "webapps")
    os.makedirs(base, exist_ok=True)

    def activate(application):
        if application.get_active_window():
            application.get_active_window().present()
            return
        session = WebKit.NetworkSession.new(base, cache)
        session.get_cookie_manager().set_persistent_storage(
            os.path.join(base, "cookies.sqlite"), WebKit.CookiePersistentStorage.SQLITE)
        view = WebKit.WebView(network_session=session, vexpand=True)

        def decide(_view, decision, kind):
            if kind == WebKit.PolicyDecisionType.RESPONSE:
                if decision.is_mime_type_supported():
                    return False
                decision.download()
                return True
            action = decision.get_navigation_action()
            uri = action.get_request().get_uri()
            if action.is_user_gesture() and not stays_inside(uri) and uri.startswith(("http://", "https://", "mailto:")):
                Gio.AppInfo.launch_default_for_uri(uri, None)
                decision.ignore()
                return True
            if kind == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
                view.load_uri(uri)
                decision.ignore()
                return True
            return False

        def download(_session, item):
            def destination(item, name):
                folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or os.path.expanduser("~")
                stem, ext = os.path.splitext(os.path.basename(name) or "download")
                target, n = os.path.join(folder, stem + ext), 1
                while os.path.exists(target):
                    n += 1
                    target = os.path.join(folder, "%s %d%s" % (stem, n, ext))
                item.set_destination(target)
                return True
            item.connect("decide-destination", destination)

        view.connect("decide-policy", decide)
        session.connect("download-started", download)
        window = Adw.ApplicationWindow(application=application, title=app["name"], default_width=1100,
                                       default_height=750)
        window.set_content(view)  # the page alone: no title bar (Alt+Left goes back)
        for name, keys, work in (("close", "<Control>w", window.close), ("quit", "<Control>q", application.quit),
                                 ("reload", "<Control>r", view.reload),
                                 ("back", "<Alt>Left", view.go_back)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, w=work: w())
            application.add_action(action)
            application.set_accels_for_action("app." + name, [keys])
        view.load_uri(app["url"])
        window.present()

    GLib.set_prgname(app_id(key))
    application = Adw.Application(application_id=app_id(key))
    application.connect("activate", activate)
    return application.run([])


def main(argv):
    known = apps()
    if argv == ["--refresh"]:
        refresh()
        return 0
    if len(argv) == 2 and argv[0] in ("--add", "--remove") and argv[1] in known:
        (add if argv[0] == "--add" else remove)(argv[1])
        return 0
    if len(argv) == 1 and argv[0] in known:
        app = known[argv[0]]
        return (show_in_firefox if app.get("firefox") else show)(argv[0], app)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
