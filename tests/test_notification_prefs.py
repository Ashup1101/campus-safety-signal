"""Students and parents choose which kinds of alerts reach their phones as a push."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import Settings
from demo_server.store import NOTIFICATION_KINDS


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


def test_defaults_on_and_choices_are_kept(client: TestClient) -> None:
    sam = login(client, "student_sam")
    assert client.get("/api/notification-prefs", headers=sam).json() == dict.fromkeys(
        NOTIFICATION_KINDS, True
    )
    changed = client.put(
        "/api/notification-prefs", headers=sam, json={"weather": False, "notes": False}
    )
    assert changed.status_code == 200
    assert changed.json()["weather"] is False and changed.json()["emergency"] is True
    mom = login(client, "parent_mom")
    assert (
        client.get("/api/notification-prefs", headers=mom).json()["weather"] is True
    )  # per person


def test_unknown_kinds_console_and_strangers_are_refused(client: TestClient) -> None:
    sam = login(client, "student_sam")
    assert (
        client.put("/api/notification-prefs", headers=sam, json={"sports": False}).status_code
        == 422
    )
    console = login(client, "console")
    assert client.get("/api/notification-prefs", headers=console).status_code == 403
    assert client.get("/api/notification-prefs").status_code == 401


def test_the_app_offers_exactly_the_server_kinds() -> None:
    app_file = Path(__file__).resolve().parents[1] / "apps/mobile/src/notificationChoices.ts"
    offered = re.findall(r'kind: "(\w+)"', app_file.read_text())
    assert tuple(offered) == NOTIFICATION_KINDS
