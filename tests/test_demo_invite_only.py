"""Invite-only sign-up (v23): a new email may choose a role only when invited, by a parent's
waiting invite (student) or the owner's pilot list (any role). Made-up emails, fake keys."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from supabase_fakes import bearer, supabase_client

from demo_server.app import INVITE_ONLY


def pilot_list(tmp_path: Path, *emails: str) -> Path:
    path = tmp_path / "pilot_invites.yaml"
    path.write_text("emails:\n" + "".join(f"  - {e}\n" for e in emails))
    return path


def choose(client: TestClient, email: str, role: str) -> Any:
    return client.post(
        "/api/me/role", headers=bearer(email), json={"role": role, "display_name": "Made Up"}
    )


def test_a_stranger_is_told_the_pilot_is_invite_only(tmp_path: Path) -> None:
    _, client = supabase_client(
        tmp_path, signup_mode="invite", pilot_invites=pilot_list(tmp_path, "pat@example.test")
    )
    refused = choose(client, "stranger@example.test", "parent")
    assert refused.status_code == 403 and refused.json()["detail"] == INVITE_ONLY


def test_the_pilot_list_and_a_parents_invite_let_people_in(tmp_path: Path) -> None:
    _, client = supabase_client(
        tmp_path, signup_mode="invite", pilot_invites=pilot_list(tmp_path, "Pat@Example.test")
    )
    assert choose(client, "pat@example.test", "parent").status_code == 201
    invite = {"student_email": "sam@example.test", "relationship": "mother"}
    assert (
        client.post("/api/invites", headers=bearer("pat@example.test"), json=invite).status_code
        == 201
    )
    assert choose(client, "sam@example.test", "parent").status_code == 403
    assert choose(client, "sam@example.test", "student").status_code == 201
    alerts = client.get("/api/alerts", headers=bearer("pat@example.test"))
    assert alerts.status_code == 200  # existing accounts are not affected


def test_open_sign_up_lets_anyone_choose(tmp_path: Path) -> None:
    _, client = supabase_client(tmp_path, signup_mode="open", pilot_invites=tmp_path / "none.yaml")
    assert choose(client, "anyone@example.test", "student").status_code == 201


def test_listed_testers_get_test_accounts_that_receive_drills(tmp_path: Path) -> None:
    invites = tmp_path / "pilot_invites.yaml"
    invites.write_text("emails: [pat@example.test]\ntest_emails: [Tess@Example.test]\n")
    app, client = supabase_client(tmp_path, signup_mode="invite", pilot_invites=invites)
    assert choose(client, "tess@example.test", "student").status_code == 201
    assert choose(client, "pat@example.test", "parent").status_code == 201
    tess = app.state.store.account_by_email("tess@example.test")
    pat = app.state.store.account_by_email("pat@example.test")
    assert tess is not None and tess.is_test and pat is not None and not pat.is_test
