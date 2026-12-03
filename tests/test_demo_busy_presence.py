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
