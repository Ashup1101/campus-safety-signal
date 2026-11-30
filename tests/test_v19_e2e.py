"""Sprint 19 end to end over the API: push choices per kind, the alert list, feedback and the
campus numbers. Made-up phones and a fake push sender; nothing leaves the test."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from campus_safety.official.alerts import OfficialAlert
from demo_server.app import create_app
from demo_server.push import FakePushSender, PushChannel
from demo_server.seed import Settings

NOW = datetime(2026, 11, 30, 18, tzinfo=UTC)


def phone(account_id: str) -> str:
    return f"ExponentPushToken[{account_id.replace('_', '')}aaaaaaaaaaaa]"


def login(client: TestClient, account_id: str) -> dict[str, str]:
    token = client.post("/api/login", json={"account_id": account_id}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_choices_feedback_and_numbers_end_to_end(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
    )
    client = TestClient(create_app(settings))
    state: Any = client.app.state  # type: ignore[attr-defined]
    fake = FakePushSender()
    state.hub.push = PushChannel(state.store, fake, lambda: NOW)
    for account_id in ("student_sam", "student_alex"):
        state.store.add_device(phone(account_id), account_id, "ios", NOW)

    sam, alex = login(client, "student_sam"), login(client, "student_alex")
    assert (
        client.put("/api/notification-prefs", headers=sam, json={"weather": False}).status_code
        == 200
    )
    assert (
        client.put("/api/notification-prefs", headers=alex, json={"emergency": False}).status_code
        == 200
    )

    official = OfficialAlert(
        source="iu_rave_feed",
        kind="web_page",
        text="Made-up alert: avoid the area near a made-up street.",
        verification="official",
        status="Severe",
        official_at=NOW,
    )
    asyncio.run(state.hub.publish(official))
    reached = {m.to for m in fake.sent}
    assert phone("student_sam") in reached  # muted weather, not emergency
    assert phone("student_alex") not in reached  # muted emergency: no push...
    listed = client.get("/api/alerts", headers=alex).json()
    assert [a["text"] for a in listed] == [official.text]  # ...but still in the list, verbatim

    weather = OfficialAlert(
        source="made_up_weather",
        kind="web_page",
        text="Made-up tornado warning until 7 PM.",
        verification="official",
        status="Severe",
        official_at=NOW,
        category="weather",
    )
    fake.sent.clear()
    asyncio.run(state.hub.publish(weather))
    reached = {m.to for m in fake.sent}
    assert phone("student_alex") in reached and phone("student_sam") not in reached

    assert (
        client.post("/api/feedback", headers=sam, json={"text": "Pop-up helped"}).status_code == 201
    )
    console = login(client, "console")
    assert client.get("/api/console/feedback", headers=console).json()[0]["text"] == "Pop-up helped"

    contacts = client.get("/api/campus").json()["contacts"]
    assert contacts[0]["label"] == "IUPD" and contacts[0]["tel"] == "812-855-4111"
    assert all(c["source"].startswith("https://") for c in contacts)
