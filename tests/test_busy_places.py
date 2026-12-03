"""Busy now (v25 Task 2): a point lands on its nearest block within 60 m and inside configured
areas. Made-up places."""

from campus_safety.busy import areas_at, nearest_block
from campus_safety.official.look import BusyArea

BLOCKS = {
    "kirkwood_400": (((-86.5310, 39.16655), (-86.5280, 39.16655)),),
    "third_400": (((-86.5310, 39.16450), (-86.5280, 39.16450)),),
}
STADIUM = BusyArea("stadium", "Made-up Stadium", center=(39.1810, -86.5250), radius_m=300)
STRIP = BusyArea(
    "strip",
    "Made-up strip",
    polygon=((39.1660, -86.5320), (39.1672, -86.5320), (39.1672, -86.5270), (39.1660, -86.5270)),
)


def test_a_point_lands_on_the_nearest_block_within_60_metres() -> None:
    assert nearest_block(BLOCKS, 39.16660, -86.5295) == "kirkwood_400"  # about 5 m away
    assert nearest_block(BLOCKS, 39.16455, -86.5295) == "third_400"
    assert nearest_block(BLOCKS, 39.17000, -86.5295) is None  # about 380 m from both


def test_areas_by_polygon_and_by_circle() -> None:
    assert areas_at([STADIUM, STRIP], 39.1665, -86.5295) == ["strip"]
    assert areas_at([STADIUM, STRIP], 39.1812, -86.5248) == ["stadium"]
    assert areas_at([STADIUM, STRIP], 39.1700, -86.5100) == []


# Task 3: busy areas in the campus config.

import pytest  # noqa: E402

from campus_safety.official import campus  # noqa: E402
from campus_safety.official.look import LookError, MapArea, parse_busy_areas  # noqa: E402

SQUARE = [[39.1660, -86.5320], [39.1672, -86.5320], [39.1672, -86.5270], [39.1660, -86.5270]]


def test_the_real_config_loads_its_busy_areas() -> None:
    config = campus.load()
    assert 1 <= len(config.busy_areas) <= 30
    assert all(a.polygon or a.radius_m >= 50 for a in config.busy_areas)
    assert "busy_areas" not in config.public()  # shapes go out with the busy list, not up front


def test_polygon_and_circle_areas_parse() -> None:
    found = parse_busy_areas(
        [
            {"id": "strip", "name": " Made-up strip ", "polygon": SQUARE},
            {"id": "field", "name": "Made-up field", "center": [39.18, -86.525], "radius_m": 200},
        ],
        MapArea(),
    )
    assert [a.id for a in found] == ["strip", "field"]
    assert found[0].name == "Made-up strip" and len(found[0].polygon) == 4
    assert found[1].center == (39.18, -86.525) and found[1].radius_m == 200


@pytest.mark.parametrize(
    ("entry", "words"),
    [
        ({"id": "x", "name": "X", "center": [39.18, -86.52], "radius_m": 20}, "50 to 800"),
        ({"id": "x", "name": "X", "center": [41.0, -86.52], "radius_m": 100}, "service_area"),
        (
            {
                "id": "x",
                "name": "X",
                "polygon": [[39.17, -86.52], [39.1701, -86.52], [39.17, -86.5199]],
            },
            "square meters",
        ),
        ({"id": "x", "name": "X", "polygon": [[39.17, -86.52], [39.18, -86.52]]}, "3 to 20"),
        ({"id": "Bad Id", "name": "X", "center": [39.18, -86.52], "radius_m": 100}, ".id"),
        ({"id": "x", "name": "", "center": [39.18, -86.52], "radius_m": 100}, ".name"),
        ({"id": "x", "name": "X", "center": [39.18, -86.52]}, "either polygon"),
        ({"id": "x", "name": "X", "polygon": SQUARE, "center": [39.18, -86.52]}, "either polygon"),
    ],
)
def test_bad_areas_are_refused_naming_the_field(entry: dict[str, object], words: str) -> None:
    with pytest.raises(LookError, match=words):
        parse_busy_areas([entry], MapArea())


