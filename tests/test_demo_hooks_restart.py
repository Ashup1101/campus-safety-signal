"""A webhook resent after a server restart is recognised from the stored alert: no second fan-out.
Runs on SQLite, and on Postgres with --demo-db postgres. Made-up alert."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from campus_safety.official import webhook
from demo_server.app import create_app
from demo_server.seed import Settings
from demo_server.store import Store

HOOK_VAR = "ESU_RESTART_HOOK"
HOOK_KEY = "made-up-restart-key"
CONFIG = f"""
id: esu
name: Example State University
short_name: Example State
timezone: America/Chicago
alert_sources:
  - {{name: esu_hook, kind: webhook, test_only: true, params: {{secret_env: {HOOK_VAR}}}}}
"""
BODY = json.dumps(
    {"id": "esu-restart-1", "text": "Made-up alert.", "sent_at": "2026-11-29T21:00:00-06:00"}
).encode()


def signed() -> dict[str, str]:
    stamp = str(int(time.time()))
    return {
        webhook.TIMESTAMP_HEADER: stamp,
        webhook.SIGNATURE_HEADER: webhook.sign(HOOK_KEY, stamp, BODY),
    }


def test_a_resent_webhook_after_restart_is_a_duplicate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(HOOK_VAR, HOOK_KEY)
    path = tmp_path / "campus.yaml"
    path.write_text(CONFIG)
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
        campus_config=path,
    )
    with TestClient(create_app(settings)) as client:
        sent = client.post("/api/hooks/esu_hook", content=BODY, headers=signed())
        assert sent.json() == {"status": "accepted"}
        store: Store = client.app.state.store  # type: ignore[attr-defined]
        for _ in range(100):  # the relay stores it a moment later
            if store.has_alert("esu_hook", "esu-restart-1"):
                break
            time.sleep(0.02)
        assert store.has_alert("esu_hook", "esu-restart-1")
        assert not store.has_alert("other_source", "esu-restart-1")
    with TestClient(create_app(settings)) as client:  # a restart: the in-memory ids are gone
        again = client.post("/api/hooks/esu_hook", content=BODY, headers=signed())
        assert (again.status_code, again.json()) == (202, {"status": "duplicate"})
        store = client.app.state.store  # type: ignore[attr-defined]
        assert len(store.alerts(include_test=True)) == 1
