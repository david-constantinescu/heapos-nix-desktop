"""Small helpers shared by the window and the pages. No gi imports."""
import os
import subprocess

import settingslib


def run_command(argv, timeout=20):
    """(status, stdout, stderr) without ever raising. Call from a background thread."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                              timeout=timeout, env=dict(os.environ, LC_ALL="C.UTF-8"),
                              stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return 127, "", "%s is not installed" % argv[0]
    except subprocess.TimeoutExpired:
        return 124, "", "%s took too long to answer" % argv[0]
    except OSError as error:
        return 1, "", str(error)
    return done.returncode, done.stdout, done.stderr


def read_file(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def last_line(text, fallback="Something went wrong"):
    lines = [settingslib.clean_line(line) for line in text.splitlines()]
    lines = [line for line in lines if line]
    return lines[-1] if lines else fallback
