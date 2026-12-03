"""Busy now (v25): where students are right now, anonymously.

A consenting student's phone checks in while the app is open. The point is placed on its nearest
street block (within BLOCK_M) and inside any configured busy area, then dropped: only the place
ids and the time are kept, in memory, for WINDOW, to count distinct people. A place shows only
when at least MIN_PEOPLE are there, as a band (Busy, Very busy), never a number, never who.
Nothing here is written to the database or logs.
"""

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from campus_safety.geo.place import distance_to_lines
from campus_safety.official.look import BusyArea

BLOCK_M = 60.0
WINDOW = timedelta(minutes=10)
MIN_GAP = timedelta(seconds=170)  # one check-in per 3 minutes, with a little timer slack
MIN_PEOPLE = 5
VERY_BUSY = 15
REFRESH_SECONDS = 180.0  # the busy list goes out every 3 minutes (when it changed)
Lines = tuple[tuple[tuple[float, float], ...], ...]  # (lon, lat) lines of one street block


def nearest_block(blocks: Mapping[str, Lines], lat: float, lon: float) -> str | None:
    """The street block nearest to the point, if within BLOCK_M."""
    best, found = BLOCK_M, None
    for block_id, lines in blocks.items():
        meters = distance_to_lines((lon, lat), lines)
        if meters <= best:
            best, found = meters, block_id
    return found


def _inside_polygon(lat: float, lon: float, ring: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    for (y1, x1), (y2, x2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _meters(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def areas_at(areas: Iterable[BusyArea], lat: float, lon: float) -> list[str]:
    found = []
    for area in areas:
        in_polygon = bool(area.polygon) and _inside_polygon(lat, lon, area.polygon)
        in_circle = area.center is not None and _meters(area.center, (lat, lon)) <= area.radius_m
        if in_polygon or in_circle:
            found.append(area.id)
    return found


@dataclass(frozen=True)
class _Seen:
    block: str | None
    areas: tuple[str, ...]
    at: datetime


@dataclass
class PresenceTracker:
    """Each consenting student's last place (block and areas, never the point), in memory only,
    for WINDOW. One entry per account, so a person counts once wherever they check in from."""

    _seen: dict[str, _Seen] = field(default_factory=dict)

    def check_in(
        self, account: str, block: str | None, areas: Iterable[str], now: datetime
    ) -> bool:
        """Record the place; False (no change) when the last check-in was under MIN_GAP ago."""
        last = self._seen.get(account)
        if last is not None and now - last.at < MIN_GAP:
            return False
        self._seen[account] = _Seen(block, tuple(areas), now)
        return True

    def forget(self, account: str) -> None:
        self._seen.pop(account, None)

    def expire(self, now: datetime) -> None:
        for account in [a for a, seen in self._seen.items() if now - seen.at >= WINDOW]:
            del self._seen[account]

    def counts(self, now: datetime) -> tuple[Counter[str], Counter[str]]:
        """Distinct people per block and per area in the last WINDOW (server-side only)."""
        self.expire(now)
        blocks: Counter[str] = Counter()
        areas: Counter[str] = Counter()
        for seen in self._seen.values():
            if seen.block is not None:
                blocks[seen.block] += 1
            areas.update(set(seen.areas))
        return blocks, areas

    def __len__(self) -> int:
        return len(self._seen)


def band(people: int) -> str | None:
    """The word for a count: nothing under MIN_PEOPLE, never the number itself."""
    if people >= VERY_BUSY:
        return "very_busy"
    if people >= MIN_PEOPLE:
        return "busy"
    return None


@dataclass(frozen=True)
class BusyNow:
    """What may leave the server: places with a band. No counts, no people, no points."""

    blocks: dict[str, str]
    areas: dict[str, str]
    updated: datetime


def busy_now(tracker: PresenceTracker, now: datetime) -> BusyNow:
    blocks, areas = tracker.counts(now)
    return BusyNow(
        blocks={b: level for b, n in sorted(blocks.items()) if (level := band(n))},
        areas={a: level for a, n in sorted(areas.items()) if (level := band(n))},
        updated=now,
    )


def street_lines(geojson: Mapping[str, Any]) -> dict[str, Lines]:
    """Each street block's (lon, lat) lines, from the map's segment GeoJSON."""
    return {
        f["properties"]["id"]: tuple(
            tuple((float(x), float(y)) for x, y in line) for line in f["geometry"]["coordinates"]
        )
        for f in geojson["features"]
    }


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class BusyPlaces:
    """The campus's blocks and busy areas plus the tracker: a check-in's point is placed and then
    dropped here, so nothing past this object ever sees it."""

    blocks: Mapping[str, Lines]
    areas: tuple[BusyArea, ...]
    names: Mapping[str, str] = field(default_factory=dict)  # block id -> "Kirkwood Ave, 400 block"
    now: Callable[[], datetime] = _utc_now
    tracker: PresenceTracker = field(default_factory=PresenceTracker)

    def check_in(self, account: str, lat: float, lon: float) -> bool:
        block, areas = nearest_block(self.blocks, lat, lon), areas_at(self.areas, lat, lon)
        return self.tracker.check_in(account, block, areas, self.now())

    def snapshot(self) -> dict[str, Any]:
        """The busy list as it may leave the server: places with a level word, busiest first.
        Areas carry their shape so the map can draw them; nothing else (no counts, no people)."""
        found = busy_now(self.tracker, self.now())
        by_id = {a.id: a for a in self.areas}
        areas = [
            {"id": a, "name": by_id[a].name, "level": level, **shape(by_id[a])}
            for a, level in found.areas.items()
            if a in by_id
        ]
        blocks = [
            {"id": b, "name": self.names.get(b, ""), "level": level}
            for b, level in found.blocks.items()
        ]
        return {
            "blocks": sorted(blocks, key=_busiest),
            "areas": sorted(areas, key=_busiest),
            "updated": found.updated.isoformat(timespec="seconds"),
        }


def _busiest(place: dict[str, Any]) -> tuple[bool, str]:
    return place["level"] != "very_busy", str(place["name"])


def shape(area: BusyArea) -> dict[str, Any]:
    if area.polygon or area.center is None:
        return {"polygon": [list(p) for p in area.polygon]}
    lat, lon = area.center
    return {"circle": {"lat": lat, "lon": lon, "radius_m": area.radius_m}}
