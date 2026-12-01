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
