"""Students and parents send short feedback from the app; the console reads it without names."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import Settings


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
    )
    return TestClient(create_app(settings))


def login(client: TestClient, account_id: str) -> dict[str, str]:
    token = client.post("/api/login", json={"account_id": account_id}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_feedback_round_trip_newest_first_without_names(client: TestClient) -> None:
    sam, mom, console = (login(client, a) for a in ("student_sam", "parent_mom", "console"))
    assert (
        client.post("/api/feedback", headers=sam, json={"text": " Map is slow "}).status_code == 201
    )
    assert client.post("/api/feedback", headers=mom, json={"text": "Love it"}).status_code == 201
    listed = client.get("/api/console/feedback", headers=console).json()
    assert [(f["role"], f["text"]) for f in listed] == [
        ("parent", "Love it"),
        ("student", "Map is slow"),
    ]
    assert all(set(f) == {"role", "text", "created_at"} for f in listed)  # never who sent it
    assert client.get("/api/console/feedback", headers=sam).status_code == 403


def test_feedback_limits(client: TestClient) -> None:
    sam = login(client, "student_sam")
    for text in ("", "   ", "x" * 1001):
        assert client.post("/api/feedback", headers=sam, json={"text": text}).status_code == 422
    assert client.post("/api/feedback", json={"text": "hi"}).status_code == 401
    for n in range(5):
        assert client.post("/api/feedback", headers=sam, json={"text": f"n{n}"}).status_code == 201
    too_many = client.post("/api/feedback", headers=sam, json={"text": "sixth"})
    assert too_many.status_code == 429 and "tomorrow" in too_many.json()["detail"]
    mom = login(client, "parent_mom")
    assert client.post("/api/feedback", headers=mom, json={"text": "x" * 1000}).status_code == 201


@pytest.mark.parametrize(
    "text",
    [
        "Email me at kim@example.test",
        "see hxxps://example[.]test/x",
        "call 812 555 0199",
        "hi\u200bthere",
    ],
)
def test_feedback_never_keeps_contact_details(client: TestClient, text: str) -> None:
    sam = login(client, "student_sam")
    response = client.post("/api/feedback", headers=sam, json={"text": text})
    assert response.status_code == 422 and "leave out" in response.json()["detail"]
    console = login(client, "console")
    assert client.get("/api/console/feedback", headers=console).json() == []


def test_feedback_is_kept_90_days(client: TestClient) -> None:
    from datetime import UTC, datetime, timedelta

    store = client.app.state.store  # type: ignore[attr-defined]
    sam = store.account("student_sam")
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert store.add_feedback(sam, "old note about the map", now - timedelta(days=91))
    assert store.add_feedback(sam, "recent note about the map", now - timedelta(days=1))
    assert store.expire_feedback(now, days=90) == 1
    assert [f["text"] for f in store.feedback()] == ["recent note about the map"]
