"""FEMA IPAWS public warnings (`ipaws`, v22): an Atom index of current alerts, each linking to
its CAP document on the same host.

The index is read with defusedxml. Each entry carries an id, a link and categories labelled
`statefips` and `event` (the SAME code). Entries are kept only for the campus's states and
listed event codes before any detail is fetched; codes that describe people are never kept.
Missing id, link or categories, or a link off the feed's host or not https, is a layout error.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from campus_safety.official import cap, weather
from campus_safety.official.common import LayoutError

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
