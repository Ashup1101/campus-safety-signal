"""Crowded here (v26 Task 1): one-tap reports, counted in memory. A place is reported only when 5
different students' live reports are on it; one live report per student; limits per student."""

from datetime import UTC, datetime, timedelta

from campus_safety.busy import REPORT_WINDOW, CrowdReports, Refusal

T0 = datetime(2026, 12, 5, 23, 0, tzinfo=UTC)


def _reporters(
    reports: CrowdReports, n: int, block: str | None, areas: tuple[str, ...], first: int = 0
) -> None:
    for i in range(first, first + n):
        assert reports.report(f"student_{i}", block, areas, T0) is None


def test_one_and_four_reporters_show_nothing_five_show_the_place() -> None:
    reports = CrowdReports()
    _reporters(reports, 1, "kirkwood_400", ("strip",))
    assert reports.reported(T0) == (set(), set())
    _reporters(reports, 3, "kirkwood_400", ("strip",), first=1)
    assert reports.reported(T0) == (set(), set())  # four people
    _reporters(reports, 1, "kirkwood_400", ("strip",), first=4)
    assert reports.reported(T0) == ({"kirkwood_400"}, {"strip"})


def test_the_same_person_twice_counts_once() -> None:
    reports = CrowdReports()
    _reporters(reports, 4, "kirkwood_400", ())
    assert reports.report("student_0", "kirkwood_400", (), T0 + timedelta(minutes=3)) is None
    assert reports.reported(T0 + timedelta(minutes=3)) == (set(), set())


def test_a_new_report_replaces_the_old_one() -> None:
    reports = CrowdReports()
    _reporters(reports, 5, "kirkwood_400", ())
    later = T0 + timedelta(minutes=3)
    assert reports.report("student_0", "third_400", (), later) is None
    assert reports.reported(later) == (set(), set())  # four left on Kirkwood, one on Third


def test_reports_expire_after_twenty_minutes() -> None:
    reports = CrowdReports()
    _reporters(reports, 5, None, ("stadium",))
    assert reports.reported(T0 + REPORT_WINDOW - timedelta(seconds=1)) == (set(), {"stadium"})
    assert reports.reported(T0 + REPORT_WINDOW) == (set(), set())
    assert len(reports) == 0


def test_a_report_under_two_minutes_after_the_last_is_refused_and_changes_nothing() -> None:
    reports = CrowdReports()
    assert reports.report("sam", "kirkwood_400", (), T0) is None
    refused = reports.report("sam", "third_400", (), T0 + timedelta(seconds=30))
    assert refused == Refusal("too_soon", timedelta(seconds=90))
    assert reports.place("sam") == ("kirkwood_400", ())


def test_the_seventh_report_in_an_hour_is_refused() -> None:
    reports = CrowdReports()
    for i in range(6):
        assert reports.report("sam", "kirkwood_400", (), T0 + timedelta(minutes=3 * i)) is None
    refused = reports.report("sam", "kirkwood_400", (), T0 + timedelta(minutes=18))
    assert refused == Refusal("too_many", timedelta(minutes=42))
    assert reports.report("sam", "kirkwood_400", (), T0 + timedelta(minutes=60)) is None


def test_undo_forget_and_clear() -> None:
    reports = CrowdReports()
    _reporters(reports, 5, "kirkwood_400", ())
    assert reports.undo("student_0") is True
    assert reports.undo("student_0") is False
    assert reports.reported(T0) == (set(), set())
    reports.forget("student_1")
    assert reports.place("student_1") is None
    reports.clear()
    assert len(reports) == 0
    assert reports.report("student_2", "kirkwood_400", (), T0 + timedelta(seconds=1)) is None


# Task 2: placing a report and the reported list in the busy snapshot.

from campus_safety.busy import BusyPlaces  # noqa: E402
from campus_safety.official.look import BusyArea  # noqa: E402

BLOCKS = {"kirkwood_400": (((-86.5310, 39.16655), (-86.5280, 39.16655)),)}
NAMES = {"kirkwood_400": "E Kirkwood Ave, 400 block"}
STRIP = BusyArea(
    "strip",
    "Made-up strip",
    polygon=((39.1660, -86.5320), (39.1672, -86.5320), (39.1672, -86.5270), (39.1660, -86.5270)),
)


def _places() -> BusyPlaces:
    return BusyPlaces(BLOCKS, (STRIP,), NAMES, now=lambda: T0)


def test_a_far_point_is_not_near_and_nothing_is_kept() -> None:
    places = _places()
    assert places.report("sam", 39.1800, -86.5000) is None
    assert len(places.reports) == 0


def test_an_area_is_named_before_its_block_and_a_block_alone_by_its_name() -> None:
    places = _places()
    assert places.report("sam", 39.16660, -86.5295) == "Made-up strip"
    assert places.reports.place("sam") == ("kirkwood_400", ("strip",))
    west = BusyPlaces(BLOCKS, (), NAMES, now=lambda: T0)
    assert west.report("alex", 39.16660, -86.5295) == "E Kirkwood Ave, 400 block"
    assert places.report("sam", 39.16660, -86.5295) == Refusal("too_soon", timedelta(minutes=2))


def test_the_snapshot_lists_reported_places_only_at_five_with_no_people() -> None:
    places = _places()
    for i in range(4):
        places.report(f"student_{i}", 39.16660, -86.5295)
    snapshot = places.snapshot()
    assert set(snapshot) == {"blocks", "areas", "reported", "reports_enabled", "updated"}
    assert snapshot["reported"] == [] and snapshot["reports_enabled"] is True
    places.report("student_4", 39.16660, -86.5295)
    reported = places.snapshot()["reported"]
    assert [(p["id"], p["kind"], p["name"]) for p in reported] == [
        ("strip", "area", "Made-up strip"),
        ("kirkwood_400", "block", "E Kirkwood Ave, 400 block"),
    ]
    assert "polygon" in reported[0] and set(reported[1]) == {"id", "name", "kind"}
    assert "student_" not in repr(places.snapshot())
    places.reports_enabled = False
    assert places.snapshot()["reported"] == []
    assert places.snapshot()["reports_enabled"] is False
