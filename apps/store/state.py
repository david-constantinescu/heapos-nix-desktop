"""What is installed, and from where. No GTK here."""
import flatpak
from catalog import DEBIAN
import system
from catalog import App

SOURCE_NAMES = {"included": "Included", "nix": "Debian" if DEBIAN else "Fedora" if system.FEDORA else "Nix", "flathub": "Flathub", "web": "Web"}


class Source:
    """One way of having an app."""

    def __init__(self, kind, installed, installation="system", removable=True):
        self.kind = kind                  # included, nix or flathub
        self.installed = installed
        self.installation = installation  # where a Flathub app lives: system or user
        self._removable = removable

    @property
    def removable(self):
        return self.installed and self._removable


class Installed:
    def __init__(self, added=(), manifest=None, flatpaks=None, entries=(), problems=(), web=()):
        manifest = manifest or {"included": {}, "added": {}}
        self.added = list(added)
        self.included = manifest["included"]      # catalog id -> package folder
        self.added_paths = manifest["added"]      # attribute -> package folder
        self.flatpaks = flatpaks or {}
        self.entries = list(entries)              # every visible system desktop entry
        self.problems = list(problems)
        self.web = set(web)                       # web apps this person added

    def sources(self, app):
        """The sources to offer for an app, the best default first."""
        if app.web:
            return [Source("web", app.web in self.web, "user")]
        result = []
        included = app.id in self.included
        if included:
            result.append(Source("included", True, removable=system.can_remove(app)))
        elif app.nix:
            result.append(Source("nix", app.nix in self.added))
        if app.flathub:
            found = self.flatpaks.get(app.flathub)
            # An included app only mentions Flathub if a second copy is already there.
            if found:
                result.append(Source("flathub", True, found.get("installation", "system")))
            elif not included:
                result.append(Source("flathub", False))
        result.sort(key=lambda source: not source.installed)
        return result

    def installed_sources(self, app):
        return [source for source in self.sources(app) if source.installed]

    def badge(self, app):
        have = self.installed_sources(app)
        if not have:
            return ""
        if have[0].kind == "included":
            return "Included"
        return "Installed from %s" % " and ".join(SOURCE_NAMES[s.kind] for s in have)

    def desktop_entry(self, app, kind):
        """The system desktop entry that opens a Nix or included app, if it has one."""
        if kind == "included":
            folder = self.included.get(app.id)
        elif kind == "nix":
            folder = self.added_paths.get(app.nix)
        else:
            return None
        hints = [app.icon, app.id, app.nix, app.flathub]
        return system.best_entry(system.package_entries(folder), hints)

    def added_items(self, catalog):
        """[(App, Source)] for everything the user added."""
        items = []
        for attr in self.added:
            app = catalog.by_nix(attr) or App("nix:" + attr, attr, "Added with Nix", nix=attr)
            if app.id in self.included:
                continue
            items.append((app, Source("nix", True)))
        for app_id, found in self.flatpaks.items():
            app = catalog.by_flathub(app_id) or App(app_id, found["name"], flathub=app_id,
                                                    icon=app_id)
            items.append((app, Source("flathub", True, found.get("installation", "system"))))
        for key in self.web:
            app = catalog.get(key)
            if app and app.web:
                items.append((app, Source("web", True, "user")))
        return sorted(items, key=lambda item: item[0].name.lower())

    def included_entries(self):
        """Desktop entries that came with HeapOS rather than from the user."""
        theirs = set()
        for attr, folder in self.added_paths.items():
            if attr in self.added:
                theirs.update(entry.id for entry in system.package_entries(folder))
        return [entry for entry in self.entries if entry.id not in theirs]


def load(paths, capture=flatpak.capture):
    added, problem = system.read_added(paths)
    problems = [problem] if problem else []
    code, out, err = capture(flatpak.list_argv())
    if code == 0:
        flatpaks = flatpak.parse_list(out)
    else:
        flatpaks = {}
        problems.append("Couldn't list Flathub apps: %s" % (err.strip() or "unknown error"))
    return Installed(added, system.read_manifest(paths), flatpaks,
                     system.desktop_entries(paths.apps_dir), problems, system.web_apps(paths))
