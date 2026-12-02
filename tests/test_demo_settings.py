"""Server settings from the environment (v23): host, port, allowed sites and the data folder.
Unset, everything is today's local demo."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo_server.app import create_app
from demo_server.seed import LOCAL_ORIGINS, Settings, SettingsError, parse_origins


def test_unset_means_the_local_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DEMO_HOST", "DEMO_PORT", "DEMO_ORIGINS", "DEMO_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings()
    assert (settings.host, settings.port, settings.origins) == ("127.0.0.1", 8100, LOCAL_ORIGINS)
    assert settings.local and settings.data_dir.parts[-2:] == ("data", "demo")


def test_the_environment_sets_host_port_sites_and_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_HOST", "10.0.0.5")
    monkeypatch.setenv("DEMO_PORT", "8200")
    monkeypatch.setenv("DEMO_ORIGINS", "https://console.example.org, https://pilot.example.org/")
    monkeypatch.setenv("DEMO_DATA_DIR", str(tmp_path))
    settings = Settings()
    assert (settings.host, settings.port, settings.data_dir) == ("10.0.0.5", 8200, tmp_path)
    assert settings.origins == ("https://console.example.org", "https://pilot.example.org")
    assert not settings.local


@pytest.mark.parametrize(
    "value",
    ["http://console.example.org", "ftp://x.example.org", "https://bad host", "*", " , "],
)
def test_origins_must_be_https_except_the_local_console(value: str) -> None:
    with pytest.raises(SettingsError, match="DEMO_ORIGINS"):
        parse_origins(value)


def test_local_http_origins_and_a_bad_port(monkeypatch: pytest.MonkeyPatch) -> None:
    assert parse_origins("http://localhost:3100,http://127.0.0.1") == (
        "http://localhost:3100",
        "http://127.0.0.1",
    )
    monkeypatch.setenv("DEMO_PORT", "eighty")
    with pytest.raises(SettingsError, match="DEMO_PORT"):
        Settings()


def test_only_listed_sites_may_call_the_server(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "d",
        warehouse=tmp_path / "n.duckdb",
        tiles=tmp_path / "t",
        manual=tmp_path / "none.yaml",
        origins=("http://localhost:3200",),  # an https site makes it hosted (test_hosted_start)
    )
    with TestClient(create_app(settings)) as client:
        ask = {"Access-Control-Request-Method": "GET"}
        ok = client.options("/api/campus", headers={"Origin": "http://localhost:3200", **ask})
        other = client.options("/api/campus", headers={"Origin": "http://localhost:3100", **ask})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3200"
    assert "access-control-allow-origin" not in other.headers
