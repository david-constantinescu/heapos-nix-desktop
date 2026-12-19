"""The changes the store can make, as jobs. No GTK here."""
import os

import flatpak
from jobs import Job, Step


def pkexec():
    wrapper = "/run/wrappers/bin/pkexec"  # the only copy that is allowed to raise privileges
    return wrapper if os.path.exists(wrapper) else "pkexec"


def helper():
    installed = "/run/current-system/sw/bin/heap-helper"
    return installed if os.path.exists(installed) else "heap-helper"


def as_root(argv):
    return [pkexec()] + argv


def helper_argv(*args):
    return as_root([helper()] + list(args))


def app_key(app):
    return "app:" + app.id


UPDATE_ALL_KEY = "update-all"


def install(app, source):
    if source == "web":
        steps = [Step(["heap-webapp", "--add", app.web], "Adding %s" % app.name)]
    elif source == "nix":
        steps = [Step(helper_argv("install", app.nix), "Installing %s" % app.name, elevated=True)]
    else:
        argv = flatpak.install_argv(app.flathub, app.remote)
        steps = []
        if app.remote in flatpak.REMOTES:
            add = flatpak.remote_argv(app.remote)
            steps.append(Step(add, "Adding its repository", fallback=as_root(add)))
        steps += [
            Step(flatpak.runtime_argv(app.flathub, app.remote), "Checking %s" % app.name,
                 check=flatpak.check_runtime),
            Step(argv, "Downloading %s" % app.name, fallback=as_root(argv)),
        ]
    return Job(app_key(app), "Installing %s" % app.name, "%s is installed" % app.name, steps)


def remove(app, source, installation="system"):
    if source == "web":
        steps = [Step(["heap-webapp", "--remove", app.web], "Removing %s" % app.name)]
    elif source in ("nix", "included"):
        steps = [Step(helper_argv("remove", app.nix), "Removing %s" % app.name, elevated=True)]
    else:
        argv = flatpak.uninstall_argv(app.flathub, installation)
        fallback = as_root(argv) if installation == "system" else None
        steps = [Step(argv, "Removing %s" % app.name, fallback=fallback)]
    return Job(app_key(app), "Removing %s" % app.name, "%s was removed" % app.name, steps)


def update_flatpak(app, installation="system"):
    argv = flatpak.update_argv(app.flathub, installation)
    fallback = as_root(argv) if installation == "system" else None
    return Job(app_key(app), "Updating %s" % app.name, "%s is up to date" % app.name,
               [Step(argv, "Updating %s" % app.name, fallback=fallback)])


def update_all(user_flatpaks=False):
    argv = flatpak.update_argv()
    steps = [
        Step(helper_argv("update"), "Updating the system", elevated=True, required=False,
             failure="The system was not updated."),
        Step(argv, "Updating Flathub apps", fallback=as_root(argv), required=False,
             failure="Flathub apps were not updated."),
    ]
    if user_flatpaks:
        steps.append(Step(flatpak.update_argv(installation="user"), "Updating your Flathub apps",
                          required=False, failure="Apps in your home folder were not updated."))
    return Job(UPDATE_ALL_KEY, "Updating everything", "Everything is up to date", steps)
