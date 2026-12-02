"""Weather replays (v22 Task 15): real past NWS warnings played to test accounts only, through the
live parser and policy, closing on their own at demo speed. Made-up CAP messages."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from campus_safety.official import weather_archive
from campus_safety.official.alerts import OfficialAlert
from demo_server.app import create_app
from demo_server.hub import Clock, Hub
from demo_server.seed import ACCOUNTS, Settings
from demo_server.sources import ReplaySource, load_weather_replays
from demo_server.store import Store

FIXTURES = Path(__file__).parent / "fixtures" / "official" / "ipaws"
WARNING = (FIXTURES / "cap_tornado.xml").read_text()
UPDATE = (FIXTURES / "cap_tornado_update.xml").read_text()
NOW = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)


def saved(tmp_path: Path, *steps: str) -> Path:
    path = tmp_path / "weather_replays.yaml"
    replay = weather_archive.WeatherReplay(
        "nws-made-up", "Real NWS warning, Monroe, IN, Apr 2, 2026", "Tornado Warning: 2", steps
    )
    weather_archive.write([replay], path)
    return path


def played(path: Path) -> tuple[list[OfficialAlert], list[float]]:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    async def scenario() -> list[OfficialAlert]:
        source = ReplaySource(load_weather_replays(path), sleep=sleep, now=lambda: NOW)
        await source.play("nws-made-up", speed=60)
        stream = source.alerts()
        return [await anext(stream) for _ in range(2)]

    return asyncio.run(scenario()), waits


def test_a_weather_replay_is_labeled_test_only_and_ends_at_demo_speed(tmp_path: Path) -> None:
    alerts, waits = played(saved(tmp_path, WARNING, UPDATE))
    assert waits == [0.0, 15.0]  # 15 real minutes at 60x
    first, update = alerts
    assert first.text.startswith("RECONSTRUCTION (NWS warning sent Apr 2, 2026, 3:05 PM): ")
    assert all(a.test_only and a.verification == "reconstruction" for a in alerts)
    assert (first.event, first.category) == ("Tornado Warning", "weather")
    assert first.expires_at == NOW + timedelta(seconds=40)  # 40 real minutes at 60x
    assert update.event == "Severe Weather Statement"


def test_a_played_warning_reaches_test_accounts_and_closes_expired(tmp_path: Path) -> None:
    path = saved(tmp_path, WARNING, UPDATE)
    store = Store(tmp_path / "demo.sqlite3")
    for account in ACCOUNTS:
        store.add_account(account)
    hub = Hub(store, Clock(), {})
    alerts, _ = played(path)
    bodies = [asyncio.run(hub.publish(a)) for a in alerts]
    assert bodies[0]["thread_id"] == bodies[1]["thread_id"]  # one card per warning
    assert asyncio.run(hub.expire(NOW + timedelta(seconds=39))) == 0
    assert asyncio.run(hub.expire(NOW + timedelta(seconds=41))) == 1
    assert [r for r in store.alerts(include_test=False)] == []  # never the public
    assert store.alerts(include_test=True)[0]["status"] == "Expired"


def test_the_console_lists_weather_replays_beside_the_others(tmp_path: Path) -> None:
    manual = tmp_path / "none.yaml"
    saved(tmp_path, WARNING, UPDATE)
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=manual,
    )
    with TestClient(create_app(settings)) as client:
        token = client.post("/api/login", json={"account_id": "console"}).json()["token"]
        rows = client.get("/api/replays", headers={"Authorization": f"Bearer {token}"}).json()
    assert [(r["id"], r["title"], r["alerts"]) for r in rows] == [
        ("nws-made-up", "Real NWS warning, Monroe, IN, Apr 2, 2026", 2)
    ]
