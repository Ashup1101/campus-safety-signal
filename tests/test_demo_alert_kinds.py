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


def test_weather_fields_are_stored_sent_and_listed(tmp_path: Path) -> None:
    import asyncio

    from demo_server.hub import Clock, Hub
    from demo_server.store import Store

    store = Store(tmp_path / "demo.sqlite3")
    hub = Hub(store, Clock(), {})
    until = datetime(2026, 11, 30, 1, 45, tzinfo=UTC)
    body = asyncio.run(
        hub.publish(
            alert(
                kind="ipaws",
                category="weather",
                event="Tornado Warning",
                sender_name="NWS Indianapolis IN",
                expires_at=until,
            )
        )
    )
    assert (body["event"], body["sender_name"]) == ("Tornado Warning", "NWS Indianapolis IN")
    assert body["expires_at"] == until.isoformat()
    asyncio.run(hub.publish(alert(text="Made-up campus alert.")))
    plain, weather = store.alerts(include_test=False)
    assert (plain["event"], plain["sender_name"], plain["expires_at"]) == (None, None, None)
    assert weather["event"] == "Tornado Warning" and weather["expires_at"] == until.isoformat()


def test_items_hand_their_weather_fields_to_the_alert() -> None:
    until = datetime(2026, 11, 30, 1, 45, tzinfo=UTC)
    item = Item(
        "w1",
        "Made-up warning.",
        NOW,
        "Extreme",
        expires=until,
        references=("w0",),
        event="Tornado Warning",
        sender_name="NWS Indianapolis IN",
    )
    made = common.to_alert(item, source="fema_ipaws", kind="ipaws", all_clear_words=("Cancel",))
    assert (made.event, made.sender_name, made.expires_at, made.references) == (
        "Tornado Warning",
        "NWS Indianapolis IN",
        until,
        ("w0",),
    )


def test_expired_warnings_close_once_for_the_same_audience_even_after_a_restart(
    tmp_path: Path,
) -> None:
    import asyncio
    from datetime import timedelta

    from demo_server.hub import Clock, Hub
    from demo_server.seed import ACCOUNTS
    from demo_server.store import Store

    store = Store(tmp_path / "demo.sqlite3")
    for account in ACCOUNTS:
        store.add_account(account)
    until = datetime(2026, 11, 30, 1, 45, tzinfo=UTC)
    hub = Hub(store, Clock(), {})
    real = asyncio.run(
        hub.publish(
            alert(
                source="fema_ipaws",
                kind="ipaws",
                category="weather",
                external_id="w1",
                event="Tornado Warning",
                expires_at=until,
            )
        )
    )
    test = asyncio.run(
        hub.publish(
            alert(
                source="esu_weather",
                kind="ipaws",
                verification="drill",
                category="weather",
                external_id="t1",
                expires_at=until + timedelta(minutes=30),
            )
        )
    )
    asyncio.run(hub.publish(alert(text="Made-up campus alert.")))  # no end time: never expires
    assert asyncio.run(hub.expire(until - timedelta(seconds=1))) == 0
    restarted = Hub(store, Clock(), {})  # the store, not memory, says what is still open
    assert asyncio.run(restarted.expire(until + timedelta(seconds=1))) == 1
    assert asyncio.run(restarted.expire(until + timedelta(minutes=5))) == 0  # once only
    assert asyncio.run(restarted.expire(until + timedelta(hours=1))) == 1
    rows = store.alerts(include_test=True)
    expired = [r for r in rows if r["status"] == "Expired"]
    assert {r["thread_id"] for r in expired} == {real["thread_id"], test["thread_id"]}
    assert all(r["text"] == "Made-up alert." for r in expired)  # the same words, never new ones
    public = [r for r in store.alerts(include_test=False) if r["status"] == "Expired"]
    assert [r["thread_id"] for r in public] == [real["thread_id"]]  # test-only stays test-only


def test_the_latency_board_rows_name_the_weather_event(tmp_path: Path) -> None:
    import asyncio

    from demo_server.hub import Clock, Hub
    from demo_server.store import Store

    store = Store(tmp_path / "demo.sqlite3")
    hub = Hub(store, Clock(), {})
    asyncio.run(
        hub.publish(
            alert(
                source="fema_ipaws",
                kind="ipaws",
                category="weather",
                external_id="w1",
                event="Tornado Warning",
            )
        )
    )
    asyncio.run(hub.publish(alert(text="Made-up campus alert.")))
    events = sorted(str(row["event"]) for row in store.latency())
    assert events == ["None", "Tornado Warning"]
