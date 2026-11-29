"""The feed poller with an injected fetcher, clock and sleep: no network."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest

from campus_safety import fetch
from campus_safety.lake import bronze
from campus_safety.lake.storage import FileLake
from campus_safety.official import common, feeds

FIXTURES = Path(__file__).parent / "fixtures" / "official"
RSS = (FIXTURES / "rss.xml").read_text()
NOON = datetime(2026, 3, 3, 17, tzinfo=UTC)  # a plain weekday noon in Indiana
LATE = datetime(2026, 3, 4, 7, tzinfo=UTC)  # 2 a.m. local: high alert


def newer(
    guid: str, text: str, when: str = "Sat, 28 Nov 2026 22:00:00 -0600", base: str = RSS
) -> str:
    item = f"<item><guid>{guid}</guid><pubDate>{when}</pubDate><description>{text}</description>"
    return base.replace("<item>", item + "</item><item>", 1)


class FakeWeb:
    def __init__(self, *pages: str | int | Exception) -> None:
        self.pages = list(pages)
        self.calls: list[dict[str, object]] = []

    def get(self, url: str, **kwargs: object) -> fetch.Page:
        self.calls.append({"url": url, **kwargs})
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        if page == 304:
            return fetch.Page(url, b"", NOON, status=304, etag='"v1"')
        return fetch.Page(url, str(page).encode(), NOON, etag='"v1"')


def source(web: FakeWeb, **options: object) -> feeds.FeedSource:
    return feeds.FeedSource(
        "esu_feed",
        "https://alerts.example.edu/feed.xml",
        get=web.get,
        now=lambda: NOON,
        **options,  # type: ignore[arg-type]
    )


def test_baseline_then_only_new_items_with_bronze_on_change(tmp_path: Path) -> None:
    lake = FileLake(tmp_path / "lake")
    web = FakeWeb(
        RSS, 304, RSS, newer("esu-rss-3", "ESU Alert: Test Lot closed.&lt;br&gt;Use Lot 9.")
    )
    feed = source(web, lake=lake)
    assert asyncio.run(feed.poll()) == []  # baseline
    assert asyncio.run(feed.poll()) == []  # 304
    assert asyncio.run(feed.poll()) == []  # same feed again
    (alert,) = asyncio.run(feed.poll())
    assert (alert.source, alert.kind, alert.external_id) == ("esu_feed", "cap_rss", "esu-rss-3")
    assert alert.text == "ESU Alert: Test Lot closed.\nUse Lot 9."
    assert (alert.verification, alert.all_clear_words) == ("official", ("Cancel",))
    assert web.calls[1]["etag"] == '"v1"'
    assert len(bronze.manifests(lake, "esu_feed")) == 2  # first copy + the changed feed
    health = feed.health.as_dict()
    assert health["last_status"] == 200 and health["last_changed"] == NOON.isoformat()


def test_new_items_relay_oldest_first_and_test_only_sources_stay_on_test_accounts() -> None:
    both = newer("b", "Second.", "Sat, 28 Nov 2026 23:00:00 -0600", base=newer("a", "First."))
    web = FakeWeb(RSS, both)  # newest first in the feed
    feed = source(web, test_only=True)
    asyncio.run(feed.poll())
    alerts = asyncio.run(feed.poll())
    assert [a.text for a in alerts] == ["First.", "Second."]
    assert all(a.test_only for a in alerts)


def test_too_long_text_is_not_relayed() -> None:
    web = FakeWeb(RSS, newer("long", "x" * (common.MAX_TEXT_CHARS + 1)))
    feed = source(web)
    asyncio.run(feed.poll())
    assert asyncio.run(feed.poll()) == []
    assert feed.health.last_error == "too_long"


def test_intervals_respect_config_and_high_alert() -> None:
    assert source(FakeWeb(), interval_seconds=45.0).interval() == 45.0
    late = feeds.FeedSource("f", "https://a.example.edu", now=lambda: LATE, interval_seconds=90.0)
    assert late.interval() == common.HIGH_ALERT_INTERVAL_SECONDS


class Stop(Exception):
    pass


def run_polls(feed: feeds.FeedSource, polls: int) -> list[float]:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == polls:
            raise Stop

    feed._sleep = sleep

    async def drain() -> None:
        async for _ in feed.alerts():
            pass

    with pytest.raises(Stop):
        asyncio.run(drain())
    return waits


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (fetch.FetchError("down"), "fetch"),
        (fetch.RobotsDisallowedError("no"), "robots_blocked"),
        ("<html>maintenance</html>", "layout"),
    ],
)
def test_failures_are_recorded_by_kind_and_polling_continues(
    failure: str | Exception, kind: str
) -> None:
    feed = source(FakeWeb(failure))
    assert run_polls(feed, 1) == [60.0]
    assert feed.health.last_error == kind
    assert not feed._baseline.taken  # a failed first poll is not a baseline
    feed = source(FakeWeb(failure, RSS))
    assert run_polls(feed, 2) == [60.0, 60.0]
    assert feed.health.last_error is None and feed._baseline.taken
