"""HeapOS Store."""
import os
import shutil
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

import flatpak  # noqa: E402
import packages  # noqa: E402
import messages  # noqa: E402
import operations  # noqa: E402
import pages  # noqa: E402
import state  # noqa: E402
import system  # noqa: E402
import widgets  # noqa: E402
from catalog import App, Catalog  # noqa: E402
from jobs import JobQueue  # noqa: E402

APP_ID = "org.heapos.Store"


def in_background(work, done):
    """Run work() on a thread and hand its result to done() on the UI thread."""
    def finish(result, error):
        done(result, error)
        return GLib.SOURCE_REMOVE

    def run():
        try:
            result, error = work(), None
        except Exception as problem:
            result, error = None, str(problem)
        GLib.idle_add(finish, result, error)

    threading.Thread(target=run, daemon=True).start()


class StoreWindow(Adw.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="store",
                         default_width=1060, default_height=720)
        self.set_size_request(360, 320)
        self.paths = system.Paths()
        self.catalog = Catalog.load()
        self.state = None               # filled in by reload()
        self.updates = None             # Flathub updates, None until checked
        self.updates_problem = ""
        self.checking_updates = False
        self.last_update = None         # (succeeded, text)
        self.update_job = None
        self.section = "discover"
        self.details = {}               # Flathub descriptions already read
        self.revision = 0               # bumped when pages need rebuilding
        self._state_round = 0
        self._search_round = 0
        self._search_timer = 0
        self._search_page = None
        self._ticker = 0
        self.queue = JobQueue(
            on_start=lambda job: GLib.idle_add(self._job_started, job),
            on_finish=lambda job: GLib.idle_add(self._job_finished, job))

        self._build()
        self._add_shortcuts()
        self.connect("close-request", self._close_requested)
        self.show_section("discover")
        self.reload()
        self.check_updates()
        self._fetch_appstream_if_missing()

    # Layout

    def _build(self):
        self.entry = Gtk.SearchEntry(placeholder_text="Search apps", hexpand=True,
                                     margin_start=8, margin_end=8, margin_bottom=6)
        self.entry.set_key_capture_widget(self)  # typing anywhere starts a search
        self.entry.connect("search-changed", self._search_changed)
        self.entry.connect("stop-search", lambda entry: entry.set_text(""))
        # in a narrow window the results are behind the sidebar until Enter
        self.entry.connect("activate", lambda _entry: self.split.set_show_content(True))

        self.sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.sidebar.add_css_class("navigation-sidebar")
        self.rows = {}
        sections = [("discover", "Discover", "starred-symbolic")]
        sections += [(c.id, c.name, c.icon) for c in self.catalog.categories]
        sections += [("installed", "Installed", "folder-download-symbolic"),
                     ("updates", "Updates", "software-update-available-symbolic")]
        for key, name, icon in sections:
            row = Gtk.ListBoxRow()
            row.section = key
            box = Gtk.Box(spacing=10, margin_top=6, margin_bottom=6,
                          margin_start=4, margin_end=4)
            box.append(Gtk.Image.new_from_icon_name(icon))
            text = widgets.label(name, lines=1)
            text.set_hexpand(True)
            box.append(text)
            if key == "updates":
                self.update_count = widgets.label("", "badge", "installed")
                self.update_count.set_visible(False)
                box.append(self.update_count)
            row.set_child(box)
            self.sidebar.append(row)
            self.rows[key] = row
        self.sidebar.set_header_func(self._separate_library)
        self.sidebar.connect("row-activated", self._row_activated)

        side_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        side_scroll.set_child(self.sidebar)
        side_view = Adw.ToolbarView()
        side_view.add_top_bar(Adw.HeaderBar())
        side_view.add_top_bar(self.entry)
        side_view.set_content(side_scroll)

        self.nav = Adw.NavigationView()
        self.nav.connect("notify::visible-page", self._page_shown)
        self.split = Adw.NavigationSplitView(min_sidebar_width=210, max_sidebar_width=250)
        self.split.set_sidebar(Adw.NavigationPage(title="store", child=side_view))
        self.split.set_content(Adw.NavigationPage(title="Apps", child=self.nav))

        # progress of the running change, along the bottom
        self.job_title = widgets.label("", "heading", lines=1)
        self.job_status = widgets.label("", "caption", "dim-label", lines=1)
        self.job_bar = Gtk.ProgressBar(pulse_step=0.06)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        info.append(self.job_title)
        info.append(self.job_status)
        info.append(self.job_bar)
        self.job_waiting = widgets.label("", "dim-label")
        bar = Gtk.Box(spacing=12)
        bar.add_css_class("job-bar")
        bar.append(info)
        bar.append(self.job_waiting)
        bar.append(widgets.button("Details", lambda: self.show_log(self.queue.current)))
        self.revealer = Gtk.Revealer(child=bar,
                                     transition_type=Gtk.RevealerTransitionType.SLIDE_UP)

        view = Adw.ToolbarView(content=self.split)
        view.add_bottom_bar(self.revealer)
        self.toasts = Adw.ToastOverlay(child=view)
        self.set_content(self.toasts)

        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 700sp"))
        narrow.add_setter(self.split, "collapsed", True)
        self.add_breakpoint(narrow)

    def _separate_library(self, row, _before):
        if row.section == "installed" and row.get_header() is None:
            row.set_header(Gtk.Separator(margin_top=6, margin_bottom=6))

    def _add_shortcuts(self):
        find = Gio.SimpleAction.new("search", None)
        find.connect("activate", lambda *_: self.entry.grab_focus())
        self.add_action(find)
        self.get_application().set_accels_for_action("win.search", ["<Control>f"])
        # Ctrl+W closes the window, as in every Mac app (a busy store asks first, in _close_requested)
        self.get_application().set_accels_for_action("window.close", ["<Control>w"])

    # Navigation

    def _row_activated(self, _list, row):
        self.show_section(row.section)
        self.split.set_show_content(True)

    def show_section(self, key):
        self.section = key
        self._cancel_search()
        self.sidebar.select_row(self.rows[key])
        if key == "discover":
            page = pages.DiscoverPage(self)
        elif key == "installed":
            page = pages.InstalledPage(self)
            self.reload()
        elif key == "updates":
            page = pages.UpdatesPage(self)
        else:
            category = next(c for c in self.catalog.categories if c.id == key)
            page = pages.CategoryPage(self, category)
        self.nav.replace([page])
        # cleared after the page changed, so it doesn't count as leaving the search
        if self.entry.get_text():
            self.entry.set_text("")
        if key == "updates":
            self.check_updates()

    def open_app(self, app):
        self.nav.push(pages.DetailPage(self, app))
        self.split.set_show_content(True)

    def app_for_flathub(self, app_id, name):
        return self.catalog.by_flathub(app_id) or App(app_id, name, flathub=app_id, icon=app_id)

    def _page_shown(self, *_args):
        page = self.nav.get_visible_page()
        if isinstance(page, pages.Page) and page.revision != self.revision:
            page.refresh()

    def _refresh(self):
        self.revision += 1
        self._page_shown()

    # Search

    def _cancel_search(self):
        self._search_round += 1
        if self._search_timer:
            GLib.source_remove(self._search_timer)
            self._search_timer = 0

    def _search_changed(self, entry):
        query = entry.get_text().strip()
        self._cancel_search()
        if not query:
            if self.nav.get_visible_page() is not None and self._showing_search():
                self.show_section(self.section)
            return
        if self._search_page is None:
            self._search_page = pages.SearchPage(self)
        self._search_page.update_results(query)
        if not self._showing_search():
            self.sidebar.unselect_all()
            self.nav.replace([self._search_page])
        elif self.nav.get_visible_page() is not self._search_page:
            self.nav.pop_to_page(self._search_page)
        if not self.split.get_collapsed():
            self.split.set_show_content(True)
        if len(query) >= 2:
            self._search_timer = GLib.timeout_add(400, self._search_due, query)

    def _showing_search(self):
        stack = self.nav.get_navigation_stack()
        return stack.get_n_items() > 0 and stack.get_item(0) is self._search_page

    def _search_due(self, query):
        self._search_timer = 0
        self.search_everywhere(query)
        return GLib.SOURCE_REMOVE

    def search_everywhere(self, query):
        """Flathub and the system's own packages, at the same time. Each answer appears when it is ready."""
        self._search_round += 1
        round_number = self._search_round
        page = self._search_page
        page.update_results(query)
        if packages.present():
            def packages_done(result, error):
                if round_number != self._search_round:
                    return
                if error is None:
                    code, out, err = result
                    if code == 0:
                        page.update_packages(query, packages.parse_search(out, query))
                        return
                    error = err if code is None else messages.explain(code, err.splitlines())
                page.update_packages(query, [], "Couldn't search %s packages. %s" % (packages.EDITION, error))

            in_background(lambda: flatpak.capture(packages.search_argv(query), timeout=300), packages_done)

        def done(result, error):
            if round_number != self._search_round:
                return  # an older query: ignore it
            if error is None:
                code, out, err = result
                if code == 0:
                    page.update_results(query, flatpak.parse_search(out))
                    return
                error = messages.explain(code, err.splitlines())
            page.update_results(query, [], "Couldn't search Flathub. " + error)

        in_background(lambda: flatpak.capture(flatpak.search_argv(query)), done)

    # What is installed, and updates

    def reload(self):
        self._state_round += 1
        round_number = self._state_round

        def done(result, error):
            if round_number != self._state_round:
                return
            if error:
                result = state.Installed(problems=["Couldn't check what is installed: " + error])
            self.state = result
            self._refresh()

        in_background(lambda: state.load(self.paths), done)

    def check_updates(self):
        if self.checking_updates:
            return
        self.checking_updates = True
        self._refresh()

        def work():
            found, problem = [], ""
            code, out, err = flatpak.capture(flatpak.updates_argv())
            if code == 0:
                found = flatpak.parse_updates(out)
            else:
                problem = messages.explain(code, err.splitlines())
            installed = state.load(self.paths).flatpaks
            if any(f["installation"] == "user" for f in installed.values()):
                code, out, _ = flatpak.capture(flatpak.updates_argv("user"))
                if code == 0:
                    seen = {update["id"] for update in found}
                    found += [u for u in flatpak.parse_updates(out) if u["id"] not in seen]
            return found, problem

        def done(result, error):
            self.checking_updates = False
            if error:
                self.updates, self.updates_problem = [], error
            else:
                self.updates, self.updates_problem = result
            count = len(self.updates)
            self.update_count.set_label(str(count))
            self.update_count.set_visible(count > 0)
            self._refresh()

        in_background(work, done)

    def _fetch_appstream_if_missing(self):
        """Icons and descriptions for apps that aren't installed yet."""
        if os.path.isdir(self.paths.appstream):
            return

        def done(result, _error):
            if result and result[0] == 0:
                self._refresh()

        in_background(lambda: flatpak.capture(flatpak.appstream_argv(), timeout=600), done)

    # Changes

    def install(self, app, kind):
        self.submit(operations.install(app, kind))

    def confirm_remove(self, app, source):
        text = "It will be removed from this computer. Your own files stay."
        if source.kind in ("nix", "included"):
            text += " HeapOS will ask for your password%s." % ("" if system.FEDORA else " and rebuild the system")
        dialog = Adw.AlertDialog(heading="Remove %s?" % app.name, body=text)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("remove", "Remove")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def answered(_dialog, response):
            if response == "remove":
                self.submit(operations.remove(app, source.kind, source.installation))

        dialog.connect("response", answered)
        dialog.present(self)

    def update_all(self):
        user = bool(self.state) and any(
            f["installation"] == "user" for f in self.state.flatpaks.values())
        self.submit(operations.update_all(user))

    def submit(self, job):
        if self.queue.submit(job):
            self.revealer.set_reveal_child(True)
            if not self._ticker:
                self.job_title.set_label(job.title)
                self.job_status.set_label("Waiting")
                self._ticker = GLib.timeout_add(150, self._tick)
        else:
            self.toast("That is already on its way")
        self._refresh()

    def cancel(self, key):
        if not self.queue.cancel(key):
            self.toast("It has already started and can't be stopped")
        self._refresh()

    def _tick(self):
        job = self.queue.current
        if job:
            self.job_title.set_label(job.title)
            self.job_status.set_label(job.status)
            if job.fraction is None:
                self.job_bar.pulse()
            else:
                self.job_bar.set_fraction(job.fraction)
        waiting = self.queue.waiting
        self.job_waiting.set_label("%d waiting" % waiting if waiting else "")
        if not self.queue.busy:
            self._ticker = 0
            self.revealer.set_reveal_child(False)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _job_started(self, _job):
        self._refresh()
        return GLib.SOURCE_REMOVE

    def _job_finished(self, job):
        if job.key == operations.UPDATE_ALL_KEY:
            self.update_job = job
            self.last_update = (job.state == "done",
                                job.done_text if job.state == "done" else job.error)
        if job.key == operations.UPDATE_ALL_KEY or job.title.startswith("Updating"):
            self.updates = None
            self.check_updates()
        self.reload()
        if self.get_visible():
            if job.state == "done":
                self.toast(job.done_text)
            else:
                self.show_error(job)
        else:
            self._notify(job)
            if not self.queue.busy:
                # nothing left to do and nobody looking
                GLib.timeout_add_seconds(2, self._quit_if_hidden)
        return GLib.SOURCE_REMOVE

    def _quit_if_hidden(self):
        if not self.get_visible() and not self.queue.busy:
            self.get_application().quit()
        return GLib.SOURCE_REMOVE

    def _close_requested(self, _window):
        if not self.queue.busy:
            return False
        # Closing now would cut off the change half way, so keep going out of sight.
        self.set_visible(False)
        note = Gio.Notification.new("Store is still working")
        note.set_body("It carries on in the background and tells you when it's done.")
        self.get_application().send_notification("store-busy", note)
        return True

    def _notify(self, job):
        done = job.state == "done"
        note = Gio.Notification.new(job.done_text if done else "%s didn't work" % job.title)
        if not done:
            note.set_body(job.error)
        self.get_application().send_notification("store-job", note)

    # Messages

    def toast(self, text):
        toast = Adw.Toast(title=text)
        toast.set_use_markup(False)
        self.toasts.add_toast(toast)

    def show_error(self, job):
        dialog = Adw.AlertDialog(heading="%s didn't work" % job.title, body=job.error)
        scroll, _view = widgets.log_view(job.log_text())
        scroll.set_size_request(-1, 220)
        details = Gtk.Expander(label="Show details", child=scroll)
        dialog.set_extra_child(details)
        dialog.add_response("close", "Close")
        dialog.set_close_response("close")
        dialog.present(self)

    def show_log(self, job):
        if job is None:
            return
        scroll, view = widgets.log_view(job.log_text())
        frame = Adw.ToolbarView(content=scroll)
        frame.add_top_bar(Adw.HeaderBar())
        dialog = Adw.Dialog(title=job.title, content_width=720, content_height=480, child=frame)
        shown = [job.log_text()]

        def follow():
            if dialog.get_root() is None:
                return GLib.SOURCE_REMOVE  # closed
            text = job.log_text()
            if text != shown[0]:
                shown[0] = text
                buffer = view.get_buffer()
                buffer.set_text(text)
                view.scroll_to_iter(buffer.get_end_iter(), 0.0, False, 0.0, 0.0)
            return GLib.SOURCE_CONTINUE

        dialog.present(self)
        GLib.timeout_add(500, follow)

    # Opening apps

    def open_action(self, app, source):
        """A function that starts the app, or None if it has no window to open."""
        if source.kind == "flathub":
            return lambda: self._launch(app.name, ["flatpak", "run", app.flathub])
        if source.kind == "web":
            return lambda: self._launch(app.name, ["heap-webapp", app.web])
        entry = self.state.desktop_entry(app, source.kind) if self.state else None
        return (lambda: self.open_entry(entry)) if entry else None

    def open_entry(self, entry):
        if shutil.which("uwsm"):
            self._launch(entry.name, [entry.id])
        else:
            self._launch(entry.name, ["gio", "launch", entry.path])

    def _launch(self, name, command):
        """Start an app on its own, so it stays open when the store closes."""
        if shutil.which("uwsm"):
            command = ["uwsm", "app", "-t", "service", "--"] + command

        def work():
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
            try:
                return process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                return 0  # still running: it opened

        def done(code, error):
            if error or code != 0:
                self.toast("Couldn't open %s" % name)

        self.toast("Opening %s" % name)
        in_background(work, done)


class StoreApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window = None

    def do_activate(self):
        if self.window is None:
            mode = system.theme_mode(system.Paths())
            Adw.StyleManager.get_default().set_color_scheme(
                Adw.ColorScheme.FORCE_LIGHT if mode == "light" else Adw.ColorScheme.FORCE_DARK)
            widgets.load_css()
            self.window = StoreWindow(self)
        self.window.present()


if __name__ == "__main__":
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Store")
    sys.exit(StoreApp().run(sys.argv))
