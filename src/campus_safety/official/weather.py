"""Which weather warnings are relayed (v22, `ipaws` sources): a pure decision per CAP item.

Only SAME event codes on the source's list are relayed; test codes never are, and codes that
describe people (child abduction, blue alert, law enforcement warning) can never be listed.
An alert must name a configured county (SAME geocode) and, when it carries a polygon, the
polygon must touch the campus service-area box. No one's location is used.
Text over the length limit is replaced by the CAP headline, word for word, with the link, and
the decision notes `too_long` for the source's health. Weather text is never rewritten.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from campus_safety.official.common import Item, too_long

DEFAULT_EVENT_CODES = frozenset({"TOR", "SVR", "SVS", "FFW", "FFS", "EWW", "SQW", "BZW"})
TEST_CODES = frozenset({"RWT", "RMT", "DMO", "NPT", "NAT"})
REFUSED_CODES = frozenset({"CAE", "BLU", "LEW"})  # describe people: never relayed


@dataclass(frozen=True)
class Decision:
    """`item` is what to relay (None: skip); `note` is the skip reason or `too_long`."""

    item: Item | None
    note: str | None = None


def allowed(item: Item, event_codes: frozenset[str] = DEFAULT_EVENT_CODES) -> Decision:
    code = (item.event_code or "").upper()
    if not code:
        return Decision(None, "no_event_code")
    if code in TEST_CODES:
        return Decision(None, "test_code")
    if code in REFUSED_CODES or code not in event_codes:
        return Decision(None, "event_not_listed")
    if not too_long(item.text):
        return Decision(item)
    if not item.headline:
        return Decision(None, "too_long")
    short = "\n\n".join(part for part in (item.headline, item.link) if part)
    if too_long(short):
        return Decision(None, "too_long")
    return Decision(replace(item, text=short), "too_long")


Point = tuple[float, float]  # (lat, lon)
Box = tuple[Point, Point]  # (south, west), (north, east): configs/campus.yaml map.service_area


def _inside_box(point: Point, box: Box) -> bool:
    (south, west), (north, east) = box
    return south <= point[0] <= north and west <= point[1] <= east


def _inside_ring(point: Point, ring: Sequence[Point]) -> bool:
    """Ray casting; points on an edge are caught by the edge test in touches()."""
    y, x = point
    inside = False
    for (y1, x1), (y2, x2) in pairwise(ring):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(p: Point, a: Point, b: Point) -> bool:
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _segments_meet(a: Point, b: Point, c: Point, d: Point) -> bool:
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and 0 not in (d1, d2, d3, d4):
        return True
    return (
        (d1 == 0 and _on_segment(a, c, d))
        or (d2 == 0 and _on_segment(b, c, d))
        or (d3 == 0 and _on_segment(c, a, b))
        or (d4 == 0 and _on_segment(d, a, b))
    )


def touches(ring: Sequence[Point], box: Box) -> bool:
    """True when the polygon and the box share any point: overlap, edge, corner or containment."""
    (south, west), (north, east) = box
    corners = [(south, west), (south, east), (north, east), (north, west)]
    if any(_inside_box(p, box) for p in ring) or any(_inside_ring(c, ring) for c in corners):
        return True
    box_edges = list(zip(corners, corners[1:] + corners[:1], strict=True))
    return any(_segments_meet(a, b, c, d) for a, b in pairwise(ring) for c, d in box_edges)


def in_area(item: Item, county_codes: frozenset[str], box: Box) -> bool:
    """A configured county is named and, when polygons are present, one touches the box."""
    if not county_codes & set(item.geocodes):
        return False
    return not item.polygons or any(touches(ring, box) for ring in item.polygons)
