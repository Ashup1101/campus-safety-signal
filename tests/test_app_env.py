"""`make app-env` (v23): the apps get public values only; a secret key is refused. Made-up."""

import base64
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("app_env", ROOT / "scripts" / "app_env.py")
assert spec and spec.loader
app_env: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_env)

SERVER, SITE = "https://api.example.org", "https://console.example.org"


def jwt_with(role: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"role": role}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{body}.made-up-signature"


DOTENV = {
    "NEXT_PUBLIC_SUPABASE_URL": "https://made-up.supabase.test/",
    "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_made_up",
    "SUPABASE_SERVICE_ROLE_KEY": "made-up-service-role",
    "DEMO_DATABASE_URL": "postgresql://made:up@db.example.test/postgres",
}


def test_the_apps_get_public_values_only() -> None:
    web, mobile = app_env.values(DOTENV, SERVER, SITE)
    assert web["NEXT_PUBLIC_DEMO_SERVER"] == SERVER and web["NEXT_PUBLIC_AUTH_MODE"] == "supabase"
    assert mobile["EXPO_PUBLIC_DEMO_WEB"] == SITE
    assert mobile["EXPO_PUBLIC_SUPABASE_URL"] == "https://made-up.supabase.test"
    written = " ".join([*web.values(), *mobile.values()])
    assert "made-up-service-role" not in written and "postgresql" not in written


@pytest.mark.parametrize(
    ("key", "ok"),
    [
        ("sb_publishable_made_up", True),
        (jwt_with("anon"), True),
        ("sb_secret_made_up", False),
        (jwt_with("service_role"), False),
        ("anything-else", False),
    ],
)
def test_only_a_publishable_key_is_accepted(key: str, ok: bool) -> None:
    if ok:
        assert app_env.publishable(key) == key
    else:
        with pytest.raises(app_env.AppEnvError):
            app_env.publishable(key)


def test_addresses_must_be_https(tmp_path: Path) -> None:
    with pytest.raises(app_env.AppEnvError, match="HOSTED_SERVER"):
        app_env.values(DOTENV, "http://api.example.org", SITE)
    with pytest.raises(app_env.AppEnvError, match="SUPABASE_URL"):
        app_env.values({"NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_x"}, SERVER, SITE)


def test_write_and_back_to_local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in DOTENV.items()))
    web, mobile = tmp_path / "web.env", tmp_path / "mobile.env"
    monkeypatch.setattr(app_env, "ROOT", tmp_path)
    monkeypatch.setattr(app_env, "WEB", web)
    monkeypatch.setattr(app_env, "MOBILE", mobile)
    assert app_env.main(["--server", SERVER, "--website", SITE]) == 0
    assert "sb_publishable_made_up" in web.read_text() and "service" not in mobile.read_text()
    assert app_env.main(["--local"]) == 0
    assert not web.exists() and not mobile.exists()