def test_ids_differ_and_the_list_is_capped() -> None:
    circle = {"name": "X", "center": [39.18, -86.52], "radius_m": 100}
    with pytest.raises(LookError, match="different"):
        parse_busy_areas([{"id": "a", **circle}, {"id": "a", **circle}], MapArea())
    with pytest.raises(LookError, match="at most 30"):
        parse_busy_areas([{"id": f"a{i}", **circle} for i in range(31)], MapArea())


def test_the_campus_loader_names_a_bad_area() -> None:
    data = {
        "id": "x",
        "name": "X",
        "short_name": "X",
        "timezone": "America/Indiana/Indianapolis",
        "busy_areas": [{"id": "x", "name": "X", "center": [39.18, -86.52], "radius_m": 5}],
    }
    with pytest.raises(campus.CampusConfigError, match=r"busy_areas\[0\]\.radius_m"):
        campus.parse(data)


# Tasks 4 and 5: the presence tracker and the 5-person rule.

from datetime import UTC, datetime, timedelta  # noqa: E402

from campus_safety.busy import PresenceTracker, band, busy_now  # noqa: E402

T0 = datetime(2026, 12, 5, 23, 0, tzinfo=UTC)


def crowd(tracker: PresenceTracker, people: int, block: str, areas: tuple[str, ...] = ()) -> None:
    for i in range(people):
        assert tracker.check_in(f"{block}-{i}", block, areas, T0)


def test_one_entry_per_person_and_one_check_in_per_three_minutes() -> None:
    tracker = PresenceTracker()
    assert tracker.check_in("acct-1", "kirkwood_400", ["strip"], T0)
    assert not tracker.check_in("acct-1", "third_400", [], T0 + timedelta(minutes=1))
    assert tracker.check_in("acct-1", "third_400", [], T0 + timedelta(minutes=3))
    blocks, areas = tracker.counts(T0 + timedelta(minutes=3))
    assert blocks == {"third_400": 1} and not areas  # moved: counted once, at the new place
    assert len(tracker) == 1


def test_places_are_forgotten_after_ten_minutes_or_on_withdraw() -> None:
    tracker = PresenceTracker()
    tracker.check_in("acct-1", "kirkwood_400", [], T0)
    tracker.check_in("acct-2", "kirkwood_400", [], T0 + timedelta(minutes=5))
    assert tracker.counts(T0 + timedelta(minutes=10))[0] == {"kirkwood_400": 1}
    tracker.forget("acct-2")
    assert len(tracker) == 0
    tracker.forget("never-seen")  # harmless


def test_bands_not_numbers() -> None:
    assert [band(n) for n in (0, 1, 4, 5, 14, 15, 200)] == [
        None,
        None,
        None,
        "busy",
        "busy",
        "very_busy",
        "very_busy",
    ]


def test_a_lone_person_or_four_people_never_show() -> None:
    tracker = PresenceTracker()
    tracker.check_in("only-one", "elm_100", ["park"], T0)
    crowd(tracker, 4, "oak_200", ("field",))
    now = busy_now(tracker, T0)
    assert now.blocks == {} and now.areas == {}


def test_five_show_as_busy_and_fifteen_as_very_busy_with_no_ids() -> None:
    tracker = PresenceTracker()
    crowd(tracker, 5, "oak_200", ("field",))
    crowd(tracker, 15, "kirkwood_400", ("strip",))
    now = busy_now(tracker, T0)
    assert now.blocks == {"kirkwood_400": "very_busy", "oak_200": "busy"}
    assert now.areas == {"field": "busy", "strip": "very_busy"}
    assert "kirkwood_400-0" not in repr(now) and "oak_200-0" not in repr(now)
    assert busy_now(tracker, T0 + timedelta(minutes=10)).blocks == {}  # all expired
