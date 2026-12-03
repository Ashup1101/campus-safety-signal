"""Weather warnings end to end (v22 Task 16), from config and fixtures only: a campus with one
FEMA IPAWS source; a warning and its update reach a student and a parent over the socket as kind
weather on one card, which closes "Expired" when the end time passes. A people-describing code and
a warning outside the service area reach no one. No network: fake fetcher."""

import asyncio
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from campus_safety import fetch
from demo_server import app as demo_app
from demo_server.app import create_app
from demo_server.seed import Settings

FIXTURES = Path(__file__).parent / "fixtures" / "official" / "ipaws"
FEED = "https://alerts.example.edu/ipaws/feed"
EAS = "https://alerts.example.edu/ipaws/eas/"
INSIDE = "43.45,-87.05 43.55,-87.00 43.45,-86.95 43.45,-87.05"  # in the example service area
CONFIG = f"""
id: esu
name: Example State University
short_name: ESU
timezone: America/Chicago
map:
  center: [43.5, -87.0]
  view: [[43.45, -87.08], [43.55, -86.92]]
  service_area: [[43.3, -87.3], [43.7, -86.7]]
  campus: {{lat: 43.5, lon: -87.0, radius_m: 1200}}
alert_sources:
  - name: esu_weather
    kind: ipaws
    params: {{url: "{FEED}", state_fips: ["99"], county_codes: ["099001"]}}
"""


def entry(name: str, code: str) -> str:
    return (
        f'<entry><link href="{EAS}{name}"/><id>{name}</id>'
        f'<category term="99" label="statefips"/><category term="{code}" label="event"/></entry>'
    )


def index(*entries: str) -> str:
    return f'<feed xmlns="http://www.w3.org/2005/Atom"><id>x</id>{"".join(entries)}</feed>'


def localized(xml: str, ends: datetime, polygon: str = INSIDE) -> str:
    return (
        xml.replace("018105", "099001")
        .replace("39.10,-86.60 39.22,-86.40 39.05,-86.38 39.10,-86.60", polygon)
        .replace("2026-04-02T15:45:00-04:00", ends.isoformat())
    )


class FakeFema:
    def __init__(self, ends: datetime) -> None:
        warning = (FIXTURES / "cap_tornado.xml").read_text()
        update = (FIXTURES / "cap_tornado_update.xml").read_text()
        far = warning.replace("made-up-tornado-1</identifier>", "made-up-far</identifier>")
        self.indexes = [
            index(),
            index(
                entry("made-up-tornado-1", "TOR"),
                entry("made-up-people", "CAE"),
                entry("made-up-far", "TOR"),
                entry("made-up-tornado-2", "SVS"),
            ),
        ]
        self.details = {
            f"{EAS}made-up-tornado-1": localized(warning, ends),
            f"{EAS}made-up-tornado-2": localized(update, ends),
            f"{EAS}made-up-far": localized(far, ends, "45,-90 45.1,-90 45,-89.9 45,-90"),
        }
        self.asked: list[str] = []

    def get(self, url: str, **_: object) -> fetch.Page:
        self.asked.append(url)
        body = (
            (self.indexes.pop(0) if len(self.indexes) > 1 else self.indexes[0])
            if url == FEED
            else self.details[url]
        )
        return fetch.Page(url, body.encode(), datetime.now(UTC))


def alerts_on(socket: WebSocketTestSession, count: int) -> list[dict[str, Any]]:
    found = []
    for _ in range(80):
        message = socket.receive_json()
        if message.get("type") == "alert":
            found.append(message["alert"])
            if len(found) == count:
                return found
    raise AssertionError("alerts never arrived")


def test_a_warning_reaches_the_family_on_one_card_and_closes_expired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(demo_app, "EXPIRY_CHECK_SECONDS", 0.2)
    config = tmp_path / "campus.yaml"
    config.write_text(CONFIG)
    go = threading.Event()

    async def sleep(_: float) -> None:  # the poller waits after its baseline until told to go
        while not go.is_set():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)

    fema = FakeFema(datetime.now(UTC) + timedelta(seconds=3))
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
        lake_uri=(tmp_path / "lake").as_uri(),
        live_feed=True,
        campus_config=config,
    )
    app = create_app(settings, source_options={"esu_weather": {"get": fema.get, "sleep": sleep}})
    with TestClient(app) as client:
        token = {
            a: client.post("/api/login", json={"account_id": a}).json()["token"]
            for a in ("student_sam", "parent_mom")
        }
        with (
            client.websocket_connect(f"/ws?token={token['student_sam']}") as student,
            client.websocket_connect(f"/ws?token={token['parent_mom']}") as parent,
        ):
            for _ in range(200):  # the baseline is taken
                if all(e.health and e.health.last_checked for e in app.state.sources.entries):
                    break
                time.sleep(0.01)
            go.set()
            seen = {"student": alerts_on(student, 3), "parent": alerts_on(parent, 3)}
    for got in seen.values():
        warning, update, ended = got
        assert (warning["event"], warning["category"], warning["kind"]) == (
            "Tornado Warning",
            "weather",
            "ipaws",
        )
        assert warning["sender_name"] == "NWS Indianapolis IN" and warning["expires_at"]
        assert warning["polygons"] and len(warning["polygons"][0]) >= 3  # drawn on the map
        assert update["event"] == "Severe Weather Statement"
        assert len({warning["thread_id"], update["thread_id"], ended["thread_id"]}) == 1
        assert (ended["status"], ended["closed"]) == ("Expired", True)
        assert ended["text"] == update["text"]  # the same words, never new ones
    assert f"{EAS}made-up-people" not in fema.asked  # dropped from the index before any fetch
    entry_ = next(e for e in app.state.sources.entries if e.config.name == "esu_weather")
    assert entry_.source.counts["outside_area"] == 1
