"""Watch zones and "check my area" work inside the campus's own service area only."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import Settings

CONFIG = """
id: esu
name: Example State University
short_name: Example State
timezone: America/Chicago
map:
  center: [41.5, -90.5]
  view: [[41.45, -90.6], [41.55, -90.4]]
  service_area: [[41.3, -90.8], [41.7, -90.2]]
  campus: {lat: 41.5, lon: -90.5, radius_m: 900}
"""
INSIDE = {"name": "Near the dorm", "lat": 41.51, "lon": -90.49, "radius_m": 300}
BLOOMINGTON = {**INSIDE, "lat": 39.1665, "lon": -86.529}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    path = tmp_path / "campus.yaml"
    path.write_text(CONFIG)
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
        campus_config=path,
    )
    return TestClient(create_app(settings))


def login(client: TestClient, account_id: str) -> dict[str, str]:
    token = client.post("/api/login", json={"account_id": account_id}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_zones_inside_the_campus_area_only(client: TestClient) -> None:
    mom = login(client, "parent_mom")
    made = client.post("/api/zones", headers=mom, json=INSIDE)
    assert made.status_code == 201
    refused = client.post("/api/zones", headers=mom, json=BLOOMINGTON)
    assert refused.status_code == 422
    assert refused.json()["detail"] == "This works around Example State only."
    zone_id = made.json()["id"]
    assert client.put(f"/api/zones/{zone_id}", headers=mom, json=BLOOMINGTON).status_code == 422


def test_area_check_inside_the_campus_area_only(client: TestClient) -> None:
    sam = login(client, "student_sam")
    assert (
        client.post("/api/area-check", headers=sam, json={"lat": 41.5, "lon": -90.5}).status_code
        == 200
    )
    outside = client.post("/api/area-check", headers=sam, json={"lat": 39.1665, "lon": -86.529})
    assert outside.status_code == 422 and "39.1665" not in outside.text
