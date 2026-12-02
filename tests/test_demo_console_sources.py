"""GET /api/console/sources: console only; name, kind, enabled, status word and health."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import Settings

HOOK_VAR = "ESU_SOURCES_HOOK"
CONFIG = f"""
id: esu
name: Example State University
short_name: ESU
timezone: America/Chicago
alert_sources:
  - {{name: esu_feed, kind: cap_rss, params: {{url: "https://alerts.example.edu/f.xml"}}}}
  - {{name: esu_hook, kind: webhook, params: {{secret_env: {HOOK_VAR}}}}}
  - {{name: esu_mail, kind: webhook, enabled: false, params: {{secret_env: ESU_OTHER}}}}
"""


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv(HOOK_VAR, "made-up-hook-value")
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


def test_console_sees_every_source_with_a_status_word(client: TestClient) -> None:
    rows = client.get("/api/console/sources", headers=login(client, "console")).json()
    by_name = {row["name"]: row for row in rows}
    assert list(by_name) == ["esu_feed", "esu_hook", "esu_mail"]
    assert (by_name["esu_feed"]["status"], by_name["esu_feed"]["state"]) == ("Off", "off")
    assert by_name["esu_hook"]["status"] == "Fresh" and by_name["esu_hook"]["kind"] == "webhook"
    assert by_name["esu_mail"]["enabled"] is False
    assert by_name["esu_hook"]["since"] is None  # a webhook with nothing received yet
    expected = {"name", "kind", "enabled", "test_only", "state", "status", "since", "last_checked"}
    assert expected <= set(by_name["esu_hook"])
    assert "made-up-hook-value" not in str(rows) and HOOK_VAR not in str(rows)


def test_families_and_strangers_are_refused(client: TestClient) -> None:
    assert client.get("/api/console/sources").status_code == 401
    for account in ("student_sam", "parent_mom"):
        assert client.get("/api/console/sources", headers=login(client, account)).status_code == 403
