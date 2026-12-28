"""The pages of the store window."""
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

import appstream  # noqa: E402
from catalog import DEBIAN  # noqa: E402
import operations  # noqa: E402
import packages  # noqa: E402
import system  # noqa: E402
import widgets  # noqa: E402
from state import SOURCE_NAMES  # noqa: E402


class Page(Adw.NavigationPage):
    """A scrolling page that can rebuild itself when something changes."""

    def __init__(self, win, title):
        super().__init__(title=title)
        self.win = win
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        view.set_content(self.scroll)
        self.set_child(view)
        self.refresh()

    def build(self):
        raise NotImplementedError

    def refresh(self):
        self.revision = self.win.revision
        adjustment = self.scroll.get_vadjustment()
        position = adjustment.get_value()
        clamp = Adw.Clamp(maximum_size=1000, tightening_threshold=700)
        clamp.set_child(self.build())
        self.scroll.set_child(clamp)
        GLib.idle_add(lambda: adjustment.set_value(position))

    def cards(self, apps):
        win = self.win
        return widgets.grid([widgets.card(app, win.paths.appstream,
                                          win.state.badge(app) if win.state else "",
                                          win.open_app) for app in apps])


class DiscoverPage(Page):
    def __init__(self, win):
        super().__init__(win, "Discover")

    def build(self):
        catalog = self.win.catalog
        box = widgets.column()
        box.append(widgets.label("Popular", "title-2"))
        box.append(self.cards(catalog.featured))
        for category in catalog.categories:
            head = Gtk.Box(spacing=12, margin_top=6)
            title = widgets.label(category.name, "title-2")
            title.set_hexpand(True)
            head.append(title)
            head.append(widgets.button("See all",
                                       lambda c=category: self.win.show_section(c.id), "flat"))
            box.append(head)
            box.append(self.cards(catalog.in_category(category.id)[:6]))
        return box


class CategoryPage(Page):
    def __init__(self, win, category):
        self.category = category
        super().__init__(win, category.name)

    def build(self):
        box = widgets.column()
        box.append(self.cards(self.win.catalog.in_category(self.category.id)))
        box.append(widgets.label("Looking for something else? Type to search %s packages and all of Flathub." % packages.EDITION,
                                 "dim-label", wrap=True))
        return box


class SearchPage(Page):
    def __init__(self, win):
        self.query = ""
        self.results = None    # Flathub apps, or None while searching
        self.problem = ""
        self.packages = None   # the system's own packages (dnf or nixpkgs), or None while searching
        self.package_problem = ""
        super().__init__(win, "Search")

    def update_results(self, query, results=None, problem=""):
        """A new query (nothing found yet), or the Flathub answer to it."""
        if query != self.query:
            self.packages, self.package_problem = None, ""
        self.query, self.results, self.problem = query, results, problem
        self.refresh()

    def update_packages(self, query, packages, problem=""):
        if query == self.query:
            self.packages, self.package_problem = packages, problem
            self.refresh()

    def build(self):
        catalog = self.win.catalog
        box = widgets.column()
        curated = catalog.search(self.query)
        more, from_system = [], []
        for app in self.results or []:
            known = catalog.by_flathub(app.flathub)
            if known is None:
                more.append(app)
            elif known not in curated:
                curated.append(known)
        for app in self.packages or []:
            known = catalog.by_nix(app.nix)
            if known is None:
                from_system.append(app)
            elif known not in curated:
                curated.append(known)
        if curated:
            box.append(widgets.label("Apps", "title-2"))
            box.append(self.cards(curated))
        if packages.present() and len(self.query) >= 2:
            box.append(widgets.label("From %s" % packages.EDITION, "title-2"))
            if self.package_problem:
                box.append(widgets.banner(self.package_problem))
            elif self.packages is None:
                box.append(widgets.waiting("Searching %s packages. The first search can take a minute." %
                                           packages.EDITION))
            elif from_system:
                box.append(self.cards(from_system))
            else:
                box.append(widgets.label("No other %s package matches “%s”." % (packages.EDITION, self.query),
                                         "dim-label", wrap=True))
        box.append(widgets.label("More from Flathub", "title-2"))
        if len(self.query) < 2:
            box.append(widgets.label("Type at least two letters to search Flathub.", "dim-label"))
        elif self.problem:
            box.append(widgets.banner(self.problem))
            box.append(self._retry())
        elif self.results is None:
            box.append(widgets.waiting("Searching Flathub. The first search can take a minute."))
        elif more:
            box.append(self.cards(more))
        else:
            box.append(widgets.label("Nothing else on Flathub matches “%s”." % self.query,
                                     "dim-label", wrap=True))
        return box

    def _retry(self):
        widget = widgets.button("Try again", lambda: self.win.search_everywhere(self.query))
        widget.set_halign(Gtk.Align.START)
        return widget


