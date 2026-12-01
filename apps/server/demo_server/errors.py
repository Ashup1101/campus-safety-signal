"""Recent server errors by kind for the console Health tab (v21): the exception's class name and
when it last happened, counted over 24 hours in memory. Never the message, request or any person.
"""

from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Any

WINDOW = timedelta(hours=24)


class ErrorCounts:
    def __init__(self) -> None:
        self._seen: dict[str, deque[datetime]] = defaultdict(deque)

    def record(self, kind: str, at: datetime) -> None:
        self._seen[kind[:60]].append(at)

    def recent(self, now: datetime) -> list[dict[str, Any]]:
        """Kinds seen in the last 24 h, most frequent first: kind, count, last time."""
        found = []
        for kind, times in self._seen.items():
            while times and now - times[0] > WINDOW:
                times.popleft()
            if times:
                found.append({"kind": kind, "count": len(times), "last": times[-1].isoformat()})
        return sorted(found, key=lambda k: (-k["count"], k["kind"]))
