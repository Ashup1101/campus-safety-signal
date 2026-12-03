"""A campus's look and map area, from the campus config: brand colors (checked for readable text)
and where its map opens, where the app works, and its campus circle. Defaults are IU's values.

Brand color is identity only: live alerts stay marked by structure and words, and activity colors
are the same for every campus.
"""

import math
import re
from dataclasses import dataclass

CREAM, INK = "#f5efe3", "#1c1416"  # text on the brand color in light and dark mode
MIN_CONTRAST = 4.5  # WCAG AA for normal text
MIN_RADIUS_M, MAX_RADIUS_M = 100, 5000
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

LatLon = tuple[float, float]
Box = tuple[LatLon, LatLon]  # (south, west), (north, east)


class LookError(ValueError):
    """A look or map value is unusable; the message names the field."""


def _luminance(color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio between two #rrggbb colors."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@dataclass(frozen=True)
class Theme:
    primary: str = "#9b1c31"  # IU crimson (the IU feel, not IU's marks)
    primary_dark: str = "#e8667a"

    def public(self) -> dict[str, str]:
        return {"primary": self.primary, "primary_dark": self.primary_dark}


@dataclass(frozen=True)
class Circle:
    lat: float
    lon: float
    radius_m: int


@dataclass(frozen=True)
class MapArea:
    center: LatLon = (39.1678, -86.5245)
    view: Box = ((39.15, -86.548), (39.188, -86.495))
    service_area: Box = ((39.0, -86.8), (39.4, -86.3))
    campus: Circle = Circle(39.1702, -86.5164, 1400)

    def serves(self, lat: float, lon: float) -> bool:
        """Whether a point is inside the area where zones and area checks are accepted."""
        return _inside((lat, lon), self.service_area)

    def public(self) -> dict[str, object]:
        return {
            "center": list(self.center),
            "view": [list(self.view[0]), list(self.view[1])],
            "service_area": [list(self.service_area[0]), list(self.service_area[1])],
            "campus": {
                "lat": self.campus.lat,
                "lon": self.campus.lon,
                "radius_m": self.campus.radius_m,
            },
        }


def _inside(point: LatLon, box: Box) -> bool:
    (south, west), (north, east) = box
    return south <= point[0] <= north and west <= point[1] <= east


def _color(field: str, value: object, text: str) -> str:
    if not isinstance(value, str) or not _HEX.match(value):
        raise LookError(f"{field}: must be a color like #9b1c31")
    ratio = contrast(value, text)
    if ratio < MIN_CONTRAST:
        raise LookError(
            f"{field}: text on this color would be hard to read (contrast {ratio:.1f}:1,"
            f" needs at least {MIN_CONTRAST}:1)"
        )
    return value.lower()


def parse_theme(raw: object) -> Theme:
    if raw is None:
        return Theme()
    if not isinstance(raw, dict):
        raise LookError("theme: must be a mapping")
    for key in raw:
        if key not in ("primary", "primary_dark"):
            raise LookError(f"theme.{key}: unknown field")
    default = Theme()
    return Theme(
        primary=_color("theme.primary", raw.get("primary", default.primary), CREAM),
        primary_dark=_color(
            "theme.primary_dark", raw.get("primary_dark", default.primary_dark), INK
        ),
    )


def _number(field: str, value: object, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise LookError(f"{field}: must be a number from {low} to {high}")
    return float(value)


def _point(field: str, value: object) -> LatLon:
    if not isinstance(value, list) or len(value) != 2:
        raise LookError(f"{field}: must be [latitude, longitude]")
    return _number(f"{field}[0]", value[0], -90, 90), _number(f"{field}[1]", value[1], -180, 180)


def _box(field: str, value: object) -> Box:
    if not isinstance(value, list) or len(value) != 2:
        raise LookError(f"{field}: must be [[south, west], [north, east]]")
    south_west, north_east = _point(f"{field}[0]", value[0]), _point(f"{field}[1]", value[1])
    if not (south_west[0] < north_east[0] and south_west[1] < north_east[1]):
        raise LookError(f"{field}: south-west corner must be below and left of north-east")
    return south_west, north_east


def _circle(field: str, value: object) -> Circle:
    if not isinstance(value, dict) or set(value) != {"lat", "lon", "radius_m"}:
        raise LookError(f"{field}: must have lat, lon and radius_m")
    radius = value["radius_m"]
    if isinstance(radius, bool) or not isinstance(radius, int):
        raise LookError(f"{field}.radius_m: must be whole meters")
    if not MIN_RADIUS_M <= radius <= MAX_RADIUS_M:
        raise LookError(f"{field}.radius_m: must be {MIN_RADIUS_M} to {MAX_RADIUS_M} m")
    lat, lon = _point(field, [value["lat"], value["lon"]])
    return Circle(lat, lon, radius)


def _circle_inside(circle: Circle, box: Box) -> bool:
    lat_m = 111_320.0  # meters per degree of latitude
    lon_m = lat_m * max(0.01, math.cos(math.radians(circle.lat)))
    dlat, dlon = circle.radius_m / lat_m, circle.radius_m / lon_m
    (south, west), (north, east) = box
    return (
        south <= circle.lat - dlat
        and circle.lat + dlat <= north
        and west <= circle.lon - dlon
        and circle.lon + dlon <= east
    )


def parse_map(raw: object) -> MapArea:
    if raw is None:
        return MapArea()
    if not isinstance(raw, dict):
        raise LookError("map: must be a mapping")
    for key in raw:
        if key not in ("center", "view", "service_area", "campus"):
            raise LookError(f"map.{key}: unknown field")
    default = MapArea()
    area = MapArea(
        center=_point("map.center", raw["center"]) if "center" in raw else default.center,
        view=_box("map.view", raw["view"]) if "view" in raw else default.view,
        service_area=(
            _box("map.service_area", raw["service_area"])
            if "service_area" in raw
            else default.service_area
        ),
        campus=_circle("map.campus", raw["campus"]) if "campus" in raw else default.campus,
    )
    (vs, vw), (vn, ve) = area.view
    if not (_inside((vs, vw), area.service_area) and _inside((vn, ve), area.service_area)):
        raise LookError("map.view: must lie inside map.service_area")
    if not _inside(area.center, area.view):
        raise LookError("map.center: must lie inside map.view")
    if not _circle_inside(area.campus, area.service_area):
        raise LookError("map.campus: the circle must lie inside map.service_area")
    return area


# Busy now (v25): public places where the app shows how busy it is right now. Areas and venues
# only, never a business. A floor on size keeps an "area" from being one house or one room.
MAX_BUSY_AREAS, MAX_AREA_NAME, MAX_POLYGON_POINTS = 30, 40, 20
MIN_AREA_RADIUS_M, MAX_AREA_RADIUS_M = 50, 800
MIN_AREA_M2, MAX_AREA_M2 = 5_000.0, 2_000_000.0
_AREA_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


@dataclass(frozen=True)
class BusyArea:
    """A polygon of (lat, lon) points, or a circle (center and radius)."""

    id: str
    name: str
    polygon: tuple[LatLon, ...] = ()
    center: LatLon | None = None
    radius_m: float = 0.0


def polygon_m2(ring: tuple[LatLon, ...]) -> float:
    """Square meters inside a small (lat, lon) ring (flat-earth shoelace, fine at city size)."""
    lat0 = math.radians(sum(p[0] for p in ring) / len(ring))
    xy = [(lon * 111_320.0 * math.cos(lat0), lat * 111_320.0) for lat, lon in ring]
    twice = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1], strict=True))
    return abs(twice) / 2