class DetailPage(Page):
    def __init__(self, win, app):
        self.app = app
        self.chosen = None          # source kind picked in the drop-down
        self.details = win.details.get(app.flathub)
        self.loading = bool(app.flathub) and app.flathub not in win.details
        super().__init__(win, app.name)
        if self.loading:
            self._load_details()

    def _load_details(self):
        directory, app_id = self.win.paths.appstream, self.app.flathub

        def work():
            found = appstream.lookup(directory, app_id)
            GLib.idle_add(done, found)

        def done(found):
            if found:
                self.win.details[app_id] = found
            self.details, self.loading = found, False
            self.refresh()
            return GLib.SOURCE_REMOVE

        threading.Thread(target=work, daemon=True).start()

    def build(self):
        app, win = self.app, self.win
        box = widgets.column()

        head = Gtk.Box(spacing=18)
        head.append(widgets.app_icon(app, win.paths.appstream, 96))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True,
                       valign=Gtk.Align.CENTER)
        text.append(widgets.label(app.name, "title-1", wrap=True))
        text.append(widgets.label(app.summary, "dim-label", wrap=True))
        if win.state and win.state.badge(app):
            text.append(widgets.badge(win.state.badge(app)))
        head.append(text)
        box.append(head)

        source = self._actions(box)

        details = self.details or {}
        if details.get("description"):
            box.append(widgets.label(details["description"], wrap=True, selectable=False))
        elif self.loading:
            box.append(widgets.waiting("Loading the description…"))

        group = Adw.PreferencesGroup(title="Details")
        if source:
            names = {"included": "Included with HeapOS", "nix": "Debian" if DEBIAN else "Fedora" if system.FEDORA else "Nix (nixpkgs)",
                     "flathub": "Flathub", "web": "Website in its own window"}
            group.add(widgets.row("Source", names[source.kind]))
            if source.kind == "flathub":
                found = win.state.flatpaks.get(app.flathub)
                if found and found["version"]:
                    group.add(widgets.row("Installed version", found["version"]))
        if app.web:
            pass
        elif source and source.kind == "flathub" or not app.nix:
            group.add(widgets.row("App ID", app.flathub or ""))
        else:
            group.add(widgets.row("Package", app.nix))
        if details.get("developer"):
            group.add(widgets.row("Developer", details["developer"]))
        if details.get("license"):
            group.add(widgets.row("Licence", details["license"]))
        if details.get("homepage"):
            site = widgets.row("Website", details["homepage"])
            link = Gtk.LinkButton(uri=details["homepage"], label="Open",
                                  valign=Gtk.Align.CENTER)
            site.add_suffix(link)
            group.add(site)
        box.append(group)
        return box

    def _actions(self, box):
        """The source choice and the buttons. Returns the source being shown."""
        app, win = self.app, self.win
        if win.state is None:
            box.append(widgets.waiting("Checking what is installed…"))
            return None
        sources = win.state.sources(app)
        if not sources and app.website:
            bar = Gtk.Box(spacing=10)
            bar.append(widgets.button("Get it from the ArtCraft site",
                                      lambda: Gtk.show_uri(win, app.website, 0), "suggested-action"))
            box.append(bar)
            return None
        if not sources:
            return None
        source = next((s for s in sources if s.kind == self.chosen), sources[0])
        job = win.queue.find(operations.app_key(app))

        bar = Gtk.Box(spacing=10)
        if len(sources) > 1:
            names = ["%s%s" % (SOURCE_NAMES[s.kind], " (installed)" if s.installed else "")
                     for s in sources]
            drop = Gtk.DropDown.new_from_strings(names)
            drop.set_selected(sources.index(source))
            drop.set_valign(Gtk.Align.CENTER)
            drop.set_tooltip_text("Where to get this app from")
            drop.connect("notify::selected", self._source_changed, sources)
            bar.append(drop)

        if job:
            bar.append(widgets.spinner(20))
            running = job.state == "running"
            bar.append(widgets.label(job.title if running else "Waiting for its turn", "heading"))
            if not running:
                bar.append(widgets.button("Cancel", lambda: win.cancel(job.key)))
        elif not source.installed:
            bar.append(widgets.button("Install", lambda: win.install(app, source.kind),
                                      "suggested-action", "pill"))
        else:
            open_action = win.open_action(app, source)
            if open_action:
                bar.append(widgets.button("Open", open_action, "suggested-action", "pill"))
            if source.removable:
                bar.append(widgets.button("Remove", lambda: win.confirm_remove(app, source),
                                          "destructive-action", "pill"))
        box.append(bar)

        note = ""
        others = [s for s in sources if s.installed and s.kind != source.kind]
        if not job and not source.installed and others:
            note = ("You already have this app (%s). Installing it again gives you a second copy."
                    % SOURCE_NAMES[others[0].kind])
        elif not job and not source.installed and source.kind == "nix":
            note = ("Installing asks for your password and takes a moment." if system.FEDORA else
                    "Installing with Nix asks for your password, rebuilds the system "
                    "and can take a few minutes.")
        elif source.kind == "included" and not source.removable:
            note = "This app is part of HeapOS, so it can't be removed here."
        elif source.kind == "included":
            note = "This app came with HeapOS. You can remove it and install it again whenever you like."
        if note:
            box.append(widgets.label(note, "caption", "dim-label", wrap=True))
        return source

    def _source_changed(self, drop, _param, sources):
        index = drop.get_selected()
        if index < len(sources) and sources[index].kind != self.chosen:
            self.chosen = sources[index].kind
            # not while the drop-down is still handling its own signal
            GLib.idle_add(self.refresh)


