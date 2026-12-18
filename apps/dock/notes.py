"""Notifications kept in the calendar: read from mako's history, newest first. No gi import, so tests run anywhere."""
import json


def _value(field):
    return field.get("data") if isinstance(field, dict) else field


def parse_history(text, limit=30):
    """`makoctl history` output -> [{"id", "app", "summary", "body"}], newest first. Anything unreadable gives []."""
    if text.lstrip().startswith("Notification "):
        return _parse_text(text, limit)
    try:
        data = json.loads(text)
    except ValueError:
        return []
    items = data.get("data", []) if isinstance(data, dict) else data
    if items and isinstance(items[0], list):
        items = items[0]
    notes = []
    for item in items:
        if not isinstance(item, dict):
            continue
        summary = str(_value(item.get("summary")) or "").strip()
        body = str(_value(item.get("body")) or "").strip()
        if not summary and not body:
            continue
        notes.append({"id": _value(item.get("id")), "app": str(_value(item.get("app-name")) or ""),
                      "summary": summary, "body": body})
    notes.sort(key=lambda n: n["id"] if isinstance(n["id"], int) else 0, reverse=True)
    return notes[:limit]


def _parse_text(text, limit):
    """mako's own plain listing: "Notification 3: Summary" followed by indented "App name: x" lines."""
    notes = []
    for line in text.splitlines():
        if line.startswith("Notification "):
            head, _, summary = line.partition(": ")
            try:
                ident = int(head.split()[1])
            except (IndexError, ValueError):
                ident = 0
            notes.append({"id": ident, "app": "", "summary": summary.strip(), "body": ""})
        elif notes and line.strip().startswith("App name:"):
            notes[-1]["app"] = line.split(":", 1)[1].strip()
    notes = [n for n in notes if n["summary"] or n["app"]]
    notes.sort(key=lambda n: n["id"], reverse=True)
    return notes[:limit]
