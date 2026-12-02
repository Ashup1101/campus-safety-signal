"""Hosted operations from the Mac (v23), dry runs only: rendered VM files, and later the deploy,
secrets and switch commands with a fake SSH. Never a real host."""

import importlib.util
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("deploy", ROOT / "scripts" / "deploy.py")
assert spec and spec.loader
deploy: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)

VALUES = {"DOMAIN": "campus-safety.example.org", "OWNER_IP": "203.0.113.7", "PORT": "8100"}


@pytest.fixture(autouse=True)
def no_real_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test here uses a fake shell; a real ssh, scp or git call fails the test."""

    def forbidden(command: list[str], stdin: bytes | None = None) -> int:
        raise AssertionError(f"a test tried to run {command[0]} for real")

    monkeypatch.setattr(deploy, "run", forbidden)


def test_the_vm_files_render_with_sample_values(tmp_path: Path) -> None:
    written = {p.name: p.read_text() for p in deploy.render_vm(VALUES, tmp_path)}
    assert set(written) == {
        "setup.sh",
        "campus-safety.service",
        "Caddyfile",
        "campus-safety-backup.service",
        "campus-safety-backup.timer",
    }
    assert "OnCalendar=*-*-* 08:30:00 UTC" in written["campus-safety-backup.timer"]
    assert "campus-safety-backup.timer" in written["setup.sh"]
    assert all("{{" not in text for text in written.values())
    unit = written["campus-safety.service"]
    for line in (
        "User=campus",
        "Restart=on-failure",
        "MemoryMax=600M",
        "DEMO_HOST=127.0.0.1",
        "EnvironmentFile=/etc/campus-safety/env",
        "WantedBy=multi-user.target",
    ):
        assert line in unit
    caddy = written["Caddyfile"]
    assert caddy.startswith("#") and "campus-safety.example.org {" in caddy
    assert "reverse_proxy 127.0.0.1:8100" in caddy
    setup = written["setup.sh"]
    assert "ufw allow from 203.0.113.7 to any port 22" in setup
    assert "PasswordAuthentication no" in setup and "useradd" in setup
    bash = shutil.which("bash")
    assert bash
    check = subprocess.run([bash, "-n", str(tmp_path / "setup.sh")], check=False)  # noqa: S603
    assert check.returncode == 0  # syntax only: our own rendered file, never executed
    assert (tmp_path / "setup.sh").stat().st_mode & 0o111


@pytest.mark.parametrize(
    ("domain", "ip", "word"),
    [("not a host", "203.0.113.7", "DEPLOY_DOMAIN"), ("a.example.org", "my laptop", "OWNER_IP")],
)
def test_bad_values_are_refused_by_name(domain: str, ip: str, word: str) -> None:
    with pytest.raises(deploy.DeployError, match=word):
        deploy.vm_values(domain, ip)


def test_a_missing_value_is_named() -> None:
    with pytest.raises(deploy.DeployError, match="no value for DOMAIN"):
        deploy.render("{{DOMAIN}} {{PORT}}", {"PORT": "1"})


class FakeShell:
    def __init__(self, fail_at: str | None = None) -> None:
        self.commands: list[tuple[list[str], bytes | None]] = []
        self.fail_at = fail_at

    def __call__(self, command: list[str], stdin: bytes | None = None) -> int:
        self.commands.append((command, stdin))
        return 1 if self.fail_at and command[0] == self.fail_at else 0


def test_deploy_copies_the_commit_and_bundle_then_restarts(tmp_path: Path) -> None:
    shell = FakeShell()
    bundle = tmp_path / "server-bundle-2026-12-01.tar.gz"
    deploy.deploy_server("campus@203.0.113.7", bundle, "abc1234", shell, workdir=tmp_path)
    programs = [c[0][0] for c in shell.commands]
    lists = len(deploy.local_lists())  # the owner's local people lists, when present
    assert programs == ["git", "scp", "scp", *["scp"] * lists, "ssh"]
    assert shell.commands[2][0][-1] == "campus@203.0.113.7:/tmp/campus-safety-bundle.tar.gz"
    script = (shell.commands[-1][1] or b"").decode()
    assert 'install -m 640 "/tmp/campus-safety-$f" "app.new/configs/$f"' in script
    assert "echo 'abc1234' > app.new/VERSION" in script
    assert "mv app app.old" in script and "systemctl restart campus-safety" in script


def test_deploy_stops_at_the_first_failed_step(tmp_path: Path) -> None:
    shell = FakeShell(fail_at="scp")
    with pytest.raises(deploy.DeployError, match="stopped at: scp"):
        deploy.deploy_server("h", tmp_path / "b.tar.gz", "abc", shell, workdir=tmp_path)
    assert [c[0][0] for c in shell.commands] == ["git", "scp"]


def test_deploy_needs_a_host_a_bundle_and_a_clean_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEPLOY_HOST", raising=False)
    with pytest.raises(deploy.DeployError, match="DEPLOY_HOST is not set"):
        deploy.setting("DEPLOY_HOST", None)
    with pytest.raises(deploy.DeployError, match="make server-bundle"):
        deploy.latest_bundle(tmp_path)
    with pytest.raises(deploy.DeployError, match="commit your changes"):
        deploy.clean_version(lambda cmd: " M app.py\n" if "status" in cmd else "abc")
    assert deploy.clean_version(lambda cmd: "" if "status" in cmd else "abc1234\n") == "abc1234"
    assert deploy.main(["server"]) == 1


def test_deploy_check_reads_the_health_page() -> None:
    health = (
        b'{"ok": true, "version": "abc1234", "database": "postgres", "schema_version": 11,'
        b' "auth": "supabase", "watcher": "on"}'
    )
    asked: list[str] = []

    def fetch(url: str) -> bytes:
        asked.append(url)
        return health

    words = deploy.deploy_check("campus-safety.example.org", fetch)
    assert asked == ["https://campus-safety.example.org/api/health"]
    assert words == (
        "ok: version abc1234, database postgres (schema 11), sign-in supabase, watcher on"
    )
    with pytest.raises(deploy.DeployError, match="did not say ok"):
        deploy.deploy_check("x.example.org", lambda _: b'{"ok": false}')

    def down(_: str) -> bytes:
        raise OSError("refused")

    with pytest.raises(deploy.DeployError, match="no answer"):
        deploy.deploy_check("x.example.org", down)


DOTENV = {
    "DEMO_DATABASE_URL": "postgresql://made:up-pass@db.example.test:5432/postgres",
    "SUPABASE_URL": "https://made-up.supabase.test",
    "SUPABASE_SERVICE_ROLE_KEY": "made-up-service-key",
    "GEMINI_API_KEY": "made-up-model-key",  # not on the list: never sent
    "SMTP_PASSWORD": 'made "up" pass',
}


def test_only_listed_names_go_to_the_vm_and_values_are_never_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    text, names, left_out = deploy.env_file(DOTENV, "https://console.example.org")
    assert names[:4] == ["AUTH_MODE", "SIGNUP_MODE", "PUSH_MODE", "DEMO_ORIGINS"]
    assert "GEMINI_API_KEY" not in text and "made-up-model-key" not in text
    assert 'SMTP_PASSWORD="made \\"up\\" pass"\n' in text
    assert "EXPO_ACCESS_TOKEN" in left_out
    shell = FakeShell()
    deploy.deploy_secrets("campus@203.0.113.7", text, shell)
    ((command, stdin),) = shell.commands
    assert "made-up-service-key" not in " ".join(command)  # values only through stdin
    assert stdin is not None and b"made-up-service-key" in stdin
    assert "install -m 600 -o root -g root /dev/stdin /etc/campus-safety/env" in command[-1]
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in DOTENV.items()))
    monkeypatch.setattr(deploy, "ROOT", tmp_path)
    monkeypatch.setattr(deploy, "run", FakeShell())
    monkeypatch.setenv("DEPLOY_HOST", "campus@203.0.113.7")
    monkeypatch.setenv("HOSTED_ORIGINS", "https://console.example.org")
    assert deploy.main(["secrets"]) == 0
    printed = capsys.readouterr().out
    assert "SUPABASE_SERVICE_ROLE_KEY" in printed
    assert all(v not in printed for v in DOTENV.values())


def test_secrets_need_the_database_and_supabase() -> None:
    with pytest.raises(deploy.DeployError, match="set DEMO_DATABASE_URL, SUPABASE_URL"):
        deploy.env_file({}, "https://console.example.org")


def test_off_and_on_only_stop_and_start_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    shell = FakeShell()
    deploy.switch("campus@203.0.113.7", "off", shell)
    deploy.switch("campus@203.0.113.7", "on", shell)
    (off, _), (on, _) = shell.commands
    assert off[:2] == ["ssh", "campus@203.0.113.7"] and "disable --now campus-safety" in off[2]
    assert "enable --now campus-safety" in on[2]
    for command in (off[2], on[2]):
        assert not any(word in command for word in ("rm ", "drop", "delete", "terminate"))
    monkeypatch.delenv("DEPLOY_HOST", raising=False)
    assert deploy.main(["off"]) == 1  # no host: nothing is run
    with pytest.raises(deploy.DeployError, match="could not switch the server on"):
        deploy.switch("h", "on", FakeShell(fail_at="ssh"))


def test_the_people_lists_are_found_when_present(tmp_path: Path) -> None:
    assert deploy.local_lists(tmp_path) == []
    (tmp_path / "pilot_invites.yaml").write_text("emails: []\n")
    assert [p.name for p in deploy.local_lists(tmp_path)] == ["pilot_invites.yaml"]
