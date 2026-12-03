"""Rules every official alert adapter shares: health for the console, text clean-up and the length
limit, and the first-poll baseline with dedupe on (source, external id).

Text is relayed exactly as sent; the only change is removing NUL and other control characters
(newline and tab stay). Text over MAX_TEXT_CHARS is not relayed at all.
"""

import asyncio
import logging
import re
import unicodedata
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser

from campus_safety import events, fetch
from campus_safety.official.alerts import Category, OfficialAlert, SourceKind

MAX_TEXT_CHARS = 4000
INTERVAL_SECONDS = 60.0
HIGH_ALERT_INTERVAL_SECONDS = 30.0  # late nights and event nights, as for IU's page

log = logging.getLogger(__name__)
_KEEP = {"\n", "\t"}


class LayoutError(ValueError):
    """The input no longer has the shape we know; never guess at a changed layout."""


class MissingSecretError(RuntimeError):
    """A secret's environment variable is not set (the message names the variable only)."""


class TooLongError(ValueError):
    """Alert text over MAX_TEXT_CHARS; it is not relayed."""


@dataclass
class Health:
    """What the console shows about a source: when it last checked, the HTTP status, when it last
    had something new, and the last error kind (never alert text). last_ok and failures (in a row,
    since failing_since) give the source state: Fresh, Error, Late or Down."""

    last_checked: datetime | None = None
    last_status: int | None = None
    last_changed: datetime | None = None
    last_error: str | None = None
    last_ok: datetime | None = None
    failures: int = 0
    failing_since: datetime | None = None
    started: datetime | None = None  # when the source began; a source that never answers goes Late

    def as_dict(self) -> dict[str, object]:
        def stamp(at: datetime | None) -> str | None:
            return at.isoformat() if at else None

        return {
            "last_checked": stamp(self.last_checked),
            "last_status": self.last_status,
            "last_changed": stamp(self.last_changed),
            "last_error": self.last_error,
        }

    def checked(self, at: datetime, status: int | None = None) -> None:
        self.last_checked, self.last_status, self.last_error = at, status, None
        self.last_ok, self.failures, self.failing_since = at, 0, None

    def failed(self, at: datetime, kind: str) -> None:
        self.last_checked, self.last_error = at, kind
        if self.failures == 0:
            self.failing_since = at
        self.failures += 1


LATE_AFTER, DOWN_AFTER, DOWN_FAILURES = (
    3,
    10,
    3,
)  # intervals without a good check; failures in a row


def source_state(
    health: Health, interval_seconds: float, now: datetime, polled: bool = True
) -> tuple[str, datetime | None]:
    """The console's word for a running source, and since when: Down (3 failures in a row, or no
    good check for 10 intervals), Late (no good check for 3 intervals), Error (a recent failure),
    else Fresh. Webhooks are never Late or Down: nothing is polled, so silence is normal."""
    if polled and health.failures >= DOWN_FAILURES:
        return "Down", health.failing_since
    reference = health.last_ok or health.started
    if polled and reference is not None:
        quiet = (now - reference).total_seconds()
        if quiet >= DOWN_AFTER * interval_seconds:
            return "Down", reference
        if quiet >= LATE_AFTER * interval_seconds:
            return "Late", reference
    if health.last_error:
        return "Error", health.failing_since or health.last_checked
    return "Fresh", health.last_ok


def clean_text(text: str) -> str:
    """The text with NUL and control characters removed, except newline and tab."""
    return "".join(c for c in text if c in _KEEP or unicodedata.category(c) != "Cc")


_BLOCKS = frozenset({"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol"})
_HIDDEN = frozenset({"script", "style", "head", "title"})


class _PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN:
            self._hidden += 1
        elif tag in _BLOCKS or tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """HTML reduced to its words: tags dropped, block tags become line breaks, spaces within a
    line collapsed, at most one blank line in a row. Scripts and styles are dropped."""
    parser = _PlainText()
    parser.feed(html)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def too_long(text: str) -> bool:
    return len(text) > MAX_TEXT_CHARS


def relay_text(text: str) -> str:
    """Cleaned text ready to relay; raises TooLongError over the limit."""
    cleaned = clean_text(text)
    if too_long(cleaned):
        raise TooLongError(f"{len(cleaned)} characters")
    return cleaned


def error_kind(error: Exception) -> str:
    """The health error word for a failed poll (never the message, which may hold page text)."""
    if isinstance(error, fetch.RobotsDisallowedError):
        return "robots_blocked"
    if isinstance(error, fetch.FetchError):
        return "fetch"
    if isinstance(error, LayoutError):
        return "layout"
    if isinstance(error, TooLongError):
        return "too_long"
    if isinstance(error, MissingSecretError):
        return "missing_secret"
    return "error"


