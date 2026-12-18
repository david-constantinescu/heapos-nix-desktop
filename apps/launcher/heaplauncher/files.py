"""The list of files and folders under the home folder.

Only folder listings are read (never the files themselves). A folder whose
modification time has not changed is not listed again, the walk pauses now and
then, and the caller runs it with idle disk priority: easy on a slow hard disk.
"""
import json
import os
import time
from collections import deque

from .ranking import fold

VERSION = 1
MAX_ENTRIES = 150_000
MAX_DEPTH = 10
MAX_SCORED = 3000
SKIP_FOLDERS = {"node_modules", "__pycache__", "venv", "site-packages", "Trash", "lost+found"}
# looked at again each time the panel opens, so new downloads show at once
FRESH_FOLDERS = ["", "Desktop", "Documents", "Downloads", "Pictures"]


def _usable(name):
    if name.startswith(".") or "\n" in name:
        return False
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def list_folder(path):
    """(files, folders) worth showing. Cache folders are left empty."""
    files, folders = [], []
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name == "CACHEDIR.TAG":
                return [], []
            if not _usable(entry.name):
                continue
            try:
                is_folder = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if not is_folder:
                files.append(entry.name)
            elif entry.name not in SKIP_FOLDERS:
                folders.append(entry.name)
    return sorted(files), sorted(folders)


def scan(root, previous=None, max_entries=MAX_ENTRIES, pause=0.0, sleep=time.sleep):
    """{relative folder: [mtime, files, folders]}, shallow folders first."""
    previous = previous or {}
    tree, count = {}, 0
    device = os.stat(root).st_dev
    queue = deque([("", 0)])
    while queue and count < max_entries:
        folder, depth = queue.popleft()
        path = os.path.join(root, folder) if folder else root
        try:
            info = os.stat(path)
            if info.st_dev != device:
                continue  # another drive or a network share mounted here
            old = previous.get(folder)
            if old and old[0] == info.st_mtime_ns:
                files, folders = old[1], old[2]
            else:
                files, folders = list_folder(path)
        except OSError:
            continue
        tree[folder] = [info.st_mtime_ns, files, folders]
        count += len(files) + len(folders)
        if depth < MAX_DEPTH:
            queue.extend((os.path.join(folder, n) if folder else n, depth + 1) for n in folders)
        if pause and len(tree) % 100 == 0:
            sleep(pause)
    return tree


def load_tree(path, root):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data["version"] == VERSION and data["root"] == root and isinstance(data["tree"], dict):
            return data["tree"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def save_tree(path, root, tree):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "root": root, "tree": tree}, f, separators=(",", ":"))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def build(root, output):
    """Entry point of the background indexing process."""
    tree = scan(root, previous=load_tree(output, root), pause=0.02)
    save_tree(output, root, tree)
    return 0


def entries(tree):
    """(relative path, is folder) for everything in a tree."""
    for folder, (_, files, folders) in tree.items():
        for name in folders:
            yield (f"{folder}/{name}" if folder else name), True
        for name in files:
            yield (f"{folder}/{name}" if folder else name), False


def fresh(root, known, folders=FRESH_FOLDERS):
    """Things in the usual folders that the big list does not have yet."""
    out = []
    for folder in folders:
        try:
            files, subfolders = list_folder(os.path.join(root, folder) if folder else root)
        except OSError:
            continue
        old = known.get(folder)
        old_files = set(old[1]) if old else set()
        old_folders = set(old[2]) if old else set()
        prefix = folder + "/" if folder else ""
        out += [(prefix + n, True) for n in subfolders if n not in old_folders]
        out += [(prefix + n, False) for n in files if n not in old_files]
    return out


def _starts_word(name, query):
    at = name.find(query)
    while at >= 0:
        if at == 0 or not name[at - 1].isalnum():
            return True
        at = name.find(query, at + 1)
    return False


class FileIndex:
    def __init__(self, root, items):
        self.root = root
        self.paths, self.folders, self.lower, self.name_at = [], [], [], []
        for path, is_folder in items:
            low = fold(path)
            self.paths.append(path)
            self.folders.append(is_folder)
            self.lower.append(low)
            self.name_at.append(low.rfind("/") + 1)

    def __len__(self):
        return len(self.paths)

    def search(self, query, limit=20):
        """[(score, full path, is folder)] best first."""
        q = fold(query).strip()
        tokens = q.split()
        if len(q) < 2 or not tokens:
            return []
        longest = max(tokens, key=len)
        others = [t for t in tokens if t != longest]
        lower, name_at = self.lower, self.name_at
        found = [i for i, path in enumerate(lower) if longest in path]
        if others:
            found = [i for i in found if all(t in lower[i] for t in others)]
        # something typed has to be in the name itself, not only in the folders above it
        found = [i for i in found if any(lower[i].find(t, name_at[i]) >= 0 for t in tokens)]
        if len(found) > MAX_SCORED:
            first = [i for i in found if lower[i].startswith(tokens[0], name_at[i])]
            chosen = set(first[:MAX_SCORED])
            found = first[:MAX_SCORED] + [i for i in found if i not in chosen][:MAX_SCORED - len(chosen)]
        results = []
        for i in found:
            name = lower[i][name_at[i]:]
            stem = name.rsplit(".", 1)[0]
            if name == q or stem == q:
                value = 80
            elif name.startswith(q):
                value = 66
            elif _starts_word(name, q):
                value = 56
            elif q in name:
                value = 42
            elif all(t in name for t in tokens):
                value = 38
            else:
                value = 28
            value -= 1.5 * lower[i].count("/")
            if self.folders[i]:
                value += 3
            results.append((value, i))
        results.sort(key=lambda r: (-r[0], len(self.paths[r[1]]), lower[r[1]]))
        return [(value, os.path.join(self.root, self.paths[i]), self.folders[i])
                for value, i in results[:limit]]
