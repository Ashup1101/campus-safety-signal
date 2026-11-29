"""The demo server's clock, briefings and pollers follow the campus's own calendar."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from campus_safety import events
from campus_safety.official import campus, feeds, registry
from demo_server.app import create_app
from demo_server.hub import Clock
from demo_server.seed import Settings

CHICAGO = events.Calendar(ZoneInfo("America/Chicago"))
LATE_IN_INDIANA_ONLY = datetime(2027, 1, 13, 3, 30, tzinfo=UTC)  # 22:30 Indiana, 21:30 Chicago


def test_late_night_preset_is_eleven_forty_five_in_the_campus_zone() -> None:
    clock = Clock(nights=frozenset(), calendar=CHICAGO)
    clock.set("late_night")
    local = clock.now().astimezone(CHICAGO.zone)
    assert (local.hour, local.minute) == (23, 45)
    assert clock.windows() == ["late_night"]
    clock.set("event_night")
    assert clock.windows() == ["late_night", "event_night"]


def test_iu_clock_is_unchanged_by_default() -> None:
    clock = Clock()
    assert clock.calendar.zone == events.LOCAL and clock.nights == events.event_nights()


def test_pollers_speed_up_on_the_campus_late_night() -> None:
    def feed(calendar: events.Calendar | None) -> feeds.FeedSource:
        return feeds.FeedSource(
            "f", "https://a.example.edu/f", now=lambda: LATE_IN_INDIANA_ONLY, calendar=calendar
        )

    assert feed(None).interval() == 30.0  # IU's late night
    assert feed(CHICAGO).interval() == 60.0  # not yet late in Chicago
    assert feed(CHICAGO)._calendar is CHICAGO


def test_registry_hands_the_calendar_to_pollers() -> None:
    config = campus.parse(
        {
            "id": "esu",
            "name": "Example State University",
            "short_name": "ESU",
            "timezone": "America/Chicago",
            "alert_sources": [
                {"name": "f", "kind": "cap_rss", "params": {"url": "https://a.example.edu/f"}}
            ],
        }
    )
    (entry,) = registry.build(config, live=True, calendar=CHICAGO).entries
    assert entry.source._calendar is CHICAGO


def test_demo_app_runs_on_the_campus_calendar(tmp_path: Path) -> None:
    path = tmp_path / "campus.yaml"
    path.write_text(
        "id: esu\nname: Example State University\nshort_name: ESU\ntimezone: America/Chicago\n"
    )
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
        campus_config=path,
    )
    app = create_app(settings)
    clock = app.state.hub.clock
    assert clock.calendar.zone == ZoneInfo("America/Chicago")
    assert clock.nights == events.event_nights()  # default calendar file: IU's public dates
    now = clock.now()
    assert now.utcoffset() in (timedelta(hours=-6), timedelta(hours=-5))
