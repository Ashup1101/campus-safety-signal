"""`alerts sources check`: config validation, source list, secret names only, one read."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from campus_safety import fetch
from campus_safety.alerts import cli

FIXTURES = Path(__file__).parent / "fixtures" / "official"
HOOK_VAR = "ESU_HOOK_KEY"
CONFIG = f"""
id: esu
name: Example State University
short_name: ESU
timezone: America/Chicago
alert_sources:
  - name: esu_feed
    kind: cap_rss
    params: {{url: "https://alerts.example.edu/feed.xml"}}
  - name: esu_hook
    kind: webhook
    test_only: true
    params: {{secret_env: {HOOK_VAR}}}
  - name: esu_weather
    kind: ipaws
    params: {{state_fips: ["18"], county_codes: ["018105"]}}
"""


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "campus.yaml"
    path.write_text(CONFIG)
    return path


def test_lists_sources_and_names_missing_secrets(
    config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(HOOK_VAR, raising=False)
    assert cli.main(["sources", "check", "--config", str(config)]) == 1
    out = capsys.readouterr().out
    assert "Example State University (ESU)" in out
    assert "esu_feed" in out and "cap_rss" in out
    assert f"missing secret: {HOOK_VAR}" in out and "test accounts only" in out
    monkeypatch.setenv(HOOK_VAR, "made-up-value-123")
    assert cli.main(["sources", "check", "--config", str(config)]) == 0
    assert "made-up-value-123" not in capsys.readouterr().out


def test_invalid_config_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "campus.yaml"
    bad.write_text(CONFIG.replace("kind: cap_rss", "kind: fax"))
    assert cli.main(["sources", "check", "--config", str(bad)]) == 1
    assert "alert_sources[0].kind" in capsys.readouterr().out


def test_fetch_once_reads_without_sending(
    config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    body = (FIXTURES / "rss.xml").read_bytes()
    pages = [fetch.Page("https://alerts.example.edu/feed.xml", body, datetime.now(UTC))]
    monkeypatch.setattr(fetch, "polite_get", lambda url, **_: pages.pop())
    monkeypatch.setenv(HOOK_VAR, "made-up")
    assert cli.main(["sources", "check", "--config", str(config), "--fetch-once", "esu_feed"]) == 0
    out = capsys.readouterr().out
    assert "esu_feed: read 2 alerts; nothing was sent" in out
    assert "Gas leak" not in out  # counts, never alert text


def test_fetch_once_failure_reports_the_kind(
    config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def blocked(url: str, **_: object) -> fetch.Page:
        raise fetch.RobotsDisallowedError(f"robots.txt disallows {url}")

    monkeypatch.setattr(fetch, "polite_get", blocked)
    assert cli.main(["sources", "check", "--config", str(config), "--fetch-once", "esu_feed"]) == 1
    assert "esu_feed: failed (robots_blocked)" in capsys.readouterr().out


def test_check_shows_the_campus_look(capsys: pytest.CaptureFixture[str]) -> None:
    root = Path(__file__).resolve().parents[1]
    example = root / "configs" / "campus.example.yaml"
    cli.main(["sources", "check", "--config", str(example)])
    out = capsys.readouterr().out
    assert "institution: Example State" in out
    assert "colors: #1f4e79 (contrast 7.6:1), dark #8fb8de (contrast 8.7:1)" in out
    assert "map: center 43.5, -87.0" in out
    assert "event nights: 3 from events.example.yaml" in out
    assert "help links: 2 (alerts.example.edu, safety.example.edu)" in out
    assert "phone numbers: none (the app shows 911 only)" in out


def test_low_contrast_color_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "campus.yaml"
    bad.write_text(CONFIG + 'theme: {primary: "#f0e0d0"}\n')
    assert cli.main(["sources", "check", "--config", str(bad)]) == 1
    assert "theme.primary" in capsys.readouterr().out


def test_check_lists_the_campus_phone_numbers(capsys: pytest.CaptureFixture[str]) -> None:
    root = Path(__file__).resolve().parents[1]
    cli.main(["sources", "check", "--config", str(root / "configs" / "campus.yaml")])
    out = capsys.readouterr().out
    assert "phone numbers: 3 after 911 (protect.iu.edu)" in out
    assert "IUPD 812-855-4111" in out


def test_fetch_once_counts_the_weather_index_without_fetching_warnings(
    config: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    body = (FIXTURES / "ipaws" / "index.xml").read_bytes()
    asked: list[str] = []

    def get(url: str, **_: object) -> fetch.Page:
        asked.append(url)
        return fetch.Page(url, body, datetime.now(UTC))

    monkeypatch.setattr(fetch, "polite_get", get)
    monkeypatch.setenv(HOOK_VAR, "made-up")
    args = ["sources", "check", "--config", str(config), "--fetch-once", "esu_weather"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "esu_weather: index lists 2 warnings for this campus; nothing was sent" in out
    assert len(asked) == 1  # the index only: no warning was fetched
