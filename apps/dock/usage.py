"""How much of the Claude plan is used, and the tokens Claude Code and OpenCode went through today. No window code.

Claude is asked with the sign-in Claude Code keeps on this computer. The sign-in is only read, never renewed or
written (renewing would sign Claude Code out), and goes nowhere but to Claude. OpenCode's count comes from its own
history on this computer, whichever provider answered.
"""
import glob
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime

CLAUDE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_WINDOWS = (("five_hour", "Session"), ("seven_day", "Weekly"), ("seven_day_sonnet", "Sonnet weekly"))


class Problem(Exception):
    """Why there is no number, in words for the person."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # the sign-in must not follow an answer somewhere else


def get_json(url, token, headers=None):
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/json",
                                                   "User-Agent": "heapos-dock", **(headers or {})})
    try:
        with urllib.request.build_opener(_NoRedirects).open(request, timeout=10) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise Problem("The sign-in was not accepted. Open the program to sign in again.") from None
        if error.code == 429:
            raise Problem("Asked too often. It tries again later.") from None
        raise Problem("The service answered with error %d." % error.code) from None
    except (OSError, ValueError):
        raise Problem("Could not reach the service.") from None


def when(value):
    """A reset time as seconds since 1970, from a number (seconds or milliseconds) or an ISO date."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value / 1000 if value > 1e11 else float(value)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def windows(body, names, used_key, reset_key):
    """[(name, percent used, reset time or None)] for the windows the answer has."""
    out = []
    for key, name in names:
        entry = body.get(key) if isinstance(body, dict) else None
        if not isinstance(entry, dict):
            continue
        used = entry.get(used_key)
        if isinstance(used, (int, float)):
            out.append((name, max(0.0, min(100.0, float(used))), when(entry.get(reset_key))))
    return out


def claude_token(home, now=None):
    """The token Claude Code holds, None if Claude Code was never signed in here."""
    try:
        with open(os.path.join(home, ".claude", ".credentials.json"), encoding="utf-8") as handle:
            oauth = json.load(handle).get("claudeAiOauth") or {}
    except (OSError, ValueError, AttributeError):
        return None
    token = oauth.get("accessToken")
    expires = when(oauth.get("expiresAt"))
    if token and expires and expires < (now or time.time()):
        raise Problem("The sign-in has run out. Use Claude Code once and it renews itself.")
    return token or None


def claude(home, fetch=get_json):
    token = claude_token(home)
    if not token:
        raise Problem("Not signed in. Open Claude Code and sign in.")
    body = fetch(CLAUDE_URL, token, {"anthropic-beta": "oauth-2025-04-20"})
    out = windows(body, CLAUDE_WINDOWS, "utilization", "resets_at")
    return out + scoped_windows(body)


def scoped_windows(body):
    """Weekly limits that belong to one model (Fable and the like), which the answer lists apart."""
    out = []
    for entry in (body.get("limits") or []) if isinstance(body, dict) else []:
        try:
            if entry["kind"] == "weekly_scoped":
                name = entry["scope"]["model"]["display_name"]
                out.append((name + " weekly", max(0.0, min(100.0, float(entry["percent"]))), when(entry.get("resets_at"))))
        except (KeyError, TypeError, ValueError):
            continue
    extra = body.get("extra_usage") if isinstance(body, dict) else None
    if isinstance(extra, dict) and extra.get("is_enabled") and extra.get("monthly_limit"):
        share = 100.0 * float(extra.get("used_credits") or 0) / float(extra["monthly_limit"])
        out.append(("Extra usage", max(0.0, min(100.0, share)), None))
    return out


