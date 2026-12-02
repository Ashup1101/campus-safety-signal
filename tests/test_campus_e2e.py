"""The example second campus, end to end from config and fixtures only: a CAP feed item, a signed
webhook, an allowed email and a vendor JSON item each reach a test student and parent over the
socket; a forged webhook and a spoofed email do not. No network: fake fetcher and mail client."""

import asyncio
import json
import threading
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from campus_safety import fetch
from campus_safety.official import webhook
from demo_server.app import create_app
from demo_server.seed import Settings

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures" / "official"
FEED_URL = "https://alerts.example.edu/cap/atom.xml"
VENDOR_URL = "https://api.example.edu/v1/alerts"
WEATHER_URL = "https://alerts.example.edu/ipaws/feed"
EMPTY_INDEX = '<feed xmlns="http://www.w3.org/2005/Atom"><id>x</id></feed>'
HOOK_KEY = "made-up-example-hook-key"
CAP_TEXT = "A tornado warning is in effect for Example County."
HOOK_TEXT = "ESU Alert: Made-up webhook alert at Test Hall."
MAIL_TEXT = "ESU Alert: Made-up fire alarm at Test Hall."
VENDOR_TEXT = "ESU Alert: Made-up vendor alert at Lot 9."


class FakeWeb:
    """Each URL serves its first page once (the baseline), then its second page from then on."""

    def __init__(self) -> None:
        empty_feed = (FIXTURES / "atom.xml").read_text()
        vendor_base = (FIXTURES / "vendor_rave_like.json").read_text()
        vendor_new = json.loads(vendor_base)
        vendor_new["alerts"].insert(
            0,
            {"id": 999, "message": VENDOR_TEXT, "createdAt": "2026-11-28T22:00:00-06:00"}
            | {"status": "Severe"},
        )
        self.pages = {
            FEED_URL: [empty_feed, (FIXTURES / "atom_cap.xml").read_text()],
            VENDOR_URL: [vendor_base, json.dumps(vendor_new)],
            WEATHER_URL: [EMPTY_INDEX],  # no warnings: weather has its own end-to-end test
        }
        self.calls: list[tuple[str, object]] = []

    def get(self, url: str, **kwargs: object) -> fetch.Page:
        self.calls.append((url, kwargs.get("headers")))
        pages = self.pages[url]
        body = pages.pop(0) if len(pages) > 1 else pages[0]
        return fetch.Page(url, body.encode(), datetime.now(UTC))


class FakeImap:
    def __init__(self) -> None:
        self.messages: dict[str, bytes] = {}
        self.seen: set[str] = set()
        self.lock = threading.Lock()

    def unseen(self) -> list[tuple[str, bytes]]:
        with self.lock:
            return [(u, raw) for u, raw in self.messages.items() if u not in self.seen]

    def mark_seen(self, uids: Sequence[str]) -> None:
        with self.lock:
            self.seen.update(uids)


def next_alerts(socket: WebSocketTestSession, count: int) -> list[dict[str, Any]]:
    found = []
    for _ in range(50):
        message = socket.receive_json()
        if message.get("type") == "alert":
            found.append(message["alert"])
            if len(found) == count:
                return found
    raise AssertionError("alerts never arrived")


def signed(body: bytes, key: str) -> dict[str, str]:
    stamp = str(int(time.time()))
    return {
        webhook.TIMESTAMP_HEADER: stamp,
        webhook.SIGNATURE_HEADER: webhook.sign(key, stamp, body),
    }


