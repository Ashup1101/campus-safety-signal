"""Sources built from the campus config: IU as today, off switches, secrets by name only."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from campus_safety.official import campus, ipaws, rave, registry
from campus_safety.official.feeds import FeedSource
from campus_safety.official.webhook import WebhookSource
from demo_server.app import create_app
from demo_server.seed import Settings

HOOK_VAR = "ESU_HOOK_KEY"


def esu(*sources: dict[str, Any]) -> campus.CampusConfig:
    return campus.parse(
        {
            "id": "esu",
            "name": "Example State University",
            "short_name": "ESU",
            "timezone": "America/Chicago",
            "alert_sources": list(sources),
        }
    )


FEED: dict[str, Any] = {
    "name": "esu_feed",
    "kind": "cap_rss",
    "params": {"url": "https://a.example.edu/f"},
}
HOOK: dict[str, Any] = {"name": "esu_hook", "kind": "webhook", "params": {"secret_env": HOOK_VAR}}


def test_iu_config_builds_the_same_sources_as_before() -> None:
    iu = campus.load()
    assert registry.build(iu, live=False).running == []  # tests and --no-live-feed: none
    built = registry.build(iu, live=True)
    watcher, weather = built.running
    assert isinstance(watcher, rave.RaveFeedSource) and built.watcher is watcher
    assert isinstance(weather, ipaws.IpawsSource) and weather.url == ipaws.FEED_URL
    assert (weather.category, weather.kind) == ("weather", "ipaws")
    assert (watcher.name, watcher.url, watcher.campus) == (rave.SOURCE, rave.URL, rave.BLOOMINGTON)
    assert watcher.interval() in (rave.INTERVAL_SECONDS, rave.HIGH_ALERT_INTERVAL_SECONDS)
    assert built.webhooks == {}


def test_disabled_and_live_off_sources_are_not_started() -> None:
    config = esu({**FEED, "enabled": False}, {**HOOK, "name": "esu_hook2", "enabled": False})
    built = registry.build(config, live=True, env={HOOK_VAR: "k"})
    assert [e.state for e in built.entries] == ["off", "off"] and built.running == []
    built = registry.build(esu(FEED), live=False)
    assert [e.state for e in built.entries] == ["off"]


def test_webhooks_register_without_live_feeds_but_need_their_secret() -> None:
    built = registry.build(esu(FEED, HOOK), live=False, env={HOOK_VAR: "made-up"})
    assert isinstance(built.webhooks["esu_hook"], WebhookSource)
    missing = registry.build(esu(HOOK), live=True, env={})
    assert missing.webhooks == {} and missing.entries[0].state == "missing_secret"


def test_live_feed_sources_get_their_config() -> None:
    feed = {**FEED, "test_only": True, "params": {**FEED["params"], "interval_seconds": 45}}
    (entry,) = registry.build(esu(feed), live=True).entries
    source = entry.source
    assert isinstance(source, FeedSource)
    assert (source.name, source.url, source.test_only) == (
        "esu_feed",
        "https://a.example.edu/f",
        True,
    )
    assert source.all_clear_words == ("Cancel",) and source._interval == 45


def test_demo_server_reads_campus_config(tmp_path: Path) -> None:
    path = tmp_path / "campus.yaml"
    path.write_text(
        "id: esu\nname: Example State University\nshort_name: ESU\ntimezone: America/Chicago\n"
        "alert_sources:\n  - name: esu_hook\n    kind: webhook\n"
        f"    params: {{secret_env: {HOOK_VAR}}}\n"
    )
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
        campus_config=path,
    )
    app = create_app(settings)
    assert app.state.campus.short_name == "ESU"
    assert app.state.hooks == {}  # no secret in this process: not registered
    with TestClient(app) as client:
        names = client.get("/api/campus").json()  # public: no sign-in
        assert (names["name"], names["console_title"]) == (
            "Example State University",
            "ESU demo console",
        )
        assert client.post("/api/hooks/esu_hook", content=b"{}").status_code == 404
