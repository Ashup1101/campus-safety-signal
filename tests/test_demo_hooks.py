"""POST /api/hooks/{source}: every status, test-only routing, nothing echoed. Made-up alerts."""

import json
import logging
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from campus_safety.official import common, webhook
from campus_safety.official.alerts import OfficialAlert
from demo_server.app import create_app
from demo_server.seed import Settings

HOOK_KEY = "made-up-hook-key-1"
NAIVE = "2026-11-28T21:05:00"  # no offset
TEXT = "ESU Alert: Made-up police activity near Test Hall."


def payload(**changes: object) -> bytes:
    body = {"id": "esu-1", "text": TEXT, "sent_at": "2026-11-28T21:05:00-06:00", **changes}
    return json.dumps(body).encode()


def headers(body: bytes, key: str = HOOK_KEY, at: float | None = None) -> dict[str, str]:
    stamp = str(int(at if at is not None else time.time()))
    return {
        webhook.TIMESTAMP_HEADER: stamp,
        webhook.SIGNATURE_HEADER: webhook.sign(key, stamp, body),
        "Content-Type": "application/json",
    }


@pytest.fixture
def hook(tmp_path: Path) -> tuple[TestClient, webhook.WebhookSource]:
    settings = Settings(
        data_dir=tmp_path / "demo",
        warehouse=tmp_path / "missing.duckdb",
        manual=tmp_path / "none.yaml",
        tiles=tmp_path / "tiles",
    )
    app = create_app(settings)
    source = webhook.WebhookSource("esu_hook", [HOOK_KEY, "made-up-old-key"])
    app.state.hooks["esu_hook"] = source
    return TestClient(app), source


def queued(source: webhook.WebhookSource) -> list[OfficialAlert]:
    found = []
    while not source._queue.empty():
        found.append(source._queue.get_nowait())
    return found


def post(client: TestClient, body: bytes, hdrs: dict[str, str], name: str = "esu_hook") -> int:
    return client.post(f"/api/hooks/{name}", content=body, headers=hdrs).status_code


def test_signed_alert_is_accepted_once(hook: tuple[TestClient, webhook.WebhookSource]) -> None:
    client, source = hook
    body = payload()
    response = client.post("/api/hooks/esu_hook", content=body, headers=headers(body))
    assert (response.status_code, response.json()) == (202, {"status": "accepted"})
    again = client.post("/api/hooks/esu_hook", content=body, headers=headers(body))
    assert (again.status_code, again.json()) == (202, {"status": "duplicate"})
    (alert,) = queued(source)  # no second fan-out
    assert (alert.source, alert.kind, alert.text, alert.external_id) == (
        "esu_hook",
        "webhook",
        TEXT,
        "esu-1",
    )
    assert (alert.verification, alert.status) == ("official", "Alert")
    assert source.health.last_changed is not None


def test_test_flag_and_test_only_sources_reach_test_accounts_only(
    hook: tuple[TestClient, webhook.WebhookSource],
) -> None:
    client, source = hook
    body = payload(id="esu-2", test=True, status="Exercise")
    assert post(client, body, headers(body)) == 202
    (alert,) = queued(source)
    assert alert.test_only and alert.status == "Exercise"
    source.test_only = True
    body = payload(id="esu-3")
    assert post(client, body, headers(body)) == 202
    assert queued(source)[0].test_only


def test_rotation_secret_is_accepted(hook: tuple[TestClient, webhook.WebhookSource]) -> None:
    client, _ = hook
    body = payload(id="esu-4")
    assert post(client, body, headers(body, key="made-up-old-key")) == 202


@pytest.mark.parametrize(
    ("body", "hdrs", "status"),
    [
        (payload(), headers(payload(), key="forged"), 401),
        (payload(), headers(payload(), at=time.time() - 301), 401),
        (payload(), {"Content-Type": "application/json"}, 401),
        (payload(text="x" * 17_000), headers(payload(text="x" * 17_000)), 413),
        (b"not json", headers(b"not json"), 422),
        (payload(id=""), headers(payload(id="")), 422),
        (payload(text=" "), headers(payload(text=" ")), 422),
        (payload(sent_at="yesterday"), headers(payload(sent_at="yesterday")), 422),
        (
            payload(sent_at="2026-11-28T21:05:00"),
            headers(payload(sent_at="2026-11-28T21:05:00")),
            422,
        ),
        (payload(test="yes"), headers(payload(test="yes")), 422),
        (
            payload(text="x" * (common.MAX_TEXT_CHARS + 1)),
            headers(payload(text="x" * (common.MAX_TEXT_CHARS + 1))),
            422,
        ),
    ],
)
def test_refused_requests_change_nothing_and_echo_nothing(
    hook: tuple[TestClient, webhook.WebhookSource],
    caplog: pytest.LogCaptureFixture,
    body: bytes,
    hdrs: dict[str, str],
    status: int,
) -> None:
    client, source = hook
    caplog.set_level(logging.INFO)
    response = client.post("/api/hooks/esu_hook", content=body, headers=hdrs)
    assert response.status_code == status
    assert queued(source) == []
    for shown in (response.text, caplog.text):
        assert TEXT not in shown and HOOK_KEY not in shown and "xxxxxxxx" not in shown


def test_unknown_source_is_404(hook: tuple[TestClient, webhook.WebhookSource]) -> None:
    client, _ = hook
    body = payload()
    assert post(client, body, headers(body), name="nope") == 404