@dataclass(frozen=True)
class Item:
    """One alert as a connector read it, before it becomes an OfficialAlert."""

    external_id: str
    text: str  # as sent; cleaned and length-checked by to_alert
    sent_at: datetime | None
    status: str  # the source's own word (CAP severity or "Cancel", a vendor's status field)
    exercise: bool = False  # the source marks it as an exercise or test: test accounts only
    link: str | None = None
    # Weather warnings (CAP from IPAWS, v22); None or empty for every other source.
    expires: datetime | None = None
    references: tuple[str, ...] = ()  # identifiers of earlier messages this one updates or cancels
    event: str | None = None  # "Tornado Warning"
    event_code: str | None = None  # SAME code, "TOR"
    sender_name: str | None = None  # "NWS Indianapolis IN"
    headline: str | None = None
    polygons: tuple[tuple[tuple[float, float], ...], ...] = ()  # (lat, lon) rings
    geocodes: tuple[str, ...] = ()  # SAME county codes, "018105"


def to_alert(
    item: Item,
    *,
    source: str,
    kind: SourceKind,
    all_clear_words: tuple[str, ...],
    test_only: bool = False,
    category: Category = "emergency",
) -> OfficialAlert:
    """The OfficialAlert for an item (text cleaned, never rewritten). Exercises and test-only
    sources use the drill verification, which reaches test accounts only. Raises TooLongError."""
    return OfficialAlert(
        source=source,
        kind=kind,
        text=relay_text(item.text),
        verification="drill" if item.exercise or test_only else "official",
        official_at=item.sent_at,
        status=item.status,
        external_id=item.external_id,
        link=item.link,
        all_clear_words=all_clear_words,
        category=category,
        event=item.event,
        sender_name=item.sender_name,
        expires_at=item.expires,
        references=item.references,
        polygons=item.polygons,
    )


class Baseline:
    """The first successful poll records what is already there and returns nothing; later polls
    return only external ids never seen before for this source, in the order given."""

    def __init__(self, source: str) -> None:
        self.source = source
        self._seen: set[tuple[str, str]] | None = None

    @property
    def taken(self) -> bool:
        return self._seen is not None

    def new(self, ids: Iterable[str]) -> list[str]:
        keys = [(self.source, i) for i in ids]
        if self._seen is None:
            self._seen = set(keys)
            return []
        fresh = []
        for key in keys:
            if key not in self._seen:
                self._seen.add(key)
                fresh.append(key[1])
        return fresh


Sleep = Callable[[float], Awaitable[None]]
Now = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class PollingSource:
    """A source read on a timer (feeds, vendor APIs, inboxes). Subclasses implement fetch_items;
    this class takes the baseline, dedupes, turns items into OfficialAlerts (oldest first) and
    keeps health. A failed poll is recorded by kind and retried on the next interval."""

    kind: SourceKind

    def __init__(
        self,
        name: str,
        *,
        interval_seconds: float = INTERVAL_SECONDS,
        all_clear_words: tuple[str, ...] = (),
        test_only: bool = False,
        category: Category = "emergency",
        sleep: Sleep = asyncio.sleep,
        now: Now = _utc_now,
        calendar: events.Calendar | None = None,
    ) -> None:
        self.name = name
        self._calendar = calendar  # the campus's late nights and event nights (IU's when None)
        self.all_clear_words, self.test_only = all_clear_words, test_only
        self.category: Category = category
        self._interval = interval_seconds
        self._sleep, self._now = sleep, now
        self._baseline = Baseline(name)
        self.health = Health(started=now())

    async def fetch_items(self) -> list[Item] | None:
        """Everything the source lists now, or None when it reports no change."""
        raise NotImplementedError

    async def after_relay(self, items: list[Item]) -> None:
        """Called once the poll's new items are handled (an inbox marks them seen)."""

    def interval(self) -> float:
        high = self._calendar.high_alert if self._calendar else events.high_alert
        if high(self._now()):
            return min(HIGH_ALERT_INTERVAL_SECONDS, self._interval)
        return self._interval

    async def poll(self) -> list[OfficialAlert]:
        """One poll: new alerts, oldest first (none on the first successful poll)."""
        items = await self.fetch_items()
        if items is None:
            return []
        fresh = set(self._baseline.new(item.external_id for item in items))
        new: dict[str, Item] = {}
        for item in items:
            if item.external_id in fresh:
                new.setdefault(item.external_id, item)
        alerts = []
        for item in new.values():
            try:
                alerts.append(
                    to_alert(
                        item,
                        source=self.name,
                        kind=self.kind,
                        all_clear_words=self.all_clear_words,
                        test_only=self.test_only,
                        category=self.category,
                    )
                )
            except TooLongError:
                self.health.last_error = "too_long"
        if new:
            self.health.last_changed = self.health.last_checked or self._now()
        await self.after_relay(items)
        floor = datetime.min.replace(tzinfo=UTC)
        return sorted(alerts, key=lambda a: a.official_at or floor)

    async def alerts(self) -> AsyncIterator[OfficialAlert]:
        while True:
            try:
                for alert in await self.poll():
                    yield alert
            except Exception as e:  # one bad poll never stops the source
                kind = error_kind(e)
                self.health.failed(self._now(), kind)
                log.warning("%s poll failed: %s", self.name, kind)
            await self._sleep(self.interval())
