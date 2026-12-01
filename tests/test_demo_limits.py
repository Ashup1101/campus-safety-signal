"""Rate limits on public writes (v21): per IP on every public write route, per account where there
is one; 429 in plain words. Made-up accounts and addresses."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.limits import TOO_MANY, Limiter
from demo_server.seed import Settings


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_a_bucket_allows_up_to_its_limit_then_refuses_until_the_window_moves() -> None:
    clock = Clock()
    limiter = Limiter({"x": (3, 60.0)}, clock)
    assert [limiter.allow("x", "k") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("x", "other")  # each key has its own count
    clock.now += 61
    assert limiter.allow("x", "k")


def test_unknown_buckets_are_never_limited() -> None:
    limiter = Limiter({}, Clock())
    assert all(limiter.allow("nope", "k") for _ in range(100))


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


def test_invites_are_limited_per_parent(client: TestClient) -> None:
    mom = login(client, "parent_mom")
    codes = [
        client.post(
            "/api/invites", headers=mom, json={"student_email": f"s{n}@example.edu"}
        ).status_code
        for n in range(11)
    ]
    assert codes[:10] == [201] * 10
    assert codes[10] == 429


def test_sign_in_links_are_limited_per_address_of_the_caller(client: TestClient) -> None:
    codes = [
        client.post("/api/signin", json={"email": f"nobody{n}@example.edu"}).status_code
        for n in range(11)
    ]
    assert codes[:10] == [202] * 10
    last = client.post("/api/signin", json={"email": "late@example.edu"})
    assert last.status_code == 429 and last.json()["detail"] == TOO_MANY


def test_missing_map_tiles_answer_404_with_cors(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = client.get("/tiles/bloomington.pmtiles", headers={"Origin": "http://localhost:3100"})
    assert response.status_code == 404
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3100"
