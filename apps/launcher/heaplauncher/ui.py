"""The panel itself: the only part of the launcher that needs a display."""
import ctypes
import gc
import os
import shutil
import sys
import threading
import time
import traceback

# gtk4-layer-shell must be loaded before libwayland-client, so before gi (see its
# linking.md). Loading it here, and not with LD_PRELOAD, leaves nothing in the
# environment for the programs started from the panel to inherit.
try:
    ctypes.CDLL(os.environ.get("HEAP_LAYER_SHELL_LIB") or "libgtk4-layer-shell.so",
                mode=ctypes.RTLD_GLOBAL)
except OSError:
    pass  # an ordinary window is used instead

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402
except (ValueError, ImportError):
    LayerShell = None

from . import actions, desktop_entries, files, launch, providers, recent, style, usage  # noqa: E402

APP_ID = "org.heapos.Launcher"
INDEX_MAX_AGE = 600  # seconds
MAIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
KINDS = {"app": "App", "setting": "Setting", "action": "Action", "file": "File",
         "folder": "Folder", "calc": "Calculator", "url": "Web", "web": "Web"}


def home_folder():
    return os.environ.get("HOME") or os.path.expanduser("~")


class Launcher(Adw.Application):
    def __init__(self, show_at_start):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.show_at_start = show_at_start
        self.first_activation = True
        self.home = home_folder()
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(self.home, ".cache")
        state = os.environ.get("XDG_STATE_HOME") or os.path.join(self.home, ".local/state")
        self.index_path = os.path.join(cache, "heap-launcher", "files.json")
        self.usage = usage.Usage(os.path.join(state, "heap-launcher", "usage.json"))
        self.engine = providers.Engine(self.home, self.usage)
        self.results = []
        self.confirming = None
        self.had_focus = False
        self.loading = False
        self.indexing = False
        self.app_signature = None
        self.index_stamp = None
        self.last_refresh = 0.0
        self.tree = {}
        self.theme = None
        self.window = None
        # "heap-launcher" calls these over D-Bus
        for name, callback in (("toggle", self.toggle), ("show", self.show_panel),
                               ("hide", self.hide_panel)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _param, run=callback: run())
            self.add_action(action)

    # start ------------------------------------------------------------------

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()  # stay resident while the panel is hidden
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.build_window()
        self.apply_theme()
        self.refresh()
        GLib.timeout_add_seconds(15 if os.path.exists(self.index_path) else 2, self.maybe_index)

    def do_activate(self):
        first, self.first_activation = self.first_activation, False
        if first and not self.show_at_start:
            return
        self.show_panel()

    def build_window(self):
        window = Gtk.ApplicationWindow(application=self, title="Search")
        window.add_css_class("heap-launcher")
        window.set_decorated(False)
        if LayerShell is not None and LayerShell.is_supported():
            # covers the whole screen, so a click beside the panel can close it
            LayerShell.init_for_window(window)
            LayerShell.set_namespace(window, "heap-launcher")
            LayerShell.set_layer(window, LayerShell.Layer.OVERLAY)
            for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM,
                         LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
                LayerShell.set_anchor(window, edge, True)
            LayerShell.set_exclusive_zone(window, -1)
            LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.EXCLUSIVE)
        else:
            print("heap-launcher: layer shell is not available, using a normal window",
                  file=sys.stderr)
            window.set_default_size(720, 640)
        window.connect("close-request", self.on_close_request)
        window.connect("notify::is-active", self.on_focus_changed)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        window.add_controller(keys)

        click = Gtk.GestureClick()
        click.set_button(0)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self.on_click)
        window.add_controller(click)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        panel.add_css_class("cl-panel")
        panel.set_halign(Gtk.Align.CENTER)
        panel.set_valign(Gtk.Align.START)
        panel.set_margin_top(96)
        panel.set_size_request(640, -1)

        search = Gtk.Box(spacing=8)
        search.add_css_class("cl-search")
        glass = Gtk.Image.new_from_icon_name("system-search-symbolic")
        glass.set_pixel_size(20)
        entry = Gtk.Entry()
        entry.set_has_frame(False)
        entry.set_hexpand(True)
        entry.set_placeholder_text("Search apps, files and settings, or type a sum")
        entry.add_css_class("cl-entry")
        entry.connect("changed", self.on_typed)
        search.append(glass)
        search.append(entry)

        listbox = Gtk.ListBox()
        listbox.add_css_class("cl-list")
        listbox.set_selection_mode(Gtk.SelectionMode.BROWSE)
        listbox.connect("row-activated", lambda _box, row: self.choose(row.get_index()))

        status = Gtk.Label(xalign=0)
        status.set_visible(False)  # only ever shows a problem
        status.add_css_class("cl-status")
        status.set_ellipsize(Pango.EllipsizeMode.END)
        status.set_max_width_chars(70)

        panel.append(search)
        panel.append(listbox)
        panel.append(status)
        window.set_child(panel)
        self.window, self.panel, self.entry = window, panel, entry
        self.listbox, self.status = listbox, status

    def apply_theme(self):
        theme = style.load_theme(self.home)
        if theme == self.theme:
            return
        self.theme = theme
        self.css.load_from_string(style.css(theme))
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_LIGHT if theme["mode"] == "light" else Adw.ColorScheme.FORCE_DARK)

    # showing and hiding -----------------------------------------------------

    def toggle(self):
        if self.window.get_visible():
            self.hide_panel()
        else:
            self.show_panel()

    def show_panel(self):
        if self.window.get_visible():
            self.window.present()
            return
        self.apply_theme()
        self.confirming = None
        self.had_focus = False
        if self.entry.get_text():
            self.entry.set_text("")  # searches again by itself
        else:
            self.update_results()
        self.window.set_visible(True)
        self.window.present()
        self.entry.grab_focus_without_selecting()
        # the chores wait until the panel is up; and not at all when it was looked at a moment ago
        if time.monotonic() - self.last_refresh > 10:
            GLib.timeout_add(350, self.after_show)

    def after_show(self):
        if self.window.get_visible():
            self.last_refresh = time.monotonic()
            self.refresh()
            self.maybe_index()
        return False

    def hide_panel(self):
        self.had_focus = False
        self.confirming = None
        self.window.set_visible(False)
        GLib.timeout_add_seconds(2, self.give_back_memory)

    def give_back_memory(self):
        """While hidden the panel needs very little: hand back what Python and the C library kept."""
        if not self.window.get_visible():
            gc.collect()
            try:
                ctypes.CDLL("libc.so.6").malloc_trim(0)
            except (OSError, AttributeError):
                pass
        return False

    def on_close_request(self, _window):
        self.hide_panel()
        return True  # keep the window for next time

    def on_focus_changed(self, *_args):
        if self.window.is_active():
            self.had_focus = True
        elif self.had_focus and self.window.get_visible():
            self.hide_panel()

    def on_click(self, _gesture, _presses, x, y):
        found, box = self.panel.compute_bounds(self.window)
        if not found:
            return
        inside = (box.get_x() <= x <= box.get_x() + box.get_width()
                  and box.get_y() <= y <= box.get_y() + box.get_height())
        if not inside:
            self.hide_panel()

    # keys and results -------------------------------------------------------

    def on_key(self, _controller, keyval, _keycode, state):
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_Escape:
            self.hide_panel()
        elif keyval in (Gdk.KEY_Down, Gdk.KEY_Tab) or (ctrl and keyval in (Gdk.KEY_n, Gdk.KEY_j)):
            self.move(1)
        elif keyval in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab) or (ctrl and keyval in (Gdk.KEY_p, Gdk.KEY_k)):
            self.move(-1)
        elif keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            row = self.listbox.get_selected_row()
            if row is not None:
                self.choose(row.get_index(), reveal=ctrl)
        else:
            return False  # ordinary typing goes to the text box
        return True

    def move(self, step):
        if not self.results:
            return
        row = self.listbox.get_selected_row()
        index = row.get_index() if row is not None else 0
        target = (index + step) % len(self.results)
        if self.confirming is not None:
            self.confirming = None
            self.fill_list(target)
        else:
            self.listbox.select_row(self.listbox.get_row_at_index(target))

    def on_typed(self, _entry):
        self.confirming = None
        self.update_results()

    def update_results(self, keep=None):
        self.results = self.engine.search(self.entry.get_text())
        selected = next((i for i, r in enumerate(self.results) if r.key == keep), 0)
        self.fill_list(selected)

    def fill_list(self, selected):
        self.listbox.remove_all()
        for result in self.results:
            self.listbox.append(self.make_row(result))
        row = self.listbox.get_row_at_index(selected)
        if row is not None:
            self.listbox.select_row(row)
        self.listbox.set_visible(bool(self.results))
        self.clear_problem()

    def make_icon(self, result):
        image = Gtk.Image()
        size = 32
        if result.kind == "folder":
            image.set_from_gicon(Gio.ThemedIcon.new_from_names(["folder", "folder-symbolic"]))
        elif result.kind == "file":
            content_type, _uncertain = Gio.content_type_guess(result.data["path"], None)
            image.set_from_gicon(Gio.content_type_get_icon(content_type))
        elif result.icon.startswith("/"):
            image.set_from_file(result.icon)
        else:
            name = result.icon
            if name.endswith((".png", ".svg", ".xpm")):
                name = name.rsplit(".", 1)[0]
            if name.endswith("-symbolic"):
                size = 22
                image.set_margin_start(5)
                image.set_margin_end(5)
            # not a list of fallbacks: GTK would take the generic one from the system theme
            # before looking for the app's own icon in hicolor
            theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            image.set_from_icon_name(
                name if name and theme.has_icon(name) else "application-x-executable")
        image.set_pixel_size(size)
        return image

    def make_label(self, text, small=False):
        label = Gtk.Label(label=text, xalign=0)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(48)
        if small:
            label.add_css_class("cl-small")
        return label

    def make_row(self, result):
        subtitle = result.subtitle
        if self.confirming == result.key:
            subtitle = result.data.get("confirm", subtitle)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        text.set_hexpand(True)
        text.set_valign(Gtk.Align.CENTER)
        text.append(self.make_label(result.title.lower() if result.kind == "app" else result.title))
        text.append(self.make_label(subtitle, small=True))
        kind = Gtk.Label(label=KINDS.get(result.kind, ""))
        kind.add_css_class("cl-small")
        box = Gtk.Box(spacing=12)
        box.append(self.make_icon(result))
        box.append(text)
        box.append(kind)
        row = Gtk.ListBoxRow()
        row.set_child(box)
        row.set_focus_on_click(False)  # typing stays in the text box
        return row

    def clear_problem(self):
        self.status.set_visible(False)

    def show_problem(self, message):
        self.status.add_css_class("cl-error")
        self.status.set_text(message)
        self.status.set_visible(True)

    # carrying out a choice --------------------------------------------------

    def default_app(self, kind, value):
        """The desktop entry that opens this address or file, or None."""
        if kind == "url":
            info = Gio.AppInfo.get_default_for_uri_scheme(value.split(":", 1)[0].lower())
        else:
            content_type, uncertain = Gio.content_type_guess(value, None)
            if uncertain and os.path.isfile(value):
                try:
                    with open(value, "rb") as f:
                        content_type, _uncertain = Gio.content_type_guess(value, f.read(4096))
                except OSError:
                    pass
            info = Gio.AppInfo.get_default_for_type(content_type, False)
        return info.get_id() if info is not None else None

    def choose(self, index, reveal=False):
        if not 0 <= index < len(self.results):
            return
        result = self.results[index]
        if result.data.get("confirm") and self.confirming != result.key:
            self.confirming = result.key
            self.fill_list(index)
            self.entry.grab_focus_without_selecting()
            return
        if result.kind in ("file", "folder") and not os.path.exists(result.data["path"]):
            self.show_problem("That file is no longer there.")
            return
        try:
            argv, is_copy = launch.command_for(result, self.default_app, reveal=reveal)
        except launch.LaunchError as error:
            self.show_problem(str(error))
            return
        if result.kind not in ("calc", "url", "web"):
            self.usage.record(result.key)
        self.hide_panel()
        delay = result.data.get("delay_ms", 0)
        if delay:  # let the panel leave the screen before a screenshot
            GLib.timeout_add(delay, self.start_program, argv, result.title, is_copy)
        else:
            self.start_program(argv, result.title, is_copy)

    def start_program(self, argv, title, is_copy):
        quiet = Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE
        try:
            # wl-copy stays behind to serve the clipboard, so its output is not read
            process = Gio.Subprocess.new(
                argv, quiet if is_copy else Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as error:
            self.notify_problem(title, error.message)
            return False
        if is_copy:
            process.wait_async(None, self.on_copied)
        else:
            process.communicate_utf8_async(None, None, self.on_started, title)
        return False  # a timeout must not repeat

    def on_copied(self, process, result):
        process.wait_finish(result)
        if not process.get_successful():
            self.notify_problem("Copy", "The answer could not be copied.")

    def on_started(self, process, result, title):
        try:
            _ok, _out, errors = process.communicate_utf8_finish(result)
        except GLib.Error as error:
            print(f"heap-launcher: {error.message}", file=sys.stderr)
            return
        if process.get_successful():
            return
        lines = [line.strip() for line in (errors or "").splitlines() if line.strip()]
        self.notify_problem(title, lines[-1][:300] if lines else "The program reported a problem.")

    def notify_problem(self, title, message):
        print(f"heap-launcher: {title}: {message}", file=sys.stderr)
        try:
            process = Gio.Subprocess.new(
                ["notify-send", "--app-name=HeapOS search", "--",
                 f"{title}: that did not work", message], Gio.SubprocessFlags.NONE)
            process.wait_async(None, None)
        except GLib.Error as error:
            print(f"heap-launcher: {error.message}", file=sys.stderr)

    # reading apps, documents and files --------------------------------------

    def refresh(self):
        if self.loading:
            return
        self.loading = True
        threading.Thread(target=self.load_sources, daemon=True).start()

    def load_sources(self):
        """Runs in the background: no GTK in here."""
        update = {}
        try:
            signature = desktop_entries.signature(os.environ)
            if signature != self.app_signature:
                update["apps"] = desktop_entries.scan(os.environ)
                update["actions"] = actions.available()
                update["signature"] = signature
                update["meaning"] = providers.Engine.build_meaning(update["apps"], update["actions"])
            update["recent"] = recent.load(recent.default_path(os.environ))
            try:
                stamp = os.stat(self.index_path).st_mtime_ns
            except OSError:
                stamp = None
            if stamp is not None and stamp != self.index_stamp:
                self.tree = files.load_tree(self.index_path, self.home)
                update["index"] = files.FileIndex(self.home, files.entries(self.tree))
                update["stamp"] = stamp
            update["extra"] = files.FileIndex(self.home, files.fresh(self.home, self.tree))
        except Exception:  # a broken file must not stop the search panel
            traceback.print_exc()
        GLib.idle_add(self.on_loaded, update)

    def on_loaded(self, update):
        self.loading = False
        if "apps" in update:
            if self.app_signature is not None:
                # new apps bring new icons; /nix/store dates never change, so ask again
                theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
                theme.set_search_path(theme.get_search_path())
            self.app_signature = update["signature"]
            self.engine.apps = update["apps"]
            self.engine.actions = update["actions"]
            self.engine.meaning = update["meaning"]
        if "recent" in update:
            self.engine.recent = update["recent"]
        if "index" in update:
            self.engine.index = update["index"]
            self.index_stamp = update["stamp"]
        if "extra" in update:
            self.engine.extra = update["extra"]
        # do not redraw under a pending "press Enter again"
        if self.window.get_visible() and self.confirming is None:
            row = self.listbox.get_selected_row()
            keep = None
            if row is not None and row.get_index() > 0:
                keep = self.results[row.get_index()].key
            self.update_results(keep)
        return False

    def maybe_index(self):
        """Rebuild the file list in a low priority process when it is old."""
        if self.indexing:
            return False
        try:
            age = time.time() - os.stat(self.index_path).st_mtime
        except OSError:
            age = None
        if age is not None and 0 <= age < INDEX_MAX_AGE:
            return False
        argv = [sys.executable, MAIN, "--index", self.home, self.index_path]
        for wrapper in (["nice", "-n", "19"], ["ionice", "-c", "3"]):
            if shutil.which(wrapper[0]):
                argv = wrapper + argv
        try:
            process = Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE)
        except GLib.Error as error:
            print(f"heap-launcher: cannot read the files: {error.message}", file=sys.stderr)
            return False
        self.indexing = True
        process.wait_async(None, self.on_indexed)
        return False

    def on_indexed(self, process, result):
        process.wait_finish(result)
        self.indexing = False
        if not process.get_successful():
            print("heap-launcher: reading the file list failed", file=sys.stderr)
            if self.window.get_visible():
                self.show_problem("Your files could not be read, so they may be missing here.")
            return
        self.refresh()


def run(show):
    os.chdir(home_folder())  # programs started from the panel begin here
    GLib.set_prgname("heap-launcher")
    app = Launcher(show)
    try:
        app.register(None)
    except GLib.Error as error:
        print(f"heap-launcher: {error.message}", file=sys.stderr)
        return 1
    if app.get_is_remote():  # already running
        if show:
            app.activate_action("show", None)
            app.get_dbus_connection().flush_sync(None)
        return 0
    return app.run([sys.argv[0]])
