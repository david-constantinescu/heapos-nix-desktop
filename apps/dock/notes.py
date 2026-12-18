"""Notifications kept in the calendar: read from mako's history, newest first. No gi import, so tests run anywhere."""
import json


def _value(field):
    return field.get("data") if isinstance(field, dict) else field


def parse_history(text, limit=30):
    """`makoctl history` output -> [{"id", "app", "summary", "body"}], newest first. Anything unreadable gives []."""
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
