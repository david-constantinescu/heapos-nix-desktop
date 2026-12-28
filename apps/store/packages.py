"""Searching the system's own package source: dnf on Fedora, nixpkgs on Nix. No GTK here."""
import json
import os
import re
import shutil

from catalog import DEBIAN, FEDORA, App

# the parts of a package nobody wants to install from an app store
SKIP_ENDS = ("-dev", "-dbgsym", "-devel", "-libs", "-lib", "-doc", "-docs", "-debuginfo", "-debugsource", "-static", "-headers",
             "-data", "-common", "-tests", "-test", "-help", "-dbg", "-fonts", "-font", "-langpack", "-i18n",
             "-l10n", "-bash-completion", "-zsh-completion", "-fish-completion", "-selinux", "-doc-html")
SKIP_STARTS = ("python3-", "python-", "perl-", "rubygem-", "golang-", "rust-", "ghc-", "nodejs-", "php-",
               "texlive-", "ocaml-", "lib", "mingw32-", "mingw64-", "kernel-", "kmod-", "akmod-", "R-",
               "google-noto-", "langpacks-", "hunspell-", "glibc-", "gstreamer1-", "vim-", "emacs-",
               "xorg-x11-", "pandoc-", "java-", "eclipse-", "gnome-shell-extension-")
LIMIT = 40
EDITION = "Debian" if DEBIAN else "Fedora" if FEDORA else "nixpkgs"


def dnf():
    return shutil.which("dnf5") or shutil.which("dnf") or "dnf5"


def search_argv(query):
    """The command that lists matching packages, one 'name<TAB>summary' per line."""
    words = query.strip().lstrip("-")
    if DEBIAN:  # "name - summary" lines; every word has to match
        return [shutil.which("apt-cache") or "apt-cache", "search", "--names-only"] + [re.escape(w) for w in words.split()]
    if FEDORA:
        return [dnf(), "repoquery", "--available", "--latest-limit=1", "--arch=x86_64,noarch,aarch64",
                "--queryformat", "%{name}\t%{summary}\n", "*%s*" % words.replace(" ", "*")]
    return [shutil.which("nix") or "nix", "--extra-experimental-features", "nix-command flakes",
            "search", "nixpkgs", "--json"] + words.split()


def wanted(name):
    return bool(name) and not name.endswith(SKIP_ENDS) and not name.startswith(SKIP_STARTS)


def _app(name, summary):
    return App("nix:" + name, name, summary or "Package from %s" % EDITION, nix=name, icon=name)


def parse_search(text, query="", limit=LIMIT):
    """Package apps from the output of search_argv, the closest matches first."""
    found, seen = [], set()
    if FEDORA:
        for line in text.splitlines():
            name, _, summary = line.partition(" - " if DEBIAN else "\t")
            name = name.strip()
            if name in seen or not wanted(name):
                continue
            seen.add(name)
            found.append(_app(name, summary.strip()))
    else:
        try:
            data = json.loads(text or "{}")
        except ValueError:
            return []
        for key, info in data.items():
            name = key.split(".", 2)[-1]  # legacyPackages.<system>.<attribute>
            if name in seen or not wanted(name):
                continue
            seen.add(name)
            found.append(_app(name, (info.get("description") or "").strip()))
    whole = query.strip().lower().replace(" ", "")

    def rank(app):
        name = app.nix.lower()
        return (0 if name == whole else 1 if name.startswith(whole) else 2, len(name), name)

    return sorted(found, key=rank)[:limit]


def present():
    """Whether this computer can search its own packages at all."""
    if DEBIAN:
        return bool(shutil.which("apt-cache"))
    return bool(shutil.which("dnf5") or shutil.which("dnf")) if FEDORA else bool(shutil.which("nix"))
