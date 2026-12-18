"""Which of the shipped national park photos is on the screen, and when it changes.

No gi imports, so it can be tested anywhere.
"""
import json
import os
import random

PERIODS = {"daily": 86400, "weekly": 7 * 86400, "monthly": 30 * 86400}


def available(folder):
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(n for n in names if n.lower().endswith((".jpg", ".jpeg", ".png")))


def pick(folder, state_file, rotate, now, choose=random.choice):
    """The photo to show: a random one the first time, then the same one until its time is up."""
    names = available(folder)
    if not names:
        return None
    try:
        with open(state_file, encoding="utf-8") as handle:
            state = json.load(handle)
        name, since = state["name"], float(state["since"])
    except (OSError, ValueError, KeyError, TypeError):
        name, since = None, 0.0
    if name not in names:
        name, since = choose(names), now
    elif rotate in PERIODS and now - since >= PERIODS[rotate]:
        name, since = names[(names.index(name) + 1) % len(names)], now
    else:
        return os.path.join(folder, name)
    os.makedirs(os.path.dirname(state_file), exist_ok=True)
    with open(state_file + ".part", "w", encoding="utf-8") as handle:
        json.dump({"name": name, "since": since}, handle)
    os.replace(state_file + ".part", state_file)
    return os.path.join(folder, name)
