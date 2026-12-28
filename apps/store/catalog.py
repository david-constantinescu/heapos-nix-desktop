"""The curated app list (catalog.json). No GTK here, so it can be tested anywhere."""
import json
import os

FEDORA = os.path.exists("/usr/share/heapos/edition")  # which edition of HeapOS this is
CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog.json")
# packages that Debian calls something else than Fedora does
DEB_NAMES = {"HandBrake-gui": "handbrake", "snapshot": "gnome-snapshot", "firefox": "firefox-esr"}


def is_debian(path="/usr/share/heapos/edition"):
    """The Debian edition has the same edition file as Fedora's, saying debian or debian-server."""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().startswith("debian")
    except OSError:
        return False


DEBIAN = is_debian()


class App:
    def __init__(self, id, name, summary="", category=None, nix=None, flathub=None,
                 icon=None, keywords="", website=None, remote="flathub", web=None):
        self.id = id
        self.name = name
        self.summary = summary
        self.category = category
        self.nix = nix
        self.flathub = flathub
        self.icon = icon
        self.keywords = keywords
        self.website = website  # apps that are not in any package source: a page to get them from
        self.remote = remote    # the Flatpak repository the flathub id lives in
        self.web = web          # a website that gets a window of its own (apps/webapp)

    def __repr__(self):
        return "App(%r)" % self.id


class Category:
    def __init__(self, id, name, icon, apps=()):
        self.apps = list(apps)  # a collection lists its apps; other categories are the apps that name them
        self.id = id
        self.name = name
        self.icon = icon


class Catalog:
    def __init__(self, data):
        self.categories = [Category(**c) for c in data["categories"]]
        # on Fedora the distribution's own package takes the place of the Nix one
        deb = DEB_NAMES if DEBIAN else {}
        self.apps = [App(**{**{k: v for k, v in a.items() if k != "rpm"}, **({"nix": deb.get(a.get("rpm"), a.get("rpm"))} if FEDORA else {})})
                     for a in data["apps"]]
        self._by_id = {a.id: a for a in self.apps}
        self._by_nix = {a.nix: a for a in self.apps if a.nix}
        self._by_flathub = {a.flathub: a for a in self.apps if a.flathub}
        self.featured = [self._by_id[i] for i in data.get("featured", []) if i in self._by_id]

    @classmethod
    def load(cls, path=CATALOG_PATH):
        with open(path, encoding="utf-8") as handle:
            return cls(json.load(handle))

    def get(self, app_id):
        return self._by_id.get(app_id)

    def by_nix(self, attr):
        return self._by_nix.get(attr)

    def by_flathub(self, flathub_id):
        return self._by_flathub.get(flathub_id)

    def in_category(self, category_id):
        listed = next((c.apps for c in self.categories if c.id == category_id), [])
        if listed:  # a collection, in the order it lists them
            return [self._by_id[i] for i in listed if i in self._by_id]
        return sorted((a for a in self.apps if a.category == category_id),
                      key=lambda a: a.name.lower())

    def search(self, query):
        """Apps matching every word of the query, best matches first."""
        words = query.lower().split()
        if not words:
            return []
        whole = " ".join(words)
        found = []
        for app in self.apps:
            name = app.name.lower()
            ids = " ".join(filter(None, [app.id, app.nix, app.flathub])).lower()
            text = " ".join([name, ids, app.summary.lower(), app.keywords.lower()])
            if not all(word in text for word in words):
                continue
            if name == whole:
                rank = 0
            elif name.startswith(whole):
                rank = 1
            elif all(word in name for word in words):
                rank = 2
            elif all(word in app.keywords.lower() for word in words):
                rank = 3
            else:
                rank = 4
            found.append((rank, name, app))
        return [app for _, _, app in sorted(found, key=lambda item: item[:2])]