class InstalledPage(Page):
    def __init__(self, win):
        super().__init__(win, "Installed")

    def build(self):
        win = self.win
        box = widgets.column()
        if win.state is None:
            box.append(widgets.waiting("Checking what is installed…"))
            return box
        for problem in win.state.problems:
            box.append(widgets.banner(problem))

        added = win.state.added_items(win.catalog)
        group = Adw.PreferencesGroup(title="Added by you")
        if not added:
            group.add(widgets.row("Nothing yet", "Apps you install show up here."))
        for app, source in added:
            group.add(self._added_row(app, source))
        box.append(group)

        included = Adw.PreferencesGroup(title="Included with HeapOS",
                                        description="These come with the system.")
        # which of these windows belong to an app that can be uninstalled
        removable = {}
        for app_id in win.state.included:
            app = win.catalog.get(app_id)
            if app and system.can_remove(app):
                found = win.state.desktop_entry(app, "included")
                if found:
                    removable[found.id] = (app, win.state.sources(app)[0])
        for entry in win.state.included_entries():
            item = widgets.row(entry.name, entry.comment)
            item.set_subtitle_lines(1)
            image = Gtk.Image(pixel_size=32)
            icon = entry.icon or "application-x-executable"
            if icon.startswith("/"):
                image.set_from_file(icon)
            else:
                image.set_from_icon_name(icon)
            item.add_prefix(image)
            item.add_suffix(widgets.badge("Included"))
            item.add_suffix(widgets.button("Open", lambda e=entry: win.open_entry(e)))
            if entry.id in removable:
                app, source = removable[entry.id]
                item.add_suffix(widgets.button("Remove", lambda a=app, s=source: win.confirm_remove(a, s),
                                               "destructive-action"))
            included.add(item)
        box.append(included)
        return box

    def _added_row(self, app, source):
        win = self.win
        item = widgets.row(app.name, app.summary)
        item.set_subtitle_lines(1)
        item.add_prefix(widgets.app_icon(app, win.paths.appstream, 32))
        item.add_suffix(widgets.badge(SOURCE_NAMES[source.kind]))
        job = win.queue.find(operations.app_key(app))
        if job:
            item.add_suffix(widgets.spinner())
            item.add_suffix(widgets.label(job.title if job.state == "running"
                                          else "Waiting", "dim-label"))
        else:
            open_action = win.open_action(app, source)
            if open_action:
                item.add_suffix(widgets.button("Open", open_action))
            item.add_suffix(widgets.button(
                "Remove", lambda: win.confirm_remove(app, source), "destructive-action"))
        item.set_activatable(True)
        item.connect("activated", lambda _row: win.open_app(app))
        return item


