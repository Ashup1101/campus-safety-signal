from datetime import UTC, datetime

from campus_safety.official import weather
from campus_safety.official.common import MAX_TEXT_CHARS, Item


def _item(code: str | None = "TOR", text: str = "Made-up warning.", **kw: object) -> Item:
    return Item(
        external_id="made-up-1",
        text=text,
        sent_at=datetime(2026, 4, 2, 19, 5, tzinfo=UTC),
        status="Extreme",
        event_code=code,
        **kw,  # type: ignore[arg-type]
    )


def test_listed_codes_relay_word_for_word() -> None:
    for code in sorted(weather.DEFAULT_EVENT_CODES):
        decision = weather.allowed(_item(code))
        assert decision.item == _item(code) and decision.note is None


def test_test_codes_are_always_skipped_even_when_listed() -> None:
    for code in sorted(weather.TEST_CODES):
        decision = weather.allowed(_item(code), frozenset({code, "TOR"}))
        assert decision == weather.Decision(None, "test_code")


def test_unlisted_refused_and_missing_codes_are_skipped() -> None:
    assert weather.allowed(_item("WSW")).note == "event_not_listed"
    assert weather.allowed(_item("WSW"), frozenset({"WSW"})).item is not None
    for code in sorted(weather.REFUSED_CODES):
        assert weather.allowed(_item(code), frozenset({code})) == weather.Decision(
            None, "event_not_listed"
        )
    assert weather.allowed(_item(None)) == weather.Decision(None, "no_event_code")


def test_long_text_falls_back_to_the_headline_and_link() -> None:
    long = "x" * (MAX_TEXT_CHARS + 1)
    decision = weather.allowed(
        _item(text=long, headline="Made-up Tornado Warning", link="https://example.test/w")
    )
    assert decision.note == "too_long" and decision.item is not None
    assert decision.item.text == "Made-up Tornado Warning\n\nhttps://example.test/w"
    assert weather.allowed(_item(text=long)) == weather.Decision(None, "too_long")
    assert weather.allowed(_item(text=long, headline=long)) == weather.Decision(None, "too_long")


BOX: weather.Box = ((39.0, -86.8), (39.4, -86.3))


def _ring(*points: tuple[float, float]) -> tuple[tuple[float, float], ...]:
    return (*points, points[0])


def test_polygon_touching_the_service_area_box() -> None:
    inside = _ring((39.1, -86.6), (39.2, -86.5), (39.1, -86.4))
    outside = _ring((40.0, -86.6), (40.2, -86.5), (40.1, -86.4))
    edge = _ring((39.4, -86.6), (39.6, -86.6), (39.6, -86.5))  # shares the north edge
    corner = _ring((39.4, -86.3), (39.6, -86.3), (39.6, -86.1))  # meets the north-east corner
    around = _ring((38.0, -88.0), (41.0, -88.0), (41.0, -85.0), (38.0, -85.0))  # box inside it
    crossing = _ring((38.9, -86.55), (39.5, -86.55), (39.5, -86.54), (38.9, -86.54))
    assert weather.touches(inside, BOX) and weather.touches(edge, BOX)
    assert weather.touches(corner, BOX) and weather.touches(around, BOX)
    assert weather.touches(crossing, BOX)  # no vertex inside either shape
    assert not weather.touches(outside, BOX)


def test_in_area_needs_a_listed_county_and_a_polygon_near_campus() -> None:
    counties = frozenset({"018105"})
    near = _ring((39.1, -86.6), (39.2, -86.5), (39.1, -86.4))
    far = _ring((40.0, -86.6), (40.2, -86.5), (40.1, -86.4))
    assert weather.in_area(_item(geocodes=("018105",)), counties, BOX)
    assert weather.in_area(_item(geocodes=("018105",), polygons=(near,)), counties, BOX)
    assert not weather.in_area(_item(geocodes=("018105",), polygons=(far,)), counties, BOX)
    assert not weather.in_area(_item(geocodes=("018097",), polygons=(near,)), counties, BOX)
    assert weather.in_area(_item(geocodes=("018105",), polygons=(far, near)), counties, BOX)


# --- source states (v22 Task 12) ------------------------------------------------------------

from datetime import timedelta  # noqa: E402

from campus_safety.official.common import Health, source_state  # noqa: E402

T0 = datetime(2026, 4, 2, 17, tzinfo=UTC)


def test_a_source_is_fresh_then_late_then_down_without_a_good_check() -> None:
    health = Health(started=T0)
    health.checked(T0)
    assert source_state(health, 60, T0 + timedelta(seconds=90)) == ("Fresh", T0)
    assert source_state(health, 60, T0 + timedelta(minutes=3)) == ("Late", T0)
    assert source_state(health, 60, T0 + timedelta(minutes=10)) == ("Down", T0)


def test_three_failures_in_a_row_are_down_and_a_good_check_resets() -> None:
    health = Health(started=T0)
    health.checked(T0)
    for minute in (1, 2):
        health.failed(T0 + timedelta(minutes=minute), "fetch")
    assert source_state(health, 60, T0 + timedelta(minutes=2)) == (
        "Error",
        T0 + timedelta(minutes=1),
    )
    health.failed(T0 + timedelta(minutes=3), "fetch")
    assert source_state(health, 600, T0 + timedelta(minutes=3)) == (
        "Down",
        T0 + timedelta(minutes=1),
    )
    health.checked(T0 + timedelta(minutes=4))
    assert source_state(health, 60, T0 + timedelta(minutes=4))[0] == "Fresh"


def test_a_source_that_never_answers_goes_late_and_webhooks_never_do() -> None:
    silent = Health(started=T0)
    assert source_state(silent, 60, T0 + timedelta(minutes=4)) == ("Late", T0)
    hook = Health(started=T0)
    assert source_state(hook, 60, T0 + timedelta(days=2), polled=False) == ("Fresh", None)
    hook.failed(T0, "schema")
    assert source_state(hook, 60, T0 + timedelta(days=2), polled=False) == ("Error", T0)
