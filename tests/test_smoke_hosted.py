"""`make smoke-hosted` (v23 Task 17) against a real server on this machine: Supabase sign-in with a
per-run secret, a console allowlist, a tester student and parent linked by an invite. Made-up
emails; nothing leaves 127.0.0.1."""

import importlib.util
import socket
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from supabase_fakes import bearer, session_token, supabase_settings

from demo_server.app import create_app

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("smoke_hosted", ROOT / "scripts" / "smoke_hosted.py")
assert spec and spec.loader
smoke_hosted: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke_hosted)

CONSOLE, STUDENT, PARENT = "desk@example.test", "tess@example.test", "pat@example.test"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def server(tmp_path: Path) -> Any:
    (tmp_path / "console.yaml").write_text(f"emails: [{CONSOLE}]\n")
    (tmp_path / "invites.yaml").write_text(f"test_emails: [{STUDENT}, {PARENT}]\n")
    app = create_app(
        supabase_settings(
            tmp_path,
            manual=tmp_path / "none.yaml",
            console_allowlist=tmp_path / "console.yaml",
            pilot_invites=tmp_path / "invites.yaml",
            signup_mode="invite",
        )
    )
    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    for _ in range(200):
        if running.started:
            break
        time.sleep(0.02)
    base = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=base) as client:  # one-time set-up: roles and the family link
        for email, role in ((STUDENT, "student"), (PARENT, "parent")):
            body = {"role": role, "display_name": "Made Up"}
            assert client.post("/api/me/role", headers=bearer(email), json=body).status_code == 201
        invite = {"student_email": STUDENT, "relationship": "mother"}
        assert client.post("/api/invites", headers=bearer(PARENT), json=invite).status_code == 201
        (waiting,) = client.get("/api/invites", headers=bearer(STUDENT)).json()
        accepted = client.post(f"/api/invites/{waiting['id']}/accept", headers=bearer(STUDENT))
        assert accepted.status_code == 200
    yield base
    running.should_exit = True
    thread.join(timeout=10)


def test_every_hosted_beat_passes_against_a_real_server(server: str) -> None:
    tokens = {
        "SMOKE_CONSOLE_TOKEN": session_token(CONSOLE),
        "SMOKE_STUDENT_TOKEN": session_token(STUDENT),
        "SMOKE_PARENT_TOKEN": session_token(PARENT),
    }
    beats = smoke_hosted.smoke(server, tokens)
    assert [name for name, ok in beats if not ok] == []
    assert len(beats) == 6


def test_it_needs_https_and_the_three_tokens(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(smoke_hosted.SmokeError, match="https"):
        smoke_hosted.check_base("http://pilot.example.org")
    monkeypatch.setenv("HOSTED_SERVER", "https://pilot.example.org")
    for name in smoke_hosted.TOKENS:
        monkeypatch.delenv(name, raising=False)
    assert smoke_hosted.main([]) == 1
    assert "SMOKE_CONSOLE_TOKEN" in capsys.readouterr().err
