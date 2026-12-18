"""Turns what is typed into one ranked list of results."""
import os
from dataclasses import dataclass, field

from . import calculator, semantic, web
from .ranking import score

MAX_RESULTS = 8
MAX_FILES = 5
APP_BONUS, ACTION_BONUS, RECENT_BONUS = 12, 8, 6
SEMANTIC_BASE, SEMANTIC_RANGE, SEMANTIC_APP = 18, 30, 10   # meaning alone ranks below a good match on the name


@dataclass
class Result:
    kind: str                     # app setting action file folder calc url web
    key: str
    title: str
    subtitle: str = ""
    icon: str = ""
    score: float = 0.0
    data: dict = field(default_factory=dict)


class Engine:
    def __init__(self, home, usage, exists=os.path.exists, isdir=os.path.isdir):
        self.home = home
        self.usage = usage
        self.exists = exists
        self.isdir = isdir
        self.apps = []
        self.actions = []
        self.index = None       # files.FileIndex of the whole home folder
        self.extra = None       # files.FileIndex of what is newer than that
        self.recent = []
        self.meaning = semantic.Index()

    @staticmethod
    def build_meaning(apps, actions):
        """Index every app and setting by meaning. Takes milliseconds, so it runs in the background."""
        installed = {a.id for a in apps}
        items = [(f"app:{a.id}", a.name, a.generic, a.keywords, a.comment, a.categories) for a in apps]
        items += [(f"action:{a.key}", a.title, a.subtitle, a.keywords, "", ()) for a in actions
                  if not a.app_id or a.app_id not in installed]
        index = semantic.Index()
        index.build(items)
        return index

    def short(self, path):
        if path == self.home:
            return "~"
        if path.startswith(self.home.rstrip("/") + "/"):
            return "~" + path[len(self.home.rstrip("/")):]
        return path

    # results of each sort -------------------------------------------------

    def _app(self, app, value=0.0):
        return Result("app", f"app:{app.id}", app.name, app.generic or "App", app.icon,
                      value, {"path": app.path})

    def _action(self, action, value=0.0):
        data = {"argv": list(action.argv), "delay_ms": action.delay_ms, "confirm": action.confirm,
                "direct": action.direct}
        return Result(action.kind, f"action:{action.key}", action.title, action.subtitle,
                      action.icon, value, data)

    def _file(self, path, value=0.0, recent=False, folder=None):
        folder = self.isdir(path) if folder is None else folder
        where = self.short(os.path.dirname(path))
        return Result("folder" if folder else "file", f"file:{path}", os.path.basename(path) or path,
                      f"Recent · {where}" if recent else where, "", value, {"path": path})

    def _listed_actions(self):
        installed = {app.id for app in self.apps}
        return [a for a in self.actions if not a.app_id or a.app_id not in installed]

    # ----------------------------------------------------------------------

    def suggestions(self):
        """What to show before anything is typed."""
        apps = {f"app:{a.id}": a for a in self.apps}
        actions = {f"action:{a.key}": a for a in self._listed_actions()}
        out, opened = [], []
        for key in self.usage.top(20):
            if key in apps and len(out) < 4:
                out.append(self._app(apps[key]))
            elif key in actions and not actions[key].confirm and len(out) < 4:
                out.append(self._action(actions[key]))
            elif key.startswith("file:"):
                opened.append(key[len("file:"):])
        files = [p for p in dict.fromkeys(self.recent[:20] + opened) if self.exists(p)][:3]
        out += [self._file(p, recent=True) for p in files]
        if not out:
            starters = ["app:org.heapos.Store.desktop", "app:org.heapos.Settings.desktop",
                        "app:org.gnome.Nautilus.desktop", "app:firefox-devedition.desktop"]
            out = [self._app(apps[k]) for k in starters if k in apps]
            out += [self._action(actions[f"action:{k}"]) for k in ("store", "settings", "wifi")
                    if f"action:{k}" in actions]
        return out[:MAX_RESULTS - 1]

    def _files(self, query):
        found = {}
        recent = set(self.recent)
        for path in self.recent:
            value = score(query, os.path.basename(path)) if len(query) >= 2 else None
            if value is not None and value >= 40:
                # names of documents count like other files, plus a little for being recent
                found[path] = (value * 0.8 + RECENT_BONUS, None)
        for index in (self.index, self.extra):
            if index is None:
                continue
            for value, path, folder in index.search(query, limit=40):
                if path in recent:
                    value += RECENT_BONUS
                if path not in found or value > found[path][0]:
                    found[path] = (value, folder)
        ranked = sorted(found.items(),
                        key=lambda kv: -(kv[1][0] + self.usage.boost(f"file:{kv[0]}")))
        out = []
        for path, (value, folder) in ranked:
            if not self.exists(path):
                continue
            out.append(self._file(path, value + self.usage.boost(f"file:{path}"),
                                  path in recent, folder))
            if len(out) == MAX_FILES:
                break
        return out

    def search(self, query):
        query = query.strip()
        if not query:
            return self.suggestions()
        results = []
        answer, problem = calculator.calculate(query)
        if answer is not None:
            results.append(Result("calc", "calc", answer, f"{query.lstrip('=').strip()}  ·  Enter copies",
                                  "accessories-calculator-symbolic", 1000, {"text": answer}))
        elif problem:
            results.append(Result("calc", "calc", "No answer", problem[:1].upper() + problem[1:],
                                  "accessories-calculator-symbolic", 1000, {}))

        address = web.detect_url(query)
        if address:
            url, certain = address
            results.append(Result("url", "url", f"Open {query}", "Web address", "web-browser-symbolic",
                                  900 if certain else 84, {"url": url}))

        # an app that stands in for one of the actions is found by the action's words too
        extra = {a.app_id: [a.title, *a.keywords] for a in self.actions if a.app_id}
        for app in self.apps:
            value = score(query, app.name, [app.generic, *app.keywords, *extra.get(app.id, [])])
            if value is not None:
                key = f"app:{app.id}"
                results.append(self._app(app, value + APP_BONUS + self.usage.boost(key)))
        for action in self._listed_actions():
            # things that close your apps only show up once clearly meant
            if action.confirm and len(query) < 3:
                continue
            value = score(query, action.title, action.keywords)
            if value is None or (action.confirm and value < 40):
                continue
            bonus = -10 if action.confirm else ACTION_BONUS
            results.append(self._action(action,
                                        value + bonus + self.usage.boost(f"action:{action.key}")))
        if len(query) >= 3:
            have = {r.key for r in results}
            apps = {f"app:{a.id}": a for a in self.apps}
            actions = {f"action:{a.key}": a for a in self._listed_actions()}
            for key, similarity in self.meaning.search(query):
                if key in have:
                    continue
                value = SEMANTIC_BASE + SEMANTIC_RANGE * similarity + self.usage.boost(key)
                if key in apps:
                    results.append(self._app(apps[key], value + SEMANTIC_APP))  # what you are after is usually an app
                elif key in actions and not actions[key].confirm:
                    results.append(self._action(actions[key], value))
        results += self._files(query)

        results.sort(key=lambda r: (-r.score, len(r.title), r.title.lower()))
        results = results[:MAX_RESULTS - 1]
        results.append(Result("web", "web", f"Search the web for “{query}”", "Opens your browser",
                              "system-search-symbolic", 0, {"url": web.search_url(query)}))
        return results
