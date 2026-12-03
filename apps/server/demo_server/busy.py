"""Busy now (v25): where students are right now, anonymously.

A consenting student's phone checks in while the app is open. The point is placed on its nearest
street block (within BLOCK_M) and inside any configured busy area, then dropped: only the place
ids and the time are kept, in memory, for WINDOW, to count distinct people. A place shows only
when at least MIN_PEOPLE are there, as a band (Busy, Very busy), never a number, never who.
Nothing here is written to the database or logs.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta

from campus_safety.geo.place import distance_to_lines

BLOCK_M = 60.0
WINDOW = timedelta(minutes=10)
MIN_PEOPLE = 5
VERY_BUSY = 15
Lines = tuple[tuple[tuple[float, float], ...], ...]  # (lon, lat) lines of one street block


@dataclass(frozen=True)
class BusyArea:
    """A public place or stretch from the campus config: a polygon of (lat, lon), or a circle."""

    id: str
    name: str
    polygon: tuple[tuple[float, float], ...] = ()
    center: tuple[float, float] | None = None
    radius_m: float = 0.0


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
