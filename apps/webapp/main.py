"""heap-webapp: a website in a window of its own, with its own icon. Used for Apple's iCloud apps, for which there
is no open Linux program. All of them share one sign-in (cookies in ~/.local/share/heapos/webapps).

  heap-webapp ID              open the app
  heap-webapp --add ID        put it in the app grid (the Store's "Install")
  heap-webapp --remove ID     take it out again
"""
import json
import os
import sys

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


def desktop_entry(key, app):
    return ("[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=heap-webapp %s\nIcon=%s\n"
            "Categories=Network;\nStartupWMClass=%s\n") % (
        app["name"].lower(), app["comment"], key, os.path.join(HERE, "icons", key + ".svg"), app_id(key))


def add(key):
    path = entry_path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(desktop_entry(key, apps()[key]))


def remove(key):
    try:
        os.remove(entry_path(key))
    except FileNotFoundError:
        pass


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
        frame = Adw.ToolbarView()
        header = Adw.HeaderBar()
        back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Back")
        back.connect("clicked", lambda _b: view.go_back())
        header.pack_start(back)
        frame.add_top_bar(header)
        frame.set_content(view)
        window.set_content(frame)
        for name, keys, work in (("close", "<Control>w", window.close), ("quit", "<Control>q", application.quit),
                                 ("reload", "<Control>r", view.reload)):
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
    if len(argv) == 2 and argv[0] in ("--add", "--remove") and argv[1] in known:
        (add if argv[0] == "--add" else remove)(argv[1])
        return 0
    if len(argv) == 1 and argv[0] in known:
        return show(argv[0], known[argv[0]])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
