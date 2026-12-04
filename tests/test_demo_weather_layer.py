"""Weather on the map (v25 Task 8): CAP area polygons are kept with weather alerts, sent with the
card, and listed while the warning is in force; drills and replays for test accounts only.
Made-up warnings and shapes. Both databases."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from campus_safety.official import common
from campus_safety.official.alerts import OfficialAlert
from campus_safety.official.common import Item
from demo_server.app import create_app
from demo_server.seed import Settings
from demo_server.store import Account, polygons_json

RING = ((39.10, -86.60), (39.25, -86.60), (39.25, -86.45), (39.10, -86.45))


def warning(
    *, ends: datetime, status: str = "Severe", verification: str = "official", **more: Any
) -> OfficialAlert:
    return OfficialAlert(
        source="fema_ipaws",
        kind="ipaws",
        text="Made-up tornado warning for the county until later tonight.",
        verification=verification,  # type: ignore[arg-type]
        official_at=datetime.now(UTC),
        status=status,
        category="weather",
        event="Tornado Warning",
        sender_name="NWS Made-up",
        expires_at=ends,
        polygons=(RING,),
        **more,
    )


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


def test_items_carry_polygons_into_alerts_and_json_is_capped() -> None:
    item = Item("x1", "Made-up warning", None, "Severe", polygons=(RING,))
    made = common.to_alert(item, source="fema_ipaws", kind="ipaws", all_clear_words=("Cancel",))
    assert made.polygons == (RING,)
    assert polygons_json(()) is None
    assert polygons_json((((39.1, -86.5), (39.2, -86.5)),)) is None  # not a ring
    many = tuple(tuple((39.1 + i / 1000, -86.5) for i in range(300)) for _ in range(20))
    stored = polygons_json(many)
    assert stored is not None and stored.count("],[[") == 9  # 10 rings at most
    assert (
        polygons_json(((((39.123456, -86.987654)),) * 3,))
        == "[[[39.1235,-86.9877]" + (",[39.1235,-86.9877]" * 2) + "]]"
    )


def test_open_warnings_list_their_areas_until_they_end(api: tuple[Any, TestClient]) -> None:
    app, client = api
    store, hub = app.state.store, app.state.hub
    store.add_account(Account("student_real", "student", "Made Up", True))
    soon = datetime.now(UTC) + timedelta(hours=1)
    with client:
        real_headers = bearer(client, "student_real")  # signed in, then made a real account
        store.add_account(Account("student_real", "student", "Made Up", False))
        portal = client.portal
        assert portal is not None
        body = portal.call(hub.publish, warning(ends=soon))
        assert body["polygons"] == [[list(p) for p in RING]]
        portal.call(hub.publish, warning(ends=soon - timedelta(hours=2), external_id="old"))
        listed = client.get("/api/weather/open", headers=bearer(client, "parent_mom")).json()
        (open_,) = listed["warnings"]
        assert open_["event"] == "Tornado Warning" and open_["test"] is False
        assert open_["polygons"] == [[list(p) for p in RING]]
        portal.call(hub.publish, warning(ends=soon, verification="drill", external_id="d1"))
        real = client.get("/api/weather/open", headers=real_headers).json()
        test = client.get("/api/weather/open", headers=bearer(client, "student_sam")).json()
        assert client.get("/api/weather/open").status_code == 401
    assert [w["test"] for w in real["warnings"]] == [False]  # the drill is test accounts only
    assert sorted(w["test"] for w in test["warnings"]) == [False, True]


def test_a_cancelled_warning_leaves_the_map(api: tuple[Any, TestClient]) -> None:
    app, client = api
    hub = app.state.hub
    soon = datetime.now(UTC) + timedelta(hours=1)
    with client:
        portal = client.portal
        assert portal is not None
        first = portal.call(hub.publish, warning(ends=soon, external_id="w1"))
        portal.call(
            hub.publish,
            warning(ends=soon, status="Cancel", external_id="w2", references=("w1",)),
        )
        listed = client.get("/api/weather/open", headers=bearer(client, "student_sam")).json()
    assert first["polygons"] and listed["warnings"] == []


def test_the_console_lists_warnings_in_force_with_source_and_drills(
    api: tuple[Any, TestClient],
) -> None:
    app, client = api
    hub = app.state.hub
    soon = datetime.now(UTC) + timedelta(hours=1)
    with client:
        portal = client.portal
        assert portal is not None
        portal.call(hub.publish, warning(ends=soon, external_id="w1"))
        portal.call(hub.publish, warning(ends=soon, verification="drill", external_id="d1"))
        portal.call(hub.publish, warning(ends=soon - timedelta(hours=2), external_id="old"))
        portal.call(hub.publish, warning(ends=soon, external_id="c1"))
        portal.call(
            hub.publish,
            warning(ends=soon, status="Cancel", external_id="c2", references=("c1",)),
        )
        listed = client.get("/api/console/weather", headers=bearer(client, "console")).json()
        student = client.get("/api/console/weather", headers=bearer(client, "student_sam"))
        nobody = client.get("/api/console/weather")
    assert sorted(w["test"] for w in listed["warnings"]) == [False, True]
    for w in listed["warnings"]:
        assert w["event"] == "Tornado Warning" and w["source"] == "fema_ipaws"
        assert w["sender_name"] == "NWS Made-up" and w["polygons"] == [[list(p) for p in RING]]
        assert datetime.fromisoformat(w["expires_at"]) > datetime.now(UTC)
    assert student.status_code == 403 and nobody.status_code == 401
