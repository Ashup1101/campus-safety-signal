"""FEMA IPAWS public warnings (`ipaws`, v22): an Atom index of current alerts, each linking to
its CAP document on the same host.

The index is read with defusedxml. Each entry carries an id, a link and categories labelled
`statefips` and `event` (the SAME code). Entries are kept only for the campus's states and
listed event codes before any detail is fetched; codes that describe people are never kept.
Missing id, link or categories, or a link off the feed's host or not https, is a layout error.

IpawsSource polls the index politely (robots.txt first, honest User-Agent, conditional headers)
and fetches the CAP document of each new kept entry, at most MAX_DETAILS per poll (the rest wait
for the next poll). A detail that is already gone (403, 404, 410) is counted
`expired_before_fetch`. Each CAP alert then passes the weather policy and the area check; skips
are counted by reason, never logged with text. The first poll is the baseline.
"""

import asyncio
import hashlib
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from campus_safety import fetch
from campus_safety.lake import bronze
from campus_safety.lake.storage import Lake
from campus_safety.official import cap, weather
from campus_safety.official.alerts import SourceKind
from campus_safety.official.common import Item, LayoutError, PollingSource, error_kind

Get = Callable[..., fetch.Page]
MAX_DETAILS = 10
GONE = frozenset({403, 404, 410})

FEED_URL = "https://apps.fema.gov/IPAWSOPEN_EAS_SERVICE/rest/feed"
ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass(frozen=True)
class Entry:
    id: str
    link: str
    states: tuple[str, ...]  # state FIPS codes, "18"
    event: str  # SAME event code, "TOR"


def _same_host(link: str, feed_url: str) -> bool:
    found, feed = urlsplit(link), urlsplit(feed_url)
    return found.scheme == "https" and found.netloc.lower() == feed.netloc.lower()


def parse_index(data: bytes | str, feed_url: str = FEED_URL) -> list[Entry]:
    root = cap.safe_xml(data)
    if root.tag != f"{ATOM}feed":
        raise LayoutError("not an Atom feed")
    entries = []
    for entry in root.findall(f"{ATOM}entry"):
        found = entry.find(f"{ATOM}id")
        entry_id = (found.text or "").strip() if found is not None else ""
        link = next((li.get("href", "") for li in entry.findall(f"{ATOM}link")), "").strip()
        categories = [
            (c.get("label", ""), c.get("term", "").strip())
            for c in entry.findall(f"{ATOM}category")
        ]
        states = tuple(term for label, term in categories if label == "statefips" and term)
        events = [term.upper() for label, term in categories if label == "event" and term]
        if not entry_id or not link or not states or len(events) != 1:
            raise LayoutError("index entry without id, link or categories")
        if not _same_host(link, feed_url):
            raise LayoutError("index link off the feed's host")
        entries.append(Entry(entry_id, link, states, events[0]))
    return entries


def keep(
    entries: Iterable[Entry],
    state_fips: Sequence[str],
    event_codes: frozenset[str] = weather.DEFAULT_EVENT_CODES,
) -> list[Entry]:
    """Entries for the campus's states with a listed event code, in index order."""
    states = set(state_fips)
    wanted = event_codes - weather.TEST_CODES - weather.REFUSED_CODES
    return [e for e in entries if states & set(e.states) and e.event in wanted]


class IpawsSource(PollingSource):
    kind: SourceKind = "ipaws"

    def __init__(
        self,
        name: str,
        url: str = FEED_URL,
        *,
        state_fips: Sequence[str],
        county_codes: Sequence[str],
        service_area: weather.Box,
        event_codes: Iterable[str] = weather.DEFAULT_EVENT_CODES,
        lake: Lake | None = None,
        get: Get | None = None,
        all_clear_words: tuple[str, ...] = (cap.CANCEL,),
        **options: Any,
    ) -> None:
        super().__init__(name, all_clear_words=all_clear_words, **options)
        self.url = url
        self._states = tuple(state_fips)
        self._counties = frozenset(county_codes)
        self._box = service_area
        self._codes = frozenset(c.upper() for c in event_codes)
        self._lake, self._get = lake, get
        self._etag: str | None = None
        self._last_modified: str | None = None
        self._digest: str | None = None
        self._kept: list[Entry] = []
        self._done: set[str] | None = None  # index ids handled; None until the baseline
        self.counts: Counter[str] = Counter()  # skips by reason, for the console

    @property
    def kept(self) -> tuple[Entry, ...]:
        """Index entries for this campus in the last index read (for `sources check`)."""
        return tuple(self._kept)

    def _bronze(self, page: fetch.Page) -> None:
        if self._lake is not None:
            bronze.write(
                self._lake,
                source=self.name,
                body=page.body,
                url=page.url,
                fetched_at=page.fetched_at,
                http_status=page.status,
                run_id=bronze.new_run_id(),
                ext="xml",
            )

    async def fetch_items(self) -> list[Item] | None:
        get = self._get or fetch.polite_get
        page = await asyncio.to_thread(
            get, self.url, etag=self._etag, last_modified=self._last_modified
        )
        self._etag, self._last_modified = page.etag, page.last_modified
        self.health.checked(self._now(), page.status)
        if page.status != 304:
            self._kept = keep(parse_index(page.body, self.url), self._states, self._codes)
            digest = hashlib.sha256(page.body).hexdigest()
            if digest != self._digest:
                self._bronze(page)
            self._digest = digest
        if self._done is None:
            self._done = {entry.id for entry in self._kept}
            return []
        todo = [entry for entry in self._kept if entry.id not in self._done][:MAX_DETAILS]
        if not todo and page.status == 304:
            return None
        items = []
        for entry in todo:
            try:
                detail = await asyncio.to_thread(get, entry.link)
            except fetch.HTTPStatusError as e:
                if e.status not in GONE:
                    self.health.failed(self._now(), error_kind(e))
                    break  # the rest wait for the next poll
                self.counts["expired_before_fetch"] += 1
                self._done.add(entry.id)
                continue
            except fetch.FetchError as e:
                self.health.failed(self._now(), error_kind(e))
                break
            self._done.add(entry.id)
            self._bronze(detail)
            item = self._decide(detail.body)
            if item is not None:
                items.append(item)
        return items

    def _decide(self, body: bytes) -> Item | None:
        try:
            item = cap.parse(body)
        except LayoutError:
            self.counts["layout"] += 1
            self.health.last_error = "layout"
            return None
        if item is None:
            self.counts["not_relayed_status"] += 1
            return None
        decision = weather.allowed(item, self._codes)
        if decision.note:
            self.counts[decision.note] += 1
        if decision.item is None:
            return None
        if not weather.in_area(decision.item, self._counties, self._box):
            self.counts["outside_area"] += 1
            return None
        if decision.note == "too_long":
            self.health.last_error = "too_long"
        return decision.item
