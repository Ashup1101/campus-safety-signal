"""Crowded here (v26 Task 3): a student's one-tap report and undo. Students only; the point is
placed and dropped, never echoed or logged; limits answer in words. Made-up people."""

import logging
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from test_demo_links import signed_in

from demo_server.app import create_app
from demo_server.seed import Settings

KIRKWOOD_400 = {"lat": 39.16655, "lon": -86.5290}  # inside the "Kirkwood Avenue" area
FAR = {"lat": 39.1000, "lon": -86.4000}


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


def bearer(client: TestClient, who: str) -> dict[str, str]:
    token = client.post("/api/login", json={"account_id": who}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_only_students_report(api: tuple[Any, TestClient]) -> None:
    _, client = api
    assert client.post("/api/crowd-reports", json=KIRKWOOD_400).status_code == 401
    for who in ("parent_mom", "console"):
        refused = client.post("/api/crowd-reports", headers=bearer(client, who), json=KIRKWOOD_400)
        assert refused.status_code == 403


def test_a_report_names_the_place_and_never_echoes_the_point(
    api: tuple[Any, TestClient], caplog: pytest.LogCaptureFixture
) -> None:
    app, client = api
    with caplog.at_level(logging.DEBUG):
        sent = client.post(
            "/api/crowd-reports", headers=bearer(client, "student_sam"), json=KIRKWOOD_400
        )
    assert sent.status_code == 200
    body = sent.json()
    assert body["place"] == "Kirkwood Avenue" and body["until"]
    assert "39.16655" not in sent.text and "39.16655" not in caplog.text
    assert len(app.state.hub.busy.reports) == 1


def test_far_bad_and_too_soon_are_refused_in_words(api: tuple[Any, TestClient]) -> None:
    app, client = api
    sam = bearer(client, "student_sam")
    far = client.post("/api/crowd-reports", headers=sam, json=FAR)
    assert far.status_code == 409 and "not at a place" in far.json()["detail"]
    assert len(app.state.hub.busy.reports) == 0
    bad = client.post("/api/crowd-reports", headers=sam, json={"lat": 200, "lon": 0})
    assert bad.status_code == 422
    assert client.post("/api/crowd-reports", headers=sam, json=KIRKWOOD_400).status_code == 200
    again = client.post("/api/crowd-reports", headers=sam, json=KIRKWOOD_400)
    assert again.status_code == 429
    assert again.json()["detail"] == "You already reported. You can report again in 2 minutes."


def test_undo_removes_the_report_once(api: tuple[Any, TestClient]) -> None:
    app, client = api
    sam = bearer(client, "student_sam")
    client.post("/api/crowd-reports", headers=sam, json=KIRKWOOD_400)
    assert client.delete("/api/crowd-reports", headers=sam).json() == {"removed": True}
    assert client.delete("/api/crowd-reports", headers=sam).json() == {"removed": False}
    assert len(app.state.hub.busy.reports) == 0


def test_deleting_the_account_forgets_its_report(api: tuple[Any, TestClient]) -> None:
    app, client = api
    kim = signed_in(client, app.state.store, "kim@example.test", "student", "Kim")
    assert client.post("/api/crowd-reports", headers=kim, json=KIRKWOOD_400).status_code == 200
    assert client.delete("/api/me", headers=kim).status_code == 204
    assert len(app.state.hub.busy.reports) == 0


def test_too_many_this_hour_says_how_long_to_wait() -> None:
    from datetime import timedelta

    from campus_safety.busy import Refusal
    from demo_server.app import refusal_words

    words = refusal_words(Refusal("too_many", timedelta(minutes=41, seconds=10)))
    assert words == "You've reported 6 times this hour. You can report again in 42 minutes."
    assert refusal_words(Refusal("too_soon", timedelta(seconds=20))).endswith("in 1 minute.")


# Task 4: reported places reach open screens at once, only when the list changed.


def until(socket: Any, kind: str, limit: int = 40) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = socket.receive_json()
        if message.get("type") == kind:
            return message
    raise AssertionError(f"no {kind}")


def test_the_fifth_report_and_an_undo_go_out_at_once(api: tuple[Any, TestClient]) -> None:
    app, client = api
    places = app.state.hub.busy
    for i in range(4):
        assert places.report(f"made-up-{i}", 39.16655, -86.5290) == "Kirkwood Avenue"
    mom = bearer(client, "parent_mom")["Authorization"].split()[1]
    with client, client.websocket_connect(f"/ws?token={mom}") as socket:
        until(socket, "hello")
        sam = bearer(client, "student_sam")
        assert client.post("/api/crowd-reports", headers=sam, json=KIRKWOOD_400).status_code == 200
        message = until(socket, "busy")
        assert [p["id"] for p in message["reported"]] == ["kirkwood", "kirkwood_400"]
        assert message["reports_enabled"] is True and "made-up" not in str(message)
        assert client.delete("/api/crowd-reports", headers=sam).json() == {"removed": True}
        assert until(socket, "busy")["reported"] == []
        portal = client.portal
        assert portal is not None
        assert not portal.call(app.state.hub.broadcast_busy)  # unchanged: nothing sent


# Task 5: the IUPD switch.


def test_only_the_console_switches_reports(api: tuple[Any, TestClient]) -> None:
    _, client = api
    for who in ("student_sam", "parent_mom"):
        refused = client.post("/api/console/crowd-switch/off", headers=bearer(client, who))
        assert refused.status_code in (401, 403)
    assert client.post("/api/console/crowd-switch/off").status_code == 401


def test_switching_off_refuses_clears_and_tells_open_screens(api: tuple[Any, TestClient]) -> None:
    app, client = api
    for i in range(5):
        app.state.hub.busy.report(f"made-up-{i}", 39.16655, -86.5290)
    console = bearer(client, "console")
    mom = bearer(client, "parent_mom")["Authorization"].split()[1]
    with client, client.websocket_connect(f"/ws?token={mom}") as socket:
        until(socket, "hello")
        off = client.post("/api/console/crowd-switch/off", headers=console)
        assert off.json() == {"enabled": False}
        told = until(socket, "busy")
        assert told["reported"] == [] and told["reports_enabled"] is False
        assert len(app.state.hub.busy.reports) == 0
        sam = bearer(client, "student_sam")
        refused = client.post("/api/crowd-reports", headers=sam, json=KIRKWOOD_400)
        assert refused.status_code == 403
        assert refused.json()["detail"] == "Crowded reports are switched off."
        listed = client.get("/api/busy", headers=sam).json()
        assert listed["reports_enabled"] is False and listed["reported"] == []
        on = client.post("/api/console/crowd-switch/on", headers=console)
        assert on.json() == {"enabled": True}
        sent = client.post("/api/crowd-reports", headers=sam, json=KIRKWOOD_400)
        assert sent.status_code == 200
        assert len(app.state.hub.busy.reports) == 1  # starts empty: only Sam's new report


def test_the_switch_survives_a_restart_and_the_config_can_keep_reports_off(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
    )
    client = TestClient(create_app(settings))
    client.post("/api/console/crowd-switch/off", headers=bearer(client, "console"))
    again = create_app(settings)
    assert again.state.hub.busy.reports_enabled is False
    config = yaml.safe_load((Path("configs") / "campus.yaml").read_text())
    off_file = tmp_path / "campus.yaml"
    off_file.write_text(yaml.safe_dump({**config, "crowd_reports": False}))
    kept_off = create_app(
        Settings(
            data_dir=tmp_path / "d2",
            warehouse=tmp_path / "n.duckdb",
            tiles=tmp_path / "t",
            manual=tmp_path / "none.yaml",
            campus_config=off_file,
        )
    )
    other = TestClient(kept_off)
    on = other.post("/api/console/crowd-switch/on", headers=bearer(other, "console"))
    assert on.json() == {"enabled": False}


# Task 10: the console's Busy now panel lists reported places and the switch state, no counts.


def test_the_console_list_carries_reported_places_and_the_switch(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    for i in range(5):
        app.state.hub.busy.report(f"made-up-{i}", 39.16655, -86.5290)
    console = bearer(client, "console")
    listed = client.get("/api/console/busy", headers=console).json()
    assert [p["id"] for p in listed["reported"]] == ["kirkwood", "kirkwood_400"]
    assert listed["reports_enabled"] is True and listed["reports_configured"] is True
    assert "made-up" not in str(listed) and "count" not in str(listed)
    client.post("/api/console/crowd-switch/off", headers=console)
    off = client.get("/api/console/busy", headers=console).json()
    assert off["reported"] == [] and off["reports_enabled"] is False


# Task 11: the demo helper (local demo only) makes labelled test students report at an area.


def test_the_demo_crowd_helper_fills_and_clears_an_area(api: tuple[Any, TestClient]) -> None:
    app, client = api
    console = bearer(client, "console")
    refused = client.post(
        "/api/console/demo-crowd", headers=bearer(client, "student_sam"), json={"area": "imu"}
    )
    assert refused.status_code == 403
    missing = client.post("/api/console/demo-crowd", headers=console, json={"area": "nowhere"})
    assert missing.status_code == 404
    made = client.post(
        "/api/console/demo-crowd", headers=console, json={"area": "kirkwood", "people": 5}
    )
    assert made.json() == {"place": "Kirkwood Avenue", "people": 5}
    again = client.post("/api/console/demo-crowd", headers=console, json={"area": "imu"})
    assert again.json() == {"place": "Indiana Memorial Union", "people": 5}  # re-runs work
    listed = client.get("/api/console/busy", headers=console).json()
    assert {p["id"] for p in listed["reported"] if p["kind"] == "area"} == {"imu"}
    cleared = client.request("DELETE", "/api/console/demo-crowd", headers=console)
    assert cleared.json() == {"removed": 5}
    assert len(app.state.hub.busy.reports) == 0


def test_the_demo_crowd_command_checks_the_number_of_people() -> None:
    from demo_server.cli import main

    assert main(["crowd", "--area", "imu", "--people", "0"]) == 2  # 1 to 20 only, before any call


def test_the_demo_crowd_helper_is_gone_on_a_hosted_server(
    api: tuple[Any, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client = api
    console = bearer(client, "console")  # demo logins exist only locally, so sign in first
    monkeypatch.setattr(Settings, "hosted", property(lambda self: True))
    made = client.post("/api/console/demo-crowd", headers=console, json={"area": "imu"})
    assert made.status_code == 404
    assert client.request("DELETE", "/api/console/demo-crowd", headers=console).status_code == 404
    assert len(app.state.hub.busy.reports) == 0
