"""Event nights (configs/events.yaml) and the night-time windows built on them.

A night belongs to the date it starts on: 01:30 on Nov 1 is part of the night of Oct 31. Times are
local wall-clock times in Bloomington. Calendar holds the same rules for any campus: its own time
zone and its own event nights (the demo server uses the campus's Calendar; IU data pipelines use the
module functions).
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

CALENDAR = Path(__file__).resolve().parents[2] / "configs" / "events.yaml"
LOCAL = ZoneInfo("America/Indiana/Indianapolis")
LATE_NIGHT = (time(22), time(4))
EVENT_NIGHT = (time(18), time(4))


@dataclass(frozen=True)
class Event:
    event_id: str
    name: str
    nights: tuple[date, ...]
    source: str  # where the dates come from (a public page, or "fixed date")


def load(path: Path = CALENDAR) -> list[Event]:
    events: list[Event] = []
    for entry in (yaml.safe_load(path.read_text()) or {}).get("events", []):
        event_id, nights = str(entry.get("event_id")), entry.get("nights")
        if not isinstance(nights, list) or not all(isinstance(n, date) for n in nights):
            raise ValueError(f"{event_id!r}: nights must be a list of YYYY-MM-DD")
        if not str(entry.get("source") or "").strip():
            raise ValueError(f"{event_id!r}: every entry needs a source")
        if any(e.event_id == event_id for e in events):
            raise ValueError(f"{event_id!r}: duplicate event_id")
        events.append(Event(event_id, str(entry["name"]), tuple(nights), str(entry["source"])))
    return events


@cache
def event_nights(path: Path = CALENDAR) -> frozenset[date]:
    return frozenset(night for event in load(path) for night in event.nights)


def _local(at: datetime, zone: ZoneInfo) -> datetime:
    return at.astimezone(zone).replace(tzinfo=None) if at.tzinfo else at


def _night_of(at: datetime, zone: ZoneInfo) -> date:
    at = _local(at, zone)
    return at.date() - timedelta(days=1) if at.time() < time(12) else at.date()


def _between_in(at: datetime, window: tuple[time, time], zone: ZoneInfo) -> bool:
    start, end = window
    clock = _local(at, zone).time()
    return clock >= start or clock < end


def local(at: datetime) -> datetime:
    """Naive local wall time for an aware or already-local naive datetime."""
    return _local(at, LOCAL)


def night_of(at: datetime) -> date:
    return _night_of(at, LOCAL)


def _between(at: datetime, window: tuple[time, time]) -> bool:
    return _between_in(at, window, LOCAL)


def is_late_night(at: datetime) -> bool:
    return _between(at, LATE_NIGHT)


def is_event_night(at: datetime, nights: frozenset[date] | None = None) -> bool:
    nights = event_nights() if nights is None else nights
    return _between(at, EVENT_NIGHT) and night_of(at) in nights


def high_alert(at: datetime, nights: frozenset[date] | None = None) -> bool:
    """Late night or an event night: official sources are polled twice as often."""
    return is_late_night(at) or is_event_night(at, nights)


@dataclass(frozen=True)
class Calendar:
    """One campus's clock: its time zone and its event nights, with the same windows as above."""

    zone: ZoneInfo = LOCAL
    events: tuple[Event, ...] = ()

    @classmethod
    def from_file(cls, zone: ZoneInfo, path: Path = CALENDAR) -> "Calendar":
        return cls(zone, tuple(load(path)))

    @property
    def nights(self) -> frozenset[date]:
        return frozenset(night for event in self.events for night in event.nights)

    def now(self) -> datetime:
        return datetime.now(self.zone)

    def local(self, at: datetime) -> datetime:
        return _local(at, self.zone)

    def night_of(self, at: datetime) -> date:
        return _night_of(at, self.zone)

    def is_late_night(self, at: datetime) -> bool:
        return _between_in(at, LATE_NIGHT, self.zone)

    def is_event_night(self, at: datetime, nights: frozenset[date] | None = None) -> bool:
        nights = self.nights if nights is None else nights
        return _between_in(at, EVENT_NIGHT, self.zone) and self.night_of(at) in nights

    def high_alert(self, at: datetime) -> bool:
        return self.is_late_night(at) or self.is_event_night(at)
