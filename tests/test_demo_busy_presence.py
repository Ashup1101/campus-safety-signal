"""Busy now check-ins over the socket (v25 Task 6): consenting students only, one per 3 minutes,
the point placed on a block and area and then dropped; closing the app or withdrawing forgets the
person at once. Made-up people and places; nothing reaches the database or logs."""

import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import Settings

KIRKWOOD_400 = {"lat": 39.16655, "lon": -86.5290}  # on the hand-drawn 400 block, inside "kirkwood"


@pytest.fixture
def api(tmp_path: Path) -> tuple[Any, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
    )
    app = create_app(settings)
    return app, TestClient(app)


def token(client: TestClient, who: str) -> str:
    return str(client.post("/api/login", json={"account_id": who}).json()["token"])


def consent(client: TestClient, who: str, granted: bool) -> None:
    headers = {"Authorization": f"Bearer {token(client, who)}"}
    client.post("/api/consents/busy_now", headers=headers, json={"granted": granted})


def until(socket: Any, kind: str, limit: int = 40) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = socket.receive_json()
        if message.get("type") == kind:
            return message
    raise AssertionError(f"no {kind}")


def settle(check: Any) -> bool:
    for _ in range(200):
        if check():
            return True
        time.sleep(0.01)
    return False


def test_a_consenting_student_is_placed_and_the_point_is_dropped(
    api: tuple[Any, TestClient], caplog: pytest.LogCaptureFixture
) -> None:
    app, client = api
    tracker = app.state.hub.busy.tracker
    consent(client, "student_sam", True)
    with (
        caplog.at_level(logging.DEBUG),
        client,
        client.websocket_connect(f"/ws?token={token(client, 'student_sam')}") as sam,
    ):
        until(sam, "hello")
        sam.send_json({"type": "presence", **KIRKWOOD_400})
        assert settle(lambda: len(tracker) == 1)
        (seen,) = tracker._seen.values()
        assert seen.block is not None and seen.areas == ("kirkwood",)
        assert "39.16655" not in repr(tracker._seen) and "86.529" not in repr(tracker._seen)
    assert len(tracker) == 0  # the app closed: forgotten at once
    assert "39.16655" not in caplog.text and "presence" not in caplog.text


def test_no_consent_no_count_and_withdraw_forgets(api: tuple[Any, TestClient]) -> None:
    app, client = api
    busy = app.state.hub.busy
    with client, client.websocket_connect(f"/ws?token={token(client, 'student_sam')}") as sam:
        until(sam, "hello")
        sam.send_json({"type": "presence", **KIRKWOOD_400})
        assert until(sam, "consent_needed")["kind"] == "busy_now"
        assert len(busy.tracker) == 0
        consent(client, "student_sam", True)
        sam.send_json({"type": "presence", **KIRKWOOD_400})
        assert settle(lambda: len(busy.tracker) == 1)
        consent(client, "student_sam", False)
        assert len(busy.tracker) == 0


def test_parents_and_bad_points_are_ignored_and_one_per_three_minutes(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    busy = app.state.hub.busy
    clock = [datetime(2026, 12, 5, 23, 0, tzinfo=UTC)]
    busy.now = lambda: clock[0]
    consent(client, "student_sam", True)
    with (
        client,
        client.websocket_connect(f"/ws?token={token(client, 'parent_mom')}") as mom,
        client.websocket_connect(f"/ws?token={token(client, 'student_sam')}") as sam,
    ):
        until(mom, "hello")
        until(sam, "hello")
        mom.send_json({"type": "presence", **KIRKWOOD_400})
        sam.send_json({"type": "presence", "lat": "x", "lon": 1e9})
        sam.send_json({"type": "presence", "lat": 39.17, "lon": -86.6})  # far from any block
        assert settle(lambda: len(busy.tracker) == 1)
        (seen,) = busy.tracker._seen.values()
        assert seen.block is None and seen.areas == ()
        assert "parent_mom" not in busy.tracker._seen
        sam.send_json({"type": "presence", **KIRKWOOD_400})  # too soon: ignored
        clock[0] += timedelta(minutes=3)
        sam.send_json({"type": "presence", **KIRKWOOD_400})
        assert settle(lambda: busy.tracker._seen["student_sam"].areas == ("kirkwood",))


# Task 7: the busy list over the API and the socket.


def crowd(app: Any, people: int, lat: float = 39.16655, lon: float = -86.5290) -> None:
    for i in range(people):
        assert app.state.hub.busy.check_in(f"made-up-{i}", lat, lon)


def bearer(client: TestClient, who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(client, who)}"}


def test_four_people_show_nothing_and_five_show_busy_without_counts(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    crowd(app, 4)
    empty = client.get("/api/busy", headers=bearer(client, "student_sam")).json()
    assert empty["blocks"] == [] and empty["areas"] == []
    app.state.hub.busy.check_in("made-up-4", 39.16655, -86.5290)
    found = client.get("/api/busy", headers=bearer(client, "parent_mom")).json()
    (block,) = found["blocks"]
    (area,) = found["areas"]
    assert block["level"] == "busy" and block["name"]
    assert area["id"] == "kirkwood" and area["name"] == "Kirkwood Avenue" and area["polygon"]
    text = str(found)
    assert "made-up" not in text and "count" not in text and "39.16655" not in text


def test_the_console_sees_every_place_and_others_are_refused(api: tuple[Any, TestClient]) -> None:
    app, client = api
    crowd(app, 15)
    listed = client.get("/api/console/busy", headers=bearer(client, "console")).json()
    assert listed["areas"][0]["level"] == "very_busy"
    by_id = {p["id"]: p["level"] for p in listed["places"]}
    assert by_id["kirkwood"] == "very_busy" and by_id["memorial_stadium"] is None
    assert client.get("/api/busy", headers=bearer(client, "console")).status_code == 403
    assert client.get("/api/console/busy", headers=bearer(client, "student_sam")).status_code == 403
    assert client.get("/api/busy").status_code == 401


def test_the_busy_list_reaches_open_screens_only_when_it_changes(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    hub = app.state.hub
    with client, client.websocket_connect(f"/ws?token={token(client, 'parent_mom')}") as mom:
        until(mom, "hello")
        crowd(app, 5)
        portal = client.portal
        assert portal is not None
        assert portal.call(hub.broadcast_busy)
        message = until(mom, "busy")
        assert message["areas"][0]["level"] == "busy" and "made-up" not in str(message)
        assert not portal.call(hub.broadcast_busy)  # unchanged: nothing sent
