"""flatpak command lines and the parsing of their output. No GTK here."""
import os
import re
import shutil
import subprocess

from catalog import App

APP_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")


def program():
    system = "/run/current-system/sw/bin/flatpak"
    if os.path.exists(system):
        return system
    return shutil.which("flatpak") or "flatpak"


def environment():
    """Untranslated messages, so output can be understood."""
    env = dict(os.environ)
    env["LC_ALL"] = "C.UTF-8"
    env.pop("LANGUAGE", None)
    return env


def search_argv(query):
    # a leading dash would be read as an option
    return [program(), "search", "--columns=name,description,application,remotes",
            query.strip().lstrip("-")]


def list_argv():
    return [program(), "list", "--app",
            "--columns=application,name,version,origin,installation"]


def updates_argv(installation="system"):
    return [program(), "remote-ls", "--updates", "--" + installation,
            "--columns=application,name,version"]


# repositories besides Flathub, added the first time one of their apps is installed
REMOTES = {"artcraft-oci": "https://getartcraft.com/artcraft-oci.flatpakrepo",
           "wimpysworld": "https://flatpak.wimpys.world/wimpysworld.flatpakrepo"}


def remote_argv(remote):
    return [program(), "remote-add", "--system", "--if-not-exists", remote, REMOTES[remote]]


def install_argv(app_id, remote="flathub"):
    # -y and --noninteractive both switch off password prompts; the job falls back to pkexec.
    return [program(), "install", "--system", "--noninteractive", remote, app_id]


def uninstall_argv(app_id, installation="system"):
    return [program(), "uninstall", "--" + installation, "--noninteractive", app_id]


def update_argv(app_id=None, installation="system"):
    argv = [program(), "update", "--" + installation, "-y", "--noninteractive"]
    return argv + [app_id] if app_id else argv


def runtime_argv(app_id, remote="flathub"):
    return [program(), "remote-info", "--system", "--app", "--show-runtime", remote, app_id]


def appstream_argv():
    return [program(), "update", "--appstream", "--system", "flathub"]


def _rows(text, columns):
    for line in text.splitlines():
        cells = line.split("\t")
        if len(cells) >= columns:
            yield [cell.strip() for cell in cells]


def parse_search(text, limit=60):
    """Flathub apps from `flatpak search`, as App objects. "No matches found" gives []."""
    apps, seen = [], set()
    for name, description, app_id, remotes in (row[:4] for row in _rows(text, 4)):
        if not APP_ID.match(app_id) or app_id in seen:
            continue
        if "flathub" not in remotes.split(","):
            continue
        seen.add(app_id)
        apps.append(App(app_id, name or app_id, description, flathub=app_id, icon=app_id))
        if len(apps) >= limit:
            break
    return apps


def parse_list(text):
    """{application id: {name, version, origin, installation}}"""
    installed = {}
    for row in _rows(text, 5):
        app_id, name, version, origin, installation = row[:5]
        if not APP_ID.match(app_id):
            continue
        # A system install wins over a second copy in the home folder.
        if app_id in installed and installation != "system":
            continue
        installed[app_id] = {"name": name or app_id, "version": version,
                             "origin": origin, "installation": installation}
    return installed


def parse_updates(text):
    updates = []
    for row in _rows(text, 2):
        app_id = row[0]
        if not APP_ID.match(app_id):
            continue
        updates.append({"id": app_id, "name": row[1] or app_id,
                        "version": row[2] if len(row) > 2 else ""})
    return updates


def check_runtime(lines):
    """A plain message if the app would pull in KDE libraries, else None."""
    if any(line.strip().startswith("org.kde.") for line in lines):
        return "This app needs KDE libraries, which HeapOS leaves out, so it was not installed."
    return None


def capture(argv, timeout=180):
    """(exit status or None, stdout, stderr) without ever raising."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                              timeout=timeout, env=environment(), stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return None, "", "%s is not installed." % os.path.basename(argv[0])
    except subprocess.TimeoutExpired:
        return None, "", "%s took too long to answer." % os.path.basename(argv[0])
    except OSError as error:
        return None, "", str(error)
    return done.returncode, done.stdout, done.stderr
