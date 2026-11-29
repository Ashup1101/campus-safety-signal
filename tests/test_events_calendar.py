"""A campus Calendar gives IU exactly today's windows and moves them for another time zone."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from campus_safety import events

IU = events.Calendar.from_file(events.LOCAL)


def test_iu_calendar_matches_the_module_rules_all_year() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    nights = events.event_nights()
    assert IU.nights == nights
    for hour in range(0, 366 * 24, 1):
        at = start + timedelta(hours=hour, minutes=17)
        assert IU.night_of(at) == events.night_of(at), at
        assert IU.is_late_night(at) == events.is_late_night(at), at
        assert IU.is_event_night(at) == events.is_event_night(at), at
        assert IU.high_alert(at) == events.high_alert(at), at
        assert IU.local(at) == events.local(at), at


def test_daylight_saving_edges_match() -> None:
    for at in (
        datetime(2026, 3, 8, 6, 59, tzinfo=UTC),  # 01:59 EST, just before clocks go forward
        datetime(2026, 3, 8, 7, 1, tzinfo=UTC),  # 03:01 EDT
        datetime(2026, 11, 1, 5, 30, tzinfo=UTC),  # 01:30 EDT (first)
        datetime(2026, 11, 1, 6, 30, tzinfo=UTC),  # 01:30 EST (second)
    ):
        assert (IU.is_late_night(at), IU.night_of(at)) == (
            events.is_late_night(at),
            events.night_of(at),
        )


def test_another_time_zone_moves_the_windows(tmp_path: Path) -> None:
    path = tmp_path / "nights.yaml"
    path.write_text(
        "events:\n  - {event_id: fest, name: Spring Fest, source: made up, nights: [2027-04-10]}\n"
    )
    chicago = events.Calendar.from_file(ZoneInfo("America/Chicago"), path)
    at = datetime(2027, 1, 13, 3, 30, tzinfo=UTC)  # 22:30 in Indiana, 21:30 in Chicago
    assert IU.is_late_night(at) and not chicago.is_late_night(at)
    evening = datetime(2027, 4, 10, 23, 30, tzinfo=UTC)  # 18:30 Chicago on its event night
    assert chicago.is_event_night(evening) and chicago.high_alert(evening)
    assert chicago.nights == frozenset({date(2027, 4, 10)})
    assert chicago.local(evening).hour == 18
