"""Remembers what was opened, so it ranks higher next time."""
import json
import math
import os
import time

HALF_LIFE = 10 * 24 * 3600.0
MAX_ITEMS = 300
MAX_BOOST = 30.0


class Usage:
    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        self.items = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for key, value in data.items():
                self.items[key] = (float(value[0]), float(value[1]))
        except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError):
            self.items = {}

    def _value(self, key, now):
        if key not in self.items:
            return 0.0
        value, last = self.items[key]
        return value * 0.5 ** (max(0.0, now - last) / HALF_LIFE)

    def boost(self, key):
        value = self._value(key, self.clock())
        return min(MAX_BOOST, 14.0 * math.log2(1.0 + value)) if value > 0.05 else 0.0

    def top(self, limit):
        """Keys, most used lately first."""
        now = self.clock()
        keys = [k for k in self.items if self._value(k, now) > 0.05]
        keys.sort(key=lambda k: self._value(k, now), reverse=True)
        return keys[:limit]

    def record(self, key):
        now = self.clock()
        self.items[key] = (self._value(key, now) + 1.0, now)
        if len(self.items) > MAX_ITEMS:
            for old in sorted(self.items, key=lambda k: self._value(k, now))[:-MAX_ITEMS]:
                del self.items[old]
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.items, f)
            os.replace(tmp, self.path)
        except OSError:
            pass  # a full or read-only disk only costs the ranking memory
