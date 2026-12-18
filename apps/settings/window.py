"""The Settings window and what every page shares: running commands, messages, the theme."""
import json
import os
import subprocess
import threading

from gi.repository import Adw, Gdk, GLib, Gtk, Pango

import options
import pages
import settingslib
from window_tools import last_line, run_command

CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "heap")


class SettingsWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="settings", default_width=980, default_height=700)
        self.job = None
        self.theme = None
        self._theme_queue = []
        self._theme_running = False
        self._css = Gtk.CssProvider()
        self._swatch_css = Gtk.CssProvider()
        self._swatch_css.load_from_string(
            ".swatch { min-width: 34px; min-height: 34px; padding: 0; border-radius: 999px; }\n"
            + "".join(".swatch-%s, .swatch-%s:hover { background: %s; color: #101312; }\n"
                      % (color[1:], color[1:], color) for _, color in settingslib.ACCENTS)
            + ".swatch:hover { opacity: 0.85; }\n")
        display = Gdk.Display.get_default()
        # above the user's gtk.css, which holds the accent that was current when we started
        for provider in (self._css, self._swatch_css):
            Gtk.StyleContext.add_provider_for_display(display, provider,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

        self.pages = {name: pages.PAGE_TYPES[name](self) for name, _, _ in settingslib.PAGES}
        self._build()
        self.connect("close-request", self._on_close)
        # Ctrl+W closes the window, as in every Mac app
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Control>w"),
                                           Gtk.CallbackAction.new(lambda *_: (self.close(), True)[1])))
        self.add_controller(keys)
        self.theme_command([])

    # ------------------------------------------------------------ layout

    def _build(self):
        self.sidebar = Gtk.ListBox()
        self.sidebar.add_css_class("navigation-sidebar")
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        for name, title, icon in settingslib.PAGES:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6, margin_end=6)
            box.append(Gtk.Image.new_from_icon_name(icon))
            box.append(Gtk.Label(label=title, xalign=0))
            row.set_child(box)
            row.page_name = name
            self.sidebar.append(row)
            self.stack.add_named(self.pages[name].widget, name)
        self.sidebar.connect("row-selected", self._on_row)

        side_view = Adw.ToolbarView()
        side_view.add_top_bar(Adw.HeaderBar())
        side_view.set_content(Gtk.ScrolledWindow(child=self.sidebar, hscrollbar_policy=Gtk.PolicyType.NEVER))

        self.toasts = Adw.ToastOverlay(child=self.stack)
        content_view = Adw.ToolbarView()
        content_view.add_top_bar(Adw.HeaderBar())
        content_view.set_content(self.toasts)
        content_view.add_bottom_bar(self._build_progress())

        self.content_page = Adw.NavigationPage(title="Appearance", child=content_view)
        split = Adw.NavigationSplitView()
        split.set_min_sidebar_width(220)
        split.set_max_sidebar_width(260)
        split.set_sidebar(Adw.NavigationPage(title="settings", child=side_view))
        split.set_content(self.content_page)
        self.set_content(split)

    def _build_progress(self):
        self.progress = Gtk.Revealer()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                      margin_top=10, margin_bottom=10, margin_start=14, margin_end=14)
        top = Gtk.Box(spacing=12)
        spinner = Adw.Spinner()
        spinner.set_size_request(20, 20)
        top.append(spinner)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        self.progress_title = Gtk.Label(xalign=0)
        self.progress_title.add_css_class("heading")
        self.progress_line = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.progress_line.add_css_class("dim-label")
        texts.append(self.progress_title)
        texts.append(self.progress_line)
        top.append(texts)
        details = Gtk.ToggleButton(label="Show details", valign=Gtk.Align.CENTER)
        top.append(details)
        box.append(top)
        self.log_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.log_scroll = Gtk.ScrolledWindow(child=self.log_view, min_content_height=180, visible=False)
        self.log_scroll.add_css_class("card")
        box.append(self.log_scroll)
        details.connect("toggled", lambda button: self.log_scroll.set_visible(button.get_active()))
        self.progress.set_child(box)
        return self.progress

    def _on_row(self, _list, row):
        if row is None:
            return
        name = row.page_name
        self.stack.set_visible_child_name(name)
        self.content_page.set_title(dict((p[0], p[1]) for p in settingslib.PAGES)[name])
        self.pages[name].refresh()

    def open_page(self, wanted):
        name = settingslib.resolve_page(wanted)
        if wanted and name is None:
            self.toast("There is no page called %s" % wanted)
        if name is None:
            if self.sidebar.get_selected_row() is not None:
                return
            name = "appearance"
        index = [page[0] for page in settingslib.PAGES].index(name)
        row = self.sidebar.get_row_at_index(index)
        if self.sidebar.get_selected_row() is row:
            self.pages[name].refresh()
        else:
            self.sidebar.select_row(row)

    # ------------------------------------------------------------ messages

    def toast(self, message):
        toast = Adw.Toast()
        toast.set_use_markup(False)
        toast.set_title(message)
        toast.set_timeout(6)
        self.toasts.add_toast(toast)

    def alert(self, heading, body):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("close", "Close")
        dialog.present(self)

    def confirm(self, heading, body, action, then, destructive=False):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("go", action)
        dialog.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE if destructive
                                       else Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, response: then() if response == "go" else None)
        dialog.present(self)

    # ------------------------------------------------------------ commands

    def background(self, work, done):
        """Run work() off the main thread, then done(its result) on it."""
        def target():
            try:
                result = work()
            except Exception as error:  # a page must never die silently
                GLib.idle_add(self._failed, str(error))
                return
            GLib.idle_add(self._deliver, done, result)

        threading.Thread(target=target, daemon=True).start()

    def _failed(self, message):
        self.toast("Something went wrong: %s" % message)
        return False

    def _deliver(self, done, result):
        done(result)
        return False

    def command(self, argv, done=None, failure=None, timeout=20):
        """Run a command; on failure show `failure` (or nothing if None), then done(ok, out, err)."""
        def finished(result):
            status, out, err = result
            if status != 0 and failure:
                self.toast("%s: %s" % (failure, last_line(err or out)))
            if done:
                done(status == 0, out, err)

        self.background(lambda: run_command(argv, timeout=timeout), finished)

    def launch(self, argv, name):
        """Open another program and say so if it cannot start."""
        log_path = os.path.join(CACHE_DIR, "settings-launch.log")
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(log_path, "wb") as log:
                process = subprocess.Popen(argv, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                           start_new_session=True)
        except FileNotFoundError:
            self.toast("%s is not installed" % name)
            return
        except OSError as error:
            self.toast("%s could not be opened: %s" % (name, error.strerror or error))
            return

        def check():
            if process.poll() not in (None, 0):
                try:
                    with open(log_path, errors="replace") as handle:
                        reason = last_line(handle.read(), "it closed straight away")
                except OSError:
                    reason = "it closed straight away"
                self.toast("%s could not be opened: %s" % (name, reason))
            return False

        GLib.timeout_add(2000, check)

    # ------------------------------------------------------------ system changes

    @property
    def busy(self):
        return self.job is not None

    def change_system(self, arguments, title, success, done=None):
        """Run `pkexec heap-helper ...` with live progress. done(ok) is always called."""
        if self.busy:
            self.toast("Please wait until the current change has finished")
            if done:
                done(False)
            return
        pkexec = "/run/wrappers/bin/pkexec"
        if not os.path.exists(pkexec):
            pkexec = "pkexec"
        # output goes to a file, so the change carries on even if this window goes away
        log_path = os.path.join(CACHE_DIR, "settings-change.log")
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(log_path, "wb") as log:
                process = subprocess.Popen([pkexec, "heap-helper"] + arguments, stdin=subprocess.DEVNULL,
                                           stdout=log, stderr=subprocess.STDOUT)
        except OSError as error:
            self.alert("Nothing changed", "Could not ask for permission: %s" % (error.strerror or error))
            if done:
                done(False)
            return

        self.job = {"process": process, "path": log_path, "offset": 0, "output": "",
                    "success": success, "done": done}
        self.progress_title.set_label(title)
        self.progress_line.set_label("Waiting for your password")
        self.log_view.get_buffer().set_text("")
        self.progress.set_reveal_child(True)
        for page in self.pages.values():
            page.set_busy(True)
        GLib.timeout_add(400, self._poll_job)

    def _poll_job(self):
        job = self.job
        status = job["process"].poll()
        try:
            with open(job["path"], "rb") as handle:
                handle.seek(job["offset"])
                data = handle.read()
        except OSError:
            data = b""
        if status is None:
            data = data[:data.rfind(b"\n") + 1]  # whole lines only
        if data:
            job["offset"] += len(data)
            text = "\n".join(settingslib.clean_line(line)
                             for line in data.decode("utf-8", "replace").split("\n"))
            job["output"] = (job["output"] + text)[-20000:]
            self.log_view.get_buffer().set_text(job["output"])
            adjustment = self.log_scroll.get_vadjustment()
            adjustment.set_value(adjustment.get_upper())
            self.progress_line.set_label(last_line(job["output"], "Working"))
        if status is None:
            return True

        self.job = None
        self.progress.set_reveal_child(False)
        for page in self.pages.values():
            page.set_busy(False)
        if status == 0:
            self.toast(job["success"])
        else:
            self.alert(*settingslib.helper_failure(status, job["output"]))
        if job["done"]:
            job["done"](status == 0)
        return False

    def _on_close(self, _window):
        if self.busy:
            self.toast("A change is still being applied. Close this window when it has finished.")
            return True
        return False

    # ------------------------------------------------------------ options

    def set_option(self, option, value, done=None):
        """Change one option from options.py: save it, write what the desktop reads and tell what is running."""
        if option.target == "helper":
            fedora = os.path.exists("/usr/share/heapos/edition")
            word = "true" if value else "false"
            if option.key == "sshPassword" and fedora:
                arguments = ["ssh", "password", "yes" if value else "no"]
            else:
                arguments = ["set", option.key, word]
            state = "on" if value else "off"
            self.change_system(arguments, "Changing %s" % option.title.lower(),
                               "%s is %s" % (option.title, state), done)
            return
        file = options.path(os.environ)

        def work():
            values = options.load(file)
            values[option.id] = value
            options.save(file, values)
            options.write_outputs(values)
            return [run_command(argv) for argv in options.effects(option, values)]

        def finished(results):
            failed = [r for r in results if r[0] not in (0, 127)]
            if failed:
                self.toast("%s: %s" % (option.title, last_line(failed[0][2] or failed[0][1])))
            if done:
                done(True)

        self.background(work, finished)

    # ------------------------------------------------------------ theme

    def theme_command(self, change):
        """change is [] to read, or [key, value] to set. Changes run one after another."""
        self._theme_queue.append(change)
        self._next_theme()

    def _next_theme(self):
        if self._theme_running or not self._theme_queue:
            return
        change = self._theme_queue.pop(0)
        self._theme_running = True

        def work():
            results = []
            if change:
                results.append(run_command(["heap-theme", "set"] + change, timeout=90))
            results.append(run_command(["heap-theme", "get"]))
            return results

        def done(results):
            self._theme_running = False
            if change:
                status, _, err = results[0]
                if status != 0:
                    self.toast(last_line(err, "The look could not be changed"))
                else:
                    for line in err.splitlines():
                        if line.startswith("warning: "):
                            self.toast(line[len("warning: "):])
            status, out, err = results[-1]
            try:
                theme = json.loads(out) if status == 0 else None
            except ValueError:
                theme = None
            if theme is None:
                self.toast("Could not read the current theme: %s" % last_line(err))
            else:
                self.apply_look(theme)
            self._next_theme()

        self.background(work, done)

    def apply_look(self, theme):
        """Show the chosen colours in this window straight away."""
        self.theme = theme
        self._css.load_from_string(":root { --accent-bg-color: %s; --accent-fg-color: %s; }"
                                   % (theme["accent"], settingslib.text_on(theme["accent"])))
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if theme["mode"] == "dark" else Adw.ColorScheme.FORCE_LIGHT)
        for name in ("appearance", "keyboard"):
            if name in self.pages:
                self.pages[name].show_theme(theme)
