"""Give every desktop entry HeapOS's short lower-case name, so the bar, the app grid and search agree.

    names.py FOLDER [OUTPUT]    rewrite the .desktop files of FOLDER, into OUTPUT if given

Used while the system is built. No gi imports.
"""
import os
import sys

from docklib import simple_name


def rename(text, app_id):
    """The text of a .desktop file with its Name keys simplified."""
    lines, inside, english = [], False, ""
    for line in text.splitlines():
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and line.startswith("Name="):
            english = line[5:].strip()
    # the app's own name, where the short one lost it, stays searchable: the launcher reads
    # Keywords, the app grid reads Comment
    short = simple_name(app_id, english)
    lost = english if short.replace("-", " ") not in english.lower() else ""
    inside, keywords, comment = False, False, False
    for line in text.splitlines():
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and lost and line.startswith("Keywords="):
            keywords = True
            if lost not in line[9:].split(";"):
                line = "Keywords=" + lost + ";" + line[9:]
        elif inside and lost and line.startswith("Comment="):
            comment = True
            if lost not in line:
                line = "%s (%s)" % (line, lost)
        elif inside and line.startswith("Name="):
            line = "Name=" + simple_name(app_id, english)
        elif inside and line.startswith("Name["):
            continue  # one short name in every language
        lines.append(line)
    if lost and "[Desktop Entry]" in lines:
        at = lines.index("[Desktop Entry]") + 1
        extra = ([] if keywords else ["Keywords=%s;" % lost]) + ([] if comment else ["Comment=" + lost])
        lines[at:at] = extra
    return "\n".join(lines) + "\n"


def main(folder, output=None):
    output = output or folder
    os.makedirs(output, exist_ok=True)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not name.endswith(".desktop") or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        new = rename(text, name[:-len(".desktop")])
        target = os.path.join(output, name)
        if target == path and new == text:
            continue
        if os.path.islink(target) or os.path.exists(target):
            os.remove(target)  # it may be a link into a read-only store
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(new)


MARK = "X-HeapOS-Generated=true"


def refresh(sources, target, hidden=()):
    """Fedora: keep a folder of renamed copies in step with the installed apps.

    Only copies made here (they carry MARK) are ever removed. Earlier sources win, as in
    XDG_DATA_DIRS. Apps in hidden are kept out of the app grid and search.
    """
    os.makedirs(target, exist_ok=True)
    for name in os.listdir(target):
        path = os.path.join(target, name)
        if name.endswith(".desktop") and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                if MARK in handle.read().splitlines():
                    os.remove(path)
    seen = set()
    for folder in sources:
        try:
            names_here = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names_here:
            path = os.path.join(folder, name)
            if not name.endswith(".desktop") or name in seen or not os.path.isfile(path):
                continue
            seen.add(name)
            copy = os.path.join(target, name)
            if os.path.exists(copy):  # someone's own override: leave it
                continue
            app_id = name[:-len(".desktop")]
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
            new = rename(text, app_id)
            if app_id in hidden:
                new = "\n".join(line for line in new.splitlines() if not line.startswith("NoDisplay=")) + "\n"
                new = new.replace("[Desktop Entry]\n", "[Desktop Entry]\nNoDisplay=true\n", 1)
            if new != text:
                new = new.replace("[Desktop Entry]\n", "[Desktop Entry]\n" + MARK + "\n", 1)
                with open(copy, "w", encoding="utf-8") as handle:
                    handle.write(new)


if __name__ == "__main__":
    main(*sys.argv[1:3])
