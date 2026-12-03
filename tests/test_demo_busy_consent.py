"""Busy-now consent (v25 Task 1): off by default, even for the demo personas; asked and kept like
every other consent; withdrawing turns it off at once. Both databases."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from demo_server import consents
from demo_server.app import create_app
from demo_server.seed import Settings


def client_for(tmp_path: Path) -> tuple[Any, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
    )
    app = create_app(settings)
    return app, TestClient(app)


def auth(client: TestClient, who: str) -> dict[str, str]:
    token = client.post("/api/login", json={"account_id": who}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_busy_now_is_off_until_the_student_says_yes(tmp_path: Path) -> None:
    app, client = client_for(tmp_path)
    store = app.state.store
    sam = store.account("student_sam")
    assert not consents.allowed(store, sam, "busy_now")  # demo personas too
    assert consents.allowed(store, sam, "notes")  # other consents unchanged for personas
    headers = auth(client, "student_sam")
    listed = {c["kind"]: c["state"] for c in client.get("/api/consents", headers=headers).json()}
    assert listed["busy_now"] == "not_asked"
    yes = client.post("/api/consents/busy_now", headers=headers, json={"granted": True})
    assert yes.json()["state"] == "granted" and consents.allowed(store, sam, "busy_now")
    no = client.post("/api/consents/busy_now", headers=headers, json={"granted": False})
    assert no.json()["state"] == "withdrawn" and not consents.allowed(store, sam, "busy_now")
