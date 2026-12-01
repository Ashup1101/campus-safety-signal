"""Delete account: everything the account owns goes, in one step. Made-up accounts."""

from pathlib import Path

from demo_target import rows, store_at, tables
from test_demo_links import app_and_client, signed_in

ZONE = {"name": "Dorm", "lat": 39.17, "lon": -86.52, "radius_m": 300}


def test_delete_removes_every_row_the_account_owns(tmp_path: Path) -> None:
    app, client = app_and_client(tmp_path)
    store = app.state.store  # type: ignore[attr-defined]
    pat = signed_in(client, store, "pat@example.test", "parent", "Pat")
    kim = signed_in(client, store, "kim@example.test", "student", "Kim")
    invite = client.post(
        "/api/invites", headers=pat, json={"student_email": "kim@example.test"}
    ).json()
    client.post(f"/api/invites/{invite['id']}/accept", headers=kim)
    client.post("/api/zones", headers=pat, json=ZONE)
    # Pilot tables (Sprint 11): a consent, the subscription and its confirm token, a survey.
    assert (
        client.post("/api/consents/digests", headers=pat, json={"granted": True}).status_code == 200
    )
    assert (
        client.post("/api/surveys/signup", headers=pat, json={"answers": [4, 4, 4]}).status_code
        == 201
    )
    assert client.post("/api/feedback", headers=pat, json={"text": "ok"}).status_code == 201
    # v19 data (v21 check): a notification choice too, so every table holds a row for Pat.
    assert (
        client.put("/api/notification-prefs", headers=pat, json={"weather": False}).status_code
        == 200
    )
    pat_id = store.account_by_email("pat@example.test").id
    assert store.subscription(pat_id, "digests") == "pending_confirm"
    assert client.delete("/api/me", headers=pat).status_code == 204
    target = store_at(tmp_path / "d")
    for table in tables(target):
        for row in rows(target, table):
            assert pat_id not in row and "pat@example.test" not in row, table
    assert client.get("/api/mailbox", headers=pat).status_code == 401  # signed out
    assert store.students_of(pat_id) == []
    again = client.post(
        "/api/signup", json={"email": "pat@example.test", "role": "parent", "display_name": "Pat"}
    )
    assert again.status_code == 202  # the same email can start fresh


def test_delete_account_removes_its_phones(tmp_path: Path) -> None:
    app, client = app_and_client(tmp_path)
    store = app.state.store  # type: ignore[attr-defined]
    pat = signed_in(client, store, "pat2@example.test", "parent", "Pat")
    client.post("/api/consents/push", headers=pat, json={"granted": True})
    client.post(
        "/api/devices", headers=pat, json={"expo_token": "ExponentPushToken[patphone0123456]"}
    )
    pat_id = store.account_by_email("pat2@example.test").id
    assert store.devices_of(pat_id) != []
    client.delete("/api/me", headers=pat)
    assert store.devices_of(pat_id) == [] and store.device_count() == 0