def test_example_campus_plugs_in_every_connector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {
        "ESU_WEBHOOK_SECRET": HOOK_KEY,
        "ESU_MAIL_PASSWORD": "made-up",
        "ESU_VENDOR_KEY": "made-up",
    }.items():
        monkeypatch.setenv(name, value)
    go = threading.Event()

    async def sleep(_: float) -> None:  # hold every poller after its baseline until told to go
        while not go.is_set():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.02)

    web, imap = FakeWeb(), FakeImap()
    poll: dict[str, Any] = {"get": web.get, "sleep": sleep}
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
        lake_uri=(tmp_path / "lake").as_uri(),
        live_feed=True,
        campus_config=ROOT / "configs" / "campus.example.yaml",
    )
    options: dict[str, dict[str, Any]] = {
        "esu_cap_feed": poll,
        "esu_vendor": poll,
        "esu_weather": poll,
        "esu_mail": {"client": imap, "sleep": sleep},
    }
    app = create_app(settings, source_options=options)
    assert app.state.campus.name == "Example State University"
    with TestClient(app) as client:
        token = {
            a: client.post("/api/login", json={"account_id": a}).json()["token"]
            for a in ("student_sam", "parent_mom")
        }
        with (
            client.websocket_connect(f"/ws?token={token['student_sam']}") as student,
            client.websocket_connect(f"/ws?token={token['parent_mom']}") as parent,
        ):
            for _ in range(200):  # every poller has taken its baseline
                entries = app.state.sources.entries
                if all(e.health and e.health.last_checked for e in entries):
                    break
                time.sleep(0.01)
            body = json.dumps(
                {"id": "esu-hook-1", "text": HOOK_TEXT, "sent_at": "2026-11-28T22:01:00-06:00"}
            ).encode()
            forged = body.replace(b"esu-hook-1", b"esu-hook-2")
            assert (
                client.post(
                    "/api/hooks/esu_hook", content=forged, headers=signed(forged, "x")
                ).status_code
                == 401
            )
            assert (
                client.post(
                    "/api/hooks/esu_hook", content=body, headers=signed(body, HOOK_KEY)
                ).status_code
                == 202
            )
            raw = (FIXTURES / "alert.eml").read_bytes()
            with imap.lock:
                imap.messages["7"] = raw
                imap.messages["8"] = raw.replace(b"<notify@", b"<notify@evil.").replace(
                    b"esu-mail-0042", b"esu-mail-spoof"
                )
            go.set()
            texts = {
                "student": sorted(a["text"].split("\n")[0] for a in next_alerts(student, 4)),
                "parent": sorted(a["text"].split("\n")[0] for a in next_alerts(parent, 4)),
            }
    expected = sorted([CAP_TEXT, HOOK_TEXT, MAIL_TEXT, VENDOR_TEXT])
    assert texts == {"student": expected, "parent": expected}
    mail = next(e for e in app.state.sources.entries if e.config.name == "esu_mail").source
    assert mail.rejected == {"sender": 1}
    assert all(h == {"X-Api-Key": "made-up"} for u, h in web.calls if u == VENDOR_URL)


def test_example_campus_has_its_own_look_area_and_clock(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
        campus_config=ROOT / "configs" / "campus.example.yaml",
    )
    with TestClient(create_app(settings)) as client:
        found = client.get("/api/campus").json()
        assert found["theme"] == {"primary": "#1f4e79", "primary_dark": "#8fb8de"}
        assert found["map"]["center"] == [43.5, -87.0]
        assert found["resources"][0]["url"] == "https://safety.example.edu/contacts"
        token = client.post("/api/login", json={"account_id": "parent_mom"}).json()["token"]
        mom = {"Authorization": f"Bearer {token}"}
        zone = {"name": "Near the dorm", "lat": 43.51, "lon": -87.01, "radius_m": 300}
        assert client.post("/api/zones", headers=mom, json=zone).status_code == 201
        bloomington = {**zone, "lat": 39.1665, "lon": -86.529}
        assert client.post("/api/zones", headers=mom, json=bloomington).status_code == 422
        clock = client.app.state.hub.clock  # type: ignore[attr-defined]
        assert str(clock.calendar.zone) == "America/Chicago"
        assert len(clock.calendar.nights) == 3  # its own made-up event nights
        clock.set("late_night")
        local = clock.now().astimezone(clock.calendar.zone)
        assert (local.hour, local.minute) == (23, 45)
