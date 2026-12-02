"""Rate limits on public writes (v21): counts in memory, per IP on every public write route and per
account where someone is signed in. Over the limit the route answers 429 in plain words. Behind a
proxy (v23) the client address must come from the trusted proxy header, not the socket.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request

TOO_MANY = "Too many requests. Please wait a few minutes and try again."

# bucket -> (requests, seconds). ":account" buckets count per signed-in account.
RULES: dict[str, tuple[int, float]] = {
    "notes": (30, 600.0),
    "notes:account": (10, 600.0),
    "feedback": (20, 3600.0),
    "invites": (30, 3600.0),
    "invites:account": (10, 3600.0),
    "signin": (10, 3600.0),
    "hooks": (60, 60.0),
    "comments": (30, 600.0),
    "comments:account": (10, 600.0),
}


class Limiter:
    """Sliding-window counts: a key over its limit is refused until old requests age out."""

    def __init__(
        self, rules: dict[str, tuple[int, float]], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._rules, self._clock = rules, clock
        self._seen: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def allow(self, bucket: str, key: str) -> bool:
        rule = self._rules.get(bucket)
        if rule is None:
            return True
        limit, window = rule
        now, times = self._clock(), self._seen[(bucket, key)]
        while times and now - times[0] >= window:
            times.popleft()
        if len(times) >= limit:
            return False
        times.append(now)
        return True

    def check(self, bucket: str, key: str) -> None:
        if not self.allow(bucket, key):
            raise HTTPException(429, TOO_MANY)


def by_ip(bucket: str) -> Callable[[Request], None]:
    """A route dependency that limits callers by address."""

    def check(request: Request) -> None:
        limiter: Limiter = request.app.state.limiter
        limiter.check(bucket, request.client.host if request.client else "unknown")

    return check
