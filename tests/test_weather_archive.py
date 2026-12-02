"""Archive import (v22 Task 14): saved OpenFEMA JSON -> demo weather replays. Made-up messages."""

import json
from pathlib import Path

import pytest

from campus_safety.alerts import cli
from campus_safety.lake import bronze
from campus_safety.lake.storage import FileLake
from campus_safety.official import weather_archive
from campus_safety.official.common import LayoutError

FIXTURES = Path(__file__).parent / "fixtures" / "official" / "ipaws"
WARNING = (FIXTURES / "cap_tornado.xml").read_text()
UPDATE = (FIXTURES / "cap_tornado_update.xml").read_text()
BOX = ((39.0, -86.8), (39.4, -86.3))
COUNTIES = frozenset({"018105"})


def made_up(identifier: str, code: str, base: str = WARNING) -> str:
    return base.replace("made-up-tornado-1</identifier>", f"{identifier}</identifier>").replace(
        "<value>TOR</value>", f"<value>{code}</value>"
    )


def archive(*messages: str) -> bytes:
    rows = [{"id": str(i), "originalMessage": m} for i, m in enumerate(messages)]
    return json.dumps({"IpawsArchivedAlerts": rows}).encode()


ALL = archive(
    WARNING,
    UPDATE,
    WARNING,  # the same message twice: kept once
    made_up("made-up-people", "CAE"),
    made_up("made-up-test", "RWT"),
    made_up("made-up-far", "TOR").replace("018105", "018097"),
)


def test_only_messages_that_pass_the_live_rules_are_kept_and_grouped() -> None:
    messages = weather_archive.cap_messages(ALL)
    kept, counts = weather_archive.select(messages, COUNTIES, BOX)
    assert counts == {
        "kept": 2,
        "duplicate": 1,
        "event_not_listed": 1,
        "test_code": 1,
        "outside_area": 1,
    }
    (replay,) = weather_archive.group(kept)
    assert replay.title == "Real NWS warning, Monroe, IN, Apr 2, 2026"
    assert replay.summary == "Tornado Warning from NWS Indianapolis IN: 2 messages"
    assert replay.steps == (WARNING, UPDATE)  # the update joins the warning it references


def test_a_changed_archive_layout_is_refused() -> None:
    for broken in (b"<html>", b'{"other": []}', json.dumps({"IpawsArchivedAlerts": [{"id": 1}]})):
        with pytest.raises(LayoutError):
            weather_archive.cap_messages(broken)


def test_the_cli_writes_replays_and_a_bronze_copy_and_prints_counts_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = tmp_path / "fema"
    saved.mkdir()
    (saved / "monroe-2026.json").write_bytes(ALL)
    out = tmp_path / "weather_replays.yaml"
    env = {"LAKE_URI": (tmp_path / "lake").as_uri()}
    config = Path("configs/campus.yaml")
    assert cli.import_archive(saved, out, None, None, config, env) == 0
    printed = capsys.readouterr().out
    assert "read 6 messages from 1 files; wrote 1 warnings" in printed
    assert "Made-up" not in printed and "tornado was observed" not in printed
    (replay,) = weather_archive.load(out)
    assert len(replay.steps) == 2
    assert len(bronze.manifests(FileLake(tmp_path / "lake"), weather_archive.SOURCE)) == 1
    assert cli.import_archive(tmp_path / "empty", out, None, None, config, {}) == 1
