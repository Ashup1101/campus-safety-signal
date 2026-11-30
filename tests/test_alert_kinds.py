"""Every alert has a kind people can choose notifications by: emergency, weather or drill."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from campus_safety.official import campus, common, registry
from campus_safety.official.alerts import OfficialAlert
from campus_safety.official.common import Item

NOW = datetime(2026, 11, 30, tzinfo=UTC)


def alert(**changes: Any) -> OfficialAlert:
    base: dict[str, Any] = {
        "source": "iu_rave_feed",
        "kind": "web_page",
        "text": "Made-up alert.",
        "verification": "official",
        "official_at": NOW,
    }
    return OfficialAlert(**{**base, **changes})


def test_kinds_follow_verification_and_source_category() -> None:
    assert alert().alert_kind == "emergency"
    assert alert(category="weather").alert_kind == "weather"
    assert alert(verification="drill").alert_kind == "drill"
    assert alert(verification="reconstruction", category="weather").alert_kind == "drill"


def test_connectors_carry_the_source_category() -> None:
    item = Item("n1", "Made-up tornado warning.", NOW, "Extreme")
    made = common.to_alert(
        item, source="nws", kind="cap_rss", all_clear_words=(), category="weather"
    )
    assert made.alert_kind == "weather"
    config = campus.parse(
        {
            "id": "esu",
            "name": "Example State University",
            "short_name": "ESU",
            "timezone": "America/Chicago",
            "alert_sources": [
                {
                    "name": "nws",
                    "kind": "cap_rss",
                    "category": "weather",
                    "params": {"url": "https://alerts.example.gov/cap.xml"},
                }
            ],
        }
    )
    (entry,) = registry.build(config, live=True).entries
    assert entry.source.category == "weather"


def test_unknown_category_names_the_field(tmp_path: Path) -> None:
    with pytest.raises(campus.CampusConfigError, match=r"alert_sources\[0\]\.category"):
        campus.parse(
            {
                "id": "esu",
                "name": "Example State University",
                "short_name": "ESU",
                "timezone": "America/Chicago",
                "alert_sources": [
                    {
                        "name": "x",
                        "kind": "webhook",
                        "category": "sports",
                        "params": {"secret_env": "X_KEY"},
                    }
                ],
            }
        )


def test_the_store_and_socket_carry_the_kind(tmp_path: Path) -> None:
    import asyncio

    from demo_server.hub import Clock, Hub
    from demo_server.store import Store

    store = Store(tmp_path / "demo.sqlite3")
    hub = Hub(store, Clock(), {})
    body = asyncio.run(hub.publish(alert(category="weather")))
    assert body["category"] == "weather"
    (row,) = store._db.execute("select category from alerts").fetchall()
    assert row[0] == "weather"
