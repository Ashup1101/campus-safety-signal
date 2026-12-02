"""A hosted server (v23): it refuses to start without Supabase sign-in and Postgres, has no demo
logins or demo personas, and answers sign-in routes 404. Embedded Postgres and fake Supabase keys;
never the owner's project."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from supabase_fakes import supabase_settings

from demo_server import migrate
from demo_server.app import create_app
from demo_server.seed import HOSTED_NEEDS, Settings, SettingsError

SITE = ("https://console.example.org",)


def local_files(tmp_path: Path) -> dict[str, Any]:
    return {
        "data_dir": tmp_path / "d",
        "warehouse": tmp_path / "n.duckdb",
        "tiles": tmp_path / "t",
        "manual": tmp_path / "none.yaml",
    }


@pytest.mark.parametrize(
    "extra",
    [
        {"origins": SITE},  # behind a proxy: public site, local bind
        {"host": "10.0.0.5"},  # a public bind
        {"origins": SITE, "auth_mode": "supabase"},  # no database
        {"origins": SITE, "database_url": "postgresql://made-up@db.example.org/x"},  # demo sign-in
    ],
)
def test_a_hosted_start_without_supabase_and_postgres_is_refused(
    tmp_path: Path, extra: dict[str, Any]
) -> None:
    with pytest.raises(SettingsError) as caught:
        create_app(Settings(**local_files(tmp_path), **extra))
    assert str(caught.value) == HOSTED_NEEDS
    assert not (tmp_path / "d").exists()  # refused before any database file is made


def test_hosted_has_no_demo_logins_or_personas(tmp_path: Path, pg_url: str) -> None:
    migrate.migrate(pg_url)
    settings = supabase_settings(tmp_path, origins=SITE, database_url=pg_url)
    assert settings.hosted
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.post("/api/login", json={"account_id": "console"}).status_code == 404
        assert client.get("/api/accounts").status_code == 404
        assert client.post("/api/signin", json={"email": "a@example.test"}).status_code == 404
        assert client.get("/api/magic/whatever").status_code == 404
        assert app.state.store.accounts() == []  # no demo personas in a hosted database


def test_the_local_demo_is_unchanged(tmp_path: Path) -> None:
    settings = Settings(**local_files(tmp_path))
    assert not settings.hosted
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/login", json={"account_id": "console"}).status_code == 200


HEALTH_KEYS = {"ok", "version", "database", "schema_version", "auth", "watcher"}


def test_health_says_only_how_it_is_set_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_VERSION", "v23-test")
    with TestClient(create_app(Settings(**local_files(tmp_path)))) as client:
        found = client.get("/api/health").json()  # public: no sign-in
    assert set(found) == HEALTH_KEYS
    assert found["ok"] is True and found["version"] in ("v23-test", "dev")
    assert (found["database"], found["schema_version"], found["auth"]) == ("sqlite", None, "demo")
    assert found["watcher"] == "off"


def test_health_on_a_hosted_server_names_the_schema(tmp_path: Path, pg_url: str) -> None:
    migrate.migrate(pg_url)
    app = create_app(supabase_settings(tmp_path, origins=SITE, database_url=pg_url))
    with TestClient(app) as client:
        found = client.get("/api/health").json()
    assert set(found) == HEALTH_KEYS
    assert (found["database"], found["auth"]) == ("postgres", "supabase")
    assert found["schema_version"] == migrate.newest_version()
    assert pg_url not in str(found) and "made-up" not in str(found)
