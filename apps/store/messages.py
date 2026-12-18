"""Turning command output into progress and plain-words errors. No GTK here."""
import re

_PLAN = re.compile(r"^(?:these (\d+) (?:paths|derivations)|this (?:path|derivation)) will be (?:fetched|built)")
_REF = re.compile(r"^(Installing|Updating|Uninstalling) (\S+)")


class Progress:
    """Follows the output of one command. `fraction` is None while the size is unknown."""

    def __init__(self, label):
        self.label = label
        self.status = label
        self.fraction = None
        self._total = 0
        self._done = 0

    def feed(self, line):
        text = line.strip()
        plan = _PLAN.match(text)
        if plan:
            self._total += int(plan.group(1) or 1)
        elif text.startswith("copying path '"):
            self._step("Downloading")
        elif text.startswith("building '"):
            self._step("Building")
        elif text.startswith("Checking for updates"):
            self._phase("Checking for updates")
        elif text.startswith("building the system configuration"):
            self._phase("Preparing")
        elif text.startswith("activating the configuration"):
            self._phase("Applying changes")
        elif text.startswith("Waiting for another HeapOS change"):
            self._phase("Waiting for another change to finish")
        else:
            ref = _REF.match(text)
            if ref:
                parts = ref.group(2).rstrip(".…").split("/")
                name = parts[1] if len(parts) > 1 else parts[0]
                self._phase("%s %s" % (ref.group(1), name))

    def _phase(self, name):
        self.status = name
        self.fraction = None

    def _step(self, verb):
        self._done += 1
        if self._total:
            done = min(self._done, self._total)
            self.status = "%s (%d of %d)" % (verb, done, self._total)
            self.fraction = done / self._total
        else:
            self.status = verb


_RULES = [
    (("no space left on device", "not enough disk space"),
     "The disk is full. Free some space and try again."),
    (("could not resolve", "couldn't resolve", "unable to download", "couldn't connect to server",
      "network is unreachable", "temporary failure in name resolution", "while pulling",
      "while fetching", "can't load uri"),
     "The download failed. Check your internet connection and try again."),
    (("no such remote", 'remote "flathub" not found'),
     "Flathub isn't set up yet. Connect to the internet, restart the computer and try again."),
    (("no package called",),
     "There is no package by this name on this version of HeapOS."),
    (("nothing matches", "no remote refs found", "can't find ref"),
     "Flathub doesn't have this app any more."),
    (("not allowed", "permission denied", "not authorized"),
     "HeapOS didn't get permission to make this change."),
]


def is_permission_error(lines):
    text = "\n".join(lines[-40:]).lower()
    return any(word in text for word in ("not allowed", "permission denied", "not authorized"))


def explain(code, lines, elevated=False):
    """Why a command failed, in words a person can act on."""
    if code is None:
        return "A program HeapOS Store needs could not be started."
    if elevated and code == 126:
        return "You closed the password prompt, so nothing was changed."
    if elevated and code == 127:
        return "HeapOS couldn't get your permission to make this change."
    recent = [line.strip() for line in lines[-120:] if line.strip()]
    text = "\n".join(recent).lower()
    for needles, message in _RULES:
        if any(needle in text for needle in needles):
            return message
    errors = [line for line in recent if line.lower().startswith("error:") and len(line) > 7]
    last = errors[-1] if errors else (recent[-1] if recent else "")
    if not last:
        return "It didn't work, and no reason was given (exit status %s)." % code
    return "It didn't work. The last message was: %s" % last[:300]