def claude_entries(home, since):
    """(time, tokens) of every answer in Claude Code's own session logs."""
    found = {}  # one answer is written once per part: the fullest count wins
    for path in glob.iglob(os.path.join(home, ".claude", "projects", "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(path) < since:
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if '"usage"' not in line:
                        continue
                    try:
                        entry = json.loads(line)
                        message = entry["message"]
                        used = message["usage"]
                        key = (message.get("id"), entry.get("requestId"))
                        at = when(entry["timestamp"])
                        tokens = sum(int(used.get(k) or 0) for k in (
                            "input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                    except (ValueError, KeyError, TypeError, AttributeError):
                        continue
                    if at and at >= since and tokens >= found.get(key, (0, -1))[1]:
                        found[key] = (at, tokens)
        except OSError:
            continue
    yield from found.values()


def opencode_entries(home, since):
    """(time, tokens) of every answer in OpenCode's own history, whichever service gave it."""
    database = os.path.join(home, ".local", "share", "opencode", "opencode.db")
    if not os.path.exists(database):
        return
    try:
        link = sqlite3.connect("file:%s?mode=ro" % database, uri=True, timeout=2)
        try:
            rows = link.execute("select time_created, data from session_message "
                                "where type = 'assistant' and time_created >= ?", (int(since * 1000),)).fetchall()
        finally:
            link.close()
    except sqlite3.Error:
        return
    for created, data in rows:
        try:
            entry = json.loads(data)
            used = entry.get("tokens") or {}
            cache = used.get("cache") or {}
            tokens = sum(int(v or 0) for v in (used.get("input"), used.get("output"), used.get("reasoning"),
                                               cache.get("read"), cache.get("write")))
            yield created / 1000, tokens
        except (ValueError, TypeError, AttributeError):
            continue


def midnight(now=None):
    return datetime.fromtimestamp(now or time.time()).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def today(entries, home, now=None):
    start = midnight(now)
    return sum(tokens for at, tokens in entries(home, start) if at >= start)


def amount(tokens):
    """As OpenCode writes it: 8, 132.2k, 4.1M."""
    if tokens >= 1_000_000:
        return "%.1fM" % (tokens / 1_000_000)
    if tokens >= 1000:
        return "%.1fk" % (tokens / 1000)
    return "%d" % tokens


def present(home):
    """Whether either program has been used here (otherwise the dock shows nothing)."""
    return (os.path.exists(os.path.join(home, ".claude", ".credentials.json"))
            or os.path.exists(os.path.join(home, ".local", "share", "opencode", "opencode.db")))


def last_path(home):
    return os.path.join(home, ".cache", "heap", "usage.json")


def remember(home, found, now=None):
    try:
        os.makedirs(os.path.dirname(last_path(home)), exist_ok=True)
        with open(last_path(home), "w", encoding="utf-8") as handle:
            json.dump({"at": now or time.time(), "windows": found}, handle)
    except OSError:
        pass  # only a convenience


def recall(home, now=None):
    """(windows, when they were read) from the last answer. A limit whose reset time has passed is left out:
    the plan is shared with other computers, so what has been used since is not known."""
    now = now or time.time()
    try:
        with open(last_path(home), encoding="utf-8") as handle:
            kept = json.load(handle)
        return ([(name, used, reset) for name, used, reset in kept["windows"] if not reset or reset > now],
                float(kept["at"]))
    except (OSError, ValueError, KeyError, TypeError):
        return [], None


def read(home):
    """{"windows": the plan's limits, "problem": why there are none, "claude": tokens today, "opencode": tokens today}."""
    out = {"windows": [], "problem": None, "as_of": None}
    try:
        out["windows"] = claude(home)
        if not out["windows"]:
            out["problem"] = "Claude sent no limits."
        else:
            remember(home, out["windows"])
    except Problem as problem:
        out["problem"] = str(problem)
    except Exception:  # an answer of a new shape must not stop the bar
        out["problem"] = "The answer could not be read."
    if not out["windows"]:  # the sign-in runs out after some hours unused: keep showing what was last read
        out["windows"], out["as_of"] = recall(home)
    for name, entries in (("claude", claude_entries), ("opencode", opencode_entries)):
        try:
            out[name] = today(entries, home)
        except Exception:
            out[name] = 0
    return out


def short(result):
    """What the bar says: the session's share, or a dash."""
    return next(("%d%%" % round(used) for name, used, _reset in result["windows"] if name == "Session"), "–")


def resets(at, now=None):
    if not at:
        return ""
    minutes = max(0, int((at - (now or time.time())) // 60))
    if minutes >= 48 * 60:
        return "resets in %d days" % (minutes // (24 * 60))
    if minutes >= 60:
        return "resets in %d h %d min" % (minutes // 60, minutes % 60)
    return "resets in %d min" % minutes