class UpdatesPage(Page):
    def __init__(self, win):
        super().__init__(win, "Updates")

    def build(self):
        win = self.win
        box = widgets.column()

        everything = Adw.PreferencesGroup()
        date = system.versions_date(win.paths)
        subtitle = "HeapOS, apps installed with %s and Flathub apps." % ("apt" if DEBIAN else "dnf" if system.FEDORA else "Nix")
        if date:
            subtitle += " Your system software is dated %d %s." % (date.day,
                                                                   date.strftime("%B %Y"))
        main = widgets.row("Update everything", subtitle)
        job = win.queue.find(operations.UPDATE_ALL_KEY)
        if job:
            main.add_suffix(widgets.spinner())
            if job.state == "running":
                main.add_suffix(widgets.label("Updating", "dim-label"))
            else:
                main.add_suffix(widgets.button("Cancel", lambda: win.cancel(job.key)))
        else:
            main.add_suffix(widgets.button("Update everything", win.update_all,
                                           "suggested-action"))
        everything.add(main)
        if win.last_update:
            done, text = win.last_update
            result = widgets.row("Last update: %s" % ("finished" if done else "had problems"),
                                 text)
            result.add_suffix(widgets.button("Show log", lambda: win.show_log(win.update_job)))
            everything.add(result)
        everything.add(widgets.row(
            "Automatic upgrades",
            "On. HeapOS also upgrades itself in the background."
            if system.auto_update(win.paths) else
            "Off. Nothing is upgraded unless you ask."))
        box.append(everything)

        box.append(self._flathub_group())
        return box

    def _flathub_group(self):
        win = self.win
        group = Adw.PreferencesGroup(title="Flathub updates")
        check = widgets.button("Check again", win.check_updates, "flat")
        check.set_sensitive(not win.checking_updates)
        group.set_header_suffix(check)
        if win.checking_updates or win.updates is None:
            group.add(widgets.waiting("Checking Flathub…"))
            return group
        if win.updates_problem:
            group.add(widgets.row("Couldn't check for updates", win.updates_problem))
            return group
        installed = win.state.flatpaks if win.state else {}
        apps = [u for u in win.updates if u["id"] in installed]
        others = len(win.updates) - len(apps)
        if not win.updates:
            group.add(widgets.row("Your Flathub apps are up to date"))
        for update in apps:
            found = installed[update["id"]]
            app = win.app_for_flathub(update["id"], found["name"])
            item = widgets.row(app.name, "New version %s" % update["version"]
                               if update["version"] else "Update available")
            item.add_prefix(widgets.app_icon(app, win.paths.appstream, 32))
            job = win.queue.find(operations.app_key(app))
            if job:
                item.add_suffix(widgets.spinner())
                item.add_suffix(widgets.label("Updating" if job.state == "running"
                                              else "Waiting", "dim-label"))
            else:
                installation = found.get("installation", "system")
                item.add_suffix(widgets.button(
                    "Update",
                    lambda a=app, i=installation: win.submit(operations.update_flatpak(a, i))))
            group.add(item)
        if others:
            group.add(widgets.row(
                "%d shared component%s" % (others, "" if others == 1 else "s"),
                "Parts that apps run on. “Update everything” includes them."))
        return group
