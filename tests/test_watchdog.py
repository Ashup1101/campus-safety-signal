"""Spam watchdog (v24 Task 16): flags and strikes, on made-up posts."""

from datetime import UTC, datetime, timedelta

import pytest

from campus_safety.notes.watchdog import PAUSE, Watchdog, flags, gibberish

NOW = datetime(2026, 12, 2, 22, tzinfo=UTC)


@pytest.mark.parametrize(
    ("text", "mine", "thread", "expected"),
    [
        ("Police tape across Kirkwood at Dunn", [], [], []),
        ("Road closed at 7th", ["Road closed at 7th"], [], ["repeat"]),
        ("road closed at 7th!!", [], ["Road closed at 7th"], ["near-copy"]),
        ("asdfghjkl qwrtzp", [], [], ["gibberish"]),
        ("aaaaaaaaaa", [], [], ["gibberish"]),
        ("follow me on insta: @madeup", [], [], ["promotion"]),
        ("DM me for updates lol", [], [], ["promotion"]),
        ("Smoke near Ballantine", [], ["Police on scene at Dunn"], []),
    ],
)
def test_flags(text: str, mine: list[str], thread: list[str], expected: list[str]) -> None:
    assert flags(text, mine, thread) == expected


def test_short_real_words_are_not_gibberish() -> None:
    assert not gibberish("Crowd at 3rd and Jordan")
    assert not gibberish("Fire trucks here")


def test_three_strikes_in_half_an_hour_pause_and_police_can_lift() -> None:
    dog = Watchdog()
    assert dog.review("sam", "t1", "Police tape at Dunn", NOW) == ([], False)
    assert dog.review("sam", "t1", "Police tape at Dunn", NOW) == (["repeat"], False)
    assert dog.review("sam", "t1", "zzzzzzzzzz", NOW + timedelta(minutes=5)) == (
        ["gibberish"],
        False,
    )
    found, paused = dog.review("sam", "t1", "follow me on insta: @x", NOW + timedelta(minutes=10))
    assert found == ["promotion"] and paused
    until, why = dog.paused["sam"]
    assert until == NOW + timedelta(minutes=10) + PAUSE and "promotion" in why
    dog.lift("sam")
    assert "sam" not in dog.paused


def test_strikes_older_than_the_window_do_not_count() -> None:
    dog = Watchdog()
    dog.review("alex", "t1", "zzzzzzzzzz", NOW)
    dog.review("alex", "t1", "xxxxxxxxxx", NOW + timedelta(minutes=10))
    assert dog.review("alex", "t1", "qqqqqqqqqq", NOW + timedelta(minutes=45))[1] is False
