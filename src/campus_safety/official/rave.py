"""IU's public alert feed (emergency.iu.edu/rave): every IU Notify alert with campus, status,
text, and time sent. The first real OfficialAlertSource.

Polled every 60 s (30 s in high-alert windows) with an honest User-Agent after a robots.txt check,
conditional headers when the server offers them, and dedupe on (campus, time sent, text hash). The
first poll only records what is already there; later polls relay new alerts verbatim. Changed
pages are kept in bronze. Logs carry counts only.
"""

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from campus_safety import events, fetch
from campus_safety.lake import bronze
from campus_safety.lake.storage import Lake
from campus_safety.official.alerts import Category, OfficialAlert, SourceKind
from campus_safety.official.common import Health, LayoutError

URL = "https://emergency.iu.edu/rave/index.html"
SOURCE = "iu_rave_feed"
BLOOMINGTON = "IU Bloomington"
INTERVAL_SECONDS = 60.0
HIGH_ALERT_INTERVAL_SECONDS = 30.0
_COLUMNS = ("Campus", "Status", "Description", "Created Date")
_SENT = "%b %d, %Y %I:%M %p"

log = logging.getLogger(__name__)


class FeedLayoutError(LayoutError):
    """The page no longer has the table we know; never guess at a changed layout."""


@dataclass(frozen=True)
class RaveAlert:
    campus: str
    status: str
    text: str
    sent_at: datetime  # aware, minute precision as published

    @property
    def key(self) -> tuple[str, datetime, str]:
        return self.campus, self.sent_at, hashlib.sha256(self.text.encode()).hexdigest()[:16]


class _Table(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, str]] = []
        self._row: dict[str, str] | None = None
        self._cell: str | None = None
        self._text: list[str] = []
        self.in_feed = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if tag == "table" and "rave-feed-results" in (found.get("class") or ""):
            self.in_feed = True
        elif self.in_feed and tag == "tr":
            self._row = {}
        elif self._row is not None and tag == "td":
            self._cell, self._text = found.get("data-label") or "", []

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._row is not None and self._cell is not None:
            self._row[self._cell] = " ".join("".join(self._text).split())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
        elif tag == "table" and self.in_feed:
            self.in_feed = False

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._text.append(data)


def parse_feed(html: str, zone: ZoneInfo = events.LOCAL) -> list[RaveAlert]:
    table = _Table()
    table.feed(html)
    alerts = []
    for index, row in enumerate(table.rows):
        if tuple(row) != _COLUMNS:
            raise FeedLayoutError(f"row {index}: columns {sorted(row)}")
        try:
            sent = datetime.strptime(row["Created Date"], _SENT)
        except ValueError as e:
            raise FeedLayoutError(f"row {index}: unreadable Created Date") from e
        alerts.append(
            RaveAlert(
                campus=row["Campus"],
                status=row["Status"],
                text=row["Description"],
                sent_at=sent.replace(tzinfo=zone),
            )
        )
    if not alerts:
        raise FeedLayoutError("no alert rows")
    return alerts


Get = Callable[..., fetch.Page]


class RaveFeedSource:
    kind: SourceKind = "web_page"

    def __init__(
        self,
        campus: str = BLOOMINGTON,
        lake: Lake | None = None,
        *,
        name: str = SOURCE,
        url: str = URL,
        interval_seconds: float = INTERVAL_SECONDS,
        all_clear_words: tuple[str, ...] = ("Normal",),
        test_only: bool = False,
        calendar: events.Calendar | None = None,
        category: Category = "emergency",
        get: Get | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.name, self.url, self.campus = name, url, campus
        self._interval = interval_seconds
        self.all_clear_words, self.test_only = all_clear_words, test_only
        self._calendar = calendar  # the page shows local times in the campus's time zone
        self.category: Category = category
        self._lake = lake
        self._get = get
        self._sleep = sleep
        self._now = now
        self._seen: set[tuple[str, datetime, str]] | None = None
        self._etag: str | None = None
        self._last_modified: str | None = None
        self.health = Health()

    def record_error(self, error: Exception) -> None:
        self.health.last_checked, self.health.last_error = self._now(), type(error).__name__

    def interval(self) -> float:
        high = (self._calendar.high_alert if self._calendar else events.high_alert)(self._now())
        return min(HIGH_ALERT_INTERVAL_SECONDS, self._interval) if high else self._interval

    async def poll(self) -> list[OfficialAlert]:
        """One poll: new alerts for this campus, oldest first (none on the first poll)."""
        get = self._get or fetch.polite_get
        page = await asyncio.to_thread(
            get, self.url, etag=self._etag, last_modified=self._last_modified
        )
        self._etag, self._last_modified = page.etag, page.last_modified
        checked = self._now()
        self.health.last_checked, self.health.last_status = checked, page.status
        self.health.last_error = None
        if page.status == 304:
            return []
        zone = self._calendar.zone if self._calendar else events.LOCAL
        found = parse_feed(page.body.decode("utf-8", errors="replace"), zone)
        first = self._seen is None
        seen = self._seen if self._seen is not None else set()
        new = [alert for alert in found if alert.key not in seen]
        if new:
            self.health.last_changed = checked
        seen.update(alert.key for alert in found)
        self._seen = seen
        if new and self._lake is not None:
            bronze.write(
                self._lake,
                source=self.name,
                body=page.body,
                url=self.url,
                fetched_at=page.fetched_at,
                http_status=page.status,
                run_id=bronze.new_run_id(),
                ext="html",
            )
        if first:
            return []
        relay = sorted((a for a in new if a.campus == self.campus), key=lambda a: a.sent_at)
        return [
            OfficialAlert(
                source=self.name,
                kind=self.kind,
                text=alert.text,
                verification="drill" if self.test_only else "official",
                official_at=alert.sent_at,
                status=alert.status,
                external_id=alert.key[2],
                link=self.url,
                all_clear_words=self.all_clear_words,
                category=self.category,
            )
            for alert in relay
        ]

    async def alerts(self) -> AsyncIterator[OfficialAlert]:
        while True:
            try:
                for alert in await self.poll():
                    yield alert
            except (fetch.FetchError, FeedLayoutError) as e:
                self.record_error(e)
                log.warning("%s poll failed: %s", self.name, type(e).__name__)
            await self._sleep(self.interval())