def _busy_area(at: str, raw: object, box: Box) -> BusyArea:
    shapes = ({"id", "name", "polygon"}, {"id", "name", "center", "radius_m"})
    if not isinstance(raw, dict) or set(raw) not in shapes:
        raise LookError(f"{at}: must have id, name and either polygon or center and radius_m")
    area_id, name = raw["id"], raw["name"]
    if not isinstance(area_id, str) or not _AREA_ID.match(area_id):
        raise LookError(f"{at}.id: lower-case letters, digits and _ (at most 40)")
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_AREA_NAME:
        raise LookError(f"{at}.name: 1 to {MAX_AREA_NAME} characters")
    if "polygon" in raw:
        points = raw["polygon"]
        if not isinstance(points, list) or not 3 <= len(points) <= MAX_POLYGON_POINTS:
            raise LookError(f"{at}.polygon: 3 to {MAX_POLYGON_POINTS} [latitude, longitude] points")
        ring = tuple(_point(f"{at}.polygon[{i}]", p) for i, p in enumerate(points))
        if not all(_inside(p, box) for p in ring):
            raise LookError(f"{at}.polygon: every point must lie inside map.service_area")
        if not MIN_AREA_M2 <= polygon_m2(ring) <= MAX_AREA_M2:
            raise LookError(
                f"{at}.polygon: must cover {MIN_AREA_M2:,.0f} to {MAX_AREA_M2:,.0f} square meters"
            )
        return BusyArea(area_id, name.strip(), polygon=ring)
    radius = raw["radius_m"]
    if isinstance(radius, bool) or not isinstance(radius, int | float):
        raise LookError(f"{at}.radius_m: must be meters")
    if not MIN_AREA_RADIUS_M <= radius <= MAX_AREA_RADIUS_M:
        raise LookError(f"{at}.radius_m: must be {MIN_AREA_RADIUS_M} to {MAX_AREA_RADIUS_M} m")
    center = _point(f"{at}.center", raw["center"])
    if not _inside(center, box):
        raise LookError(f"{at}.center: must lie inside map.service_area")
    return BusyArea(area_id, name.strip(), center=center, radius_m=float(radius))


def parse_busy_areas(raw: object, area: MapArea) -> tuple[BusyArea, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_BUSY_AREAS:
        raise LookError(f"busy_areas: a list of at most {MAX_BUSY_AREAS} places")
    found = tuple(
        _busy_area(f"busy_areas[{i}]", entry, area.service_area) for i, entry in enumerate(raw)
    )
    ids = [a.id for a in found]
    if len(set(ids)) != len(ids):
        raise LookError("busy_areas: each id must be different")
    return found
