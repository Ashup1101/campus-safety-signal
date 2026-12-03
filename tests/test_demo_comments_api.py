"""Live comments API (v24 Task 4) on SQLite and Postgres: students nearby post while the alert is
live; refused with a reason, held for review, or shown to every reader without who. Rate limits,
closed threads, the global switch, reports and withdrawal. Made-up text; location never saved."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from campus_safety.official.alerts import OfficialAlert
from demo_server import notes_api
from demo_server.app import create_app
from demo_server.comments_api import CLOSED, LABEL, SWITCHED_OFF
from demo_server.seed import Settings

KIRKWOOD_400 = {"lat": 39.16655, "lon": -86.5290}  # on the hand-drawn 400 block
FAR = {"lat": 39.20, "lon": -86.60}


def alert(status: str) -> OfficialAlert:
    return OfficialAlert(
        source="feed",
        kind="web_page",
        text="DRILL: Police activity in the 400 block of E Kirkwood Ave. Avoid the area.",
        verification="drill",
        official_at=None,
        status=status,
    )


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, TestClient]:
    monkeypatch.setattr(notes_api, "names_detector", lambda text: [])
    app = create_app(
        Settings(
            data_dir=tmp_path / "d",
            warehouse=tmp_path / "n.duckdb",
            tiles=tmp_path / "t",
            manual=tmp_path / "none.yaml",
        )
    )
    app.state.store.add_alert("a1", alert("Severe"), datetime.now(UTC), "t1")
    return app, TestClient(app)


def auth(client: TestClient, who: str) -> dict[str, str]:
    token = client.post("/api/login", json={"account_id": who}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def comment(client: TestClient, who: str, text: str, where: dict[str, float] = KIRKWOOD_400) -> Any:
    body = {"text": text, **where}
    return client.post("/api/threads/t1/comments", headers=auth(client, who), json=body)


def read(client: TestClient, who: str) -> dict[str, Any]:
    found: dict[str, Any] = client.get("/api/threads/t1/comments", headers=auth(client, who)).json()
    return found


def test_a_nearby_student_posts_and_everyone_reads_it_without_who(
    api: tuple[Any, TestClient],
) -> None:
    _, client = api
    made = comment(client, "student_sam", "Police tape across Kirkwood at Dunn")
    assert made.status_code == 201 and made.json()["state"] == "visible"
    seen = read(client, "parent_mom")
    assert seen["label"] == LABEL and seen["open"] and not seen["can_post"]
    (shown,) = seen["comments"]
    assert (
        shown["text"] == "Police tape across Kirkwood at Dunn" and shown["by"] == "student nearby"
    )
    assert "account_id" not in shown and not shown["mine"]
    assert read(client, "student_sam")["comments"][0]["mine"]
    assert comment(client, "parent_mom", "Made-up parent comment").status_code == 403


def test_refused_held_far_and_too_soon(api: tuple[Any, TestClient]) -> None:
    _, client = api
    assert comment(client, "student_sam", "Made-up", FAR).status_code == 400
    phone = comment(client, "student_sam", "call 812-555-0100")
    assert phone.status_code == 422 and phone.json()["detail"] == "Please leave out phone numbers."
    over = comment(client, "student_sam", "it's safe now")
    assert over.status_code == 422 and "Only IU" in over.json()["detail"]
    held = comment(client, "student_alex", "heard a gun near the library")
    assert held.status_code == 202 and held.json()["message"] == "Held for review"
    assert read(client, "parent_mom")["comments"] == []  # held: nobody else sees it
    assert [c["state"] for c in read(client, "student_alex")["comments"]] == ["held"]
    assert comment(client, "student_sam", "Road closed at 7th").status_code == 201
    soon = comment(client, "student_sam", "Road still closed at 7th")
    assert soon.status_code == 429 and "every 2 minutes" in soon.json()["detail"]


def test_five_per_alert_closed_threads_the_switch_and_over_alerts(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    store = app.state.store
    long_ago = datetime.now(UTC) - timedelta(hours=1)
    for n in range(5):
        store.add_comment("t1", "student_sam", f"Made-up {n}", "visible", True, long_ago)
    capped = comment(client, "student_sam", "Made-up sixth")
    assert capped.status_code == 429 and "5 comments per alert" in capped.json()["detail"]
    store.set_comments_open("t1", False)
    closed = comment(client, "student_alex", "Made-up")
    assert closed.status_code == 403 and closed.json()["detail"] == CLOSED
    assert not read(client, "parent_mom")["open"]
    store.set_comments_open("t1", True)
    store.set_setting("comments_enabled", "off")
    off = comment(client, "student_alex", "Made-up")
    assert off.status_code == 403 and off.json()["detail"] == SWITCHED_OFF
    assert read(client, "parent_mom")["comments"] == []
    store.set_setting("comments_enabled", "on")
    store.add_alert("a2", alert("Normal"), datetime.now(UTC), "t1")  # IU's all-clear
    assert comment(client, "student_alex", "Made-up").status_code == 409


def test_three_reports_hide_and_only_the_poster_withdraws(api: tuple[Any, TestClient]) -> None:
    _, client = api
    made = comment(client, "student_sam", "Crowd near the fountain").json()
    path = f"/api/comments/{made['id']}/report"
    assert client.post(path, headers=auth(client, "student_sam")).status_code == 400  # own
    assert client.post(path, headers=auth(client, "student_alex")).json() == {"hidden": False}
    assert client.post(path, headers=auth(client, "student_alex")).status_code == 409
    assert client.post(path, headers=auth(client, "parent_mom")).json() == {"hidden": False}
    assert client.post(path, headers=auth(client, "parent_dad")).json() == {"hidden": True}
    assert read(client, "parent_mom")["comments"] == []
    other = comment(client, "student_alex", "Road closed at Dunn").json()
    gone = f"/api/comments/{other['id']}"
    assert client.delete(gone, headers=auth(client, "student_sam")).status_code == 404
    assert client.delete(gone, headers=auth(client, "student_alex")).status_code == 204
    assert read(client, "parent_mom")["comments"] == []


def until(socket: Any, kind: str, limit: int = 40) -> dict[str, Any]:
    for _ in range(limit):
        message: dict[str, Any] = socket.receive_json()
        if message.get("type") == kind:
            return message
    raise AssertionError(f"no {kind} message")


def test_a_comment_reaches_another_viewer_live_and_hiding_it_too(
    api: tuple[Any, TestClient],
) -> None:
    _, client = api
    with client, client.websocket_connect(f"/ws?token={token(client, 'parent_mom')}") as mom:
        made = comment(client, "student_sam", "Police tape across Kirkwood at Dunn")
        assert made.status_code == 201
        live = until(mom, "comment")["comment"]
        assert (live["thread_id"], live["text"], live["by"]) == (
            "t1",
            "Police tape across Kirkwood at Dunn",
            "student nearby",
        )
        assert "account_id" not in live
        path = f"/api/comments/{made.json()['id']}/report"
        for who in ("student_alex", "parent_dad", "parent_mom"):
            client.post(path, headers=auth(client, who))
        hidden = until(mom, "comment_hidden")
        assert (hidden["thread_id"], hidden["id"]) == ("t1", made.json()["id"])
        held = comment(client, "student_alex", "heard a gun near the library")
        assert held.status_code == 202  # held comments are never sent to anyone


def token(client: TestClient, who: str) -> str:
    return str(client.post("/api/login", json={"account_id": who}).json()["token"])


def test_the_console_moderates_closes_and_switches_comments_off(
    api: tuple[Any, TestClient],
) -> None:
    _, client = api
    desk = auth(client, "console")
    assert (
        client.get("/api/console/comments", headers=auth(client, "parent_mom")).status_code == 403
    )
    held = comment(client, "student_sam", "heard a gun near the library").json()
    queue = client.get("/api/console/comments", headers=desk).json()
    (item,) = queue["comments"]
    assert (item["id"], item["state"], item["role"]) == (held["id"], "held", "student")
    assert "account_id" not in item
    with client, client.websocket_connect(f"/ws?token={token(client, 'parent_mom')}") as mom:
        shown = client.post(f"/api/console/comments/{held['id']}/show", headers=desk)
        assert shown.json() == {"state": "visible"}
        assert until(mom, "comment")["comment"]["id"] == held["id"]
        client.post(f"/api/console/comments/{held['id']}/hide", headers=desk)
        assert until(mom, "comment_hidden")["id"] == held["id"]
        closed = client.post("/api/console/threads/t1/comments/close", headers=desk)
        assert closed.json() == {"open": False}
        assert until(mom, "comments_closed") == {
            "type": "comments_closed",
            "thread_id": "t1",
            "open": False,
        }
        assert comment(client, "student_alex", "Made-up").json()["detail"] == CLOSED
        client.post("/api/console/threads/t1/comments/open", headers=desk)
        assert client.post("/api/console/comments-switch/off", headers=desk).json() == {
            "enabled": False
        }
        assert comment(client, "student_alex", "Made-up").json()["detail"] == SWITCHED_OFF
        assert client.post("/api/console/comments-switch/on", headers=desk).json() == {
            "enabled": True
        }


def test_street_names_are_not_refused_as_peoples_names(
    api: tuple[Any, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, client = api
    # A detector that, like Presidio, takes some street names for people's names.
    monkeypatch.setattr(
        notes_api,
        "names_detector",
        lambda text: [n for n in ("Kirkwood", "Jordan Avery") if n in text],
    )
    assert comment(client, "student_sam", "Police tape across Kirkwood").status_code == 201
    person = comment(client, "student_alex", "Jordan Avery is outside")
    assert person.status_code == 422 and person.json()["detail"] == "Please leave out names."


def test_the_watchdog_holds_junk_and_pauses_a_repeat_offender(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    store = app.state.store
    desk = auth(client, "console")
    with client:
        assert comment(client, "student_sam", "Police tape across Kirkwood").status_code == 201
        long_ago = datetime.now(UTC) - timedelta(hours=1)
        for text in ("zzzzzzzzzz", "follow me on insta: @madeup"):
            store.add_comment("t1", "student_alex", "Made-up earlier", "visible", True, long_ago)
            client.app.state.watchdog.review("student_alex", "t1", text, datetime.now(UTC))  # type: ignore[attr-defined]
        copy = comment(client, "student_alex", "Police tape across Kirkwood!!")
        assert copy.status_code == 202  # a near-copy: held, and the third strike
        listed = client.get("/api/console/watchdog", headers=desk).json()["paused"]
        assert [(p["account"], p["role"]) for p in listed] == [("student_alex", "student")]
        assert "Paused by the watchdog" in listed[0]["reason"]
        assert client.app.state.store.banned("student_alex", datetime.now(UTC))  # type: ignore[attr-defined]
        lifted = client.post("/api/console/watchdog/student_alex/lift", headers=desk)
        assert lifted.json() == {"lifted": True}
        assert client.get("/api/console/watchdog", headers=desk).json() == {"paused": []}
        assert (
            client.get("/api/console/watchdog", headers=auth(client, "parent_mom")).status_code
            == 403
        )
