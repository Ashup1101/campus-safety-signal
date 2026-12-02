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


def test_the_vm_files_render_with_sample_values(tmp_path: Path) -> None:
    written = {p.name: p.read_text() for p in deploy.render_vm(VALUES, tmp_path)}
    assert set(written) == {"setup.sh", "campus-safety.service", "Caddyfile"}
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
