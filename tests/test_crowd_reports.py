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
