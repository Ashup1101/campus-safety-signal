"""Nightly backup (v23 Task 16): deploy/db-backup.sh dumps the app tables, keeps 14, and a dump
restores into an empty database. Embedded Postgres and its own pg_dump, never the owner's."""

import os
import shutil
import subprocess
from pathlib import Path

import psycopg
import pytest

from demo_server import migrate

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "deploy" / "db-backup.sh"


def tool(name: str) -> Path:
    import pgserver

    found = Path(pgserver.__file__).parent / "pginstall" / "bin" / name
    if not found.is_file():
        pytest.skip(f"{name} is not bundled with the embedded Postgres here")
    return found


def test_the_script_is_valid_bash() -> None:
    bash = shutil.which("bash")
    assert bash
    assert subprocess.run([bash, "-n", str(SCRIPT)], check=False).returncode == 0  # noqa: S603


def test_a_backup_keeps_14_and_restores_into_an_empty_database(tmp_path: Path, pg_url: str) -> None:
    migrate.migrate(pg_url)
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(
            "insert into accounts (id, role, display_name, is_test) values"
            " ('student_made_up', 'student', 'Made Up', 1)"
        )
    backups = tmp_path / "backups"
    backups.mkdir()
    for day in range(1, 16):  # 15 older dumps: the oldest two go once a new one is made
        (backups / f"db-2026-11-{day:02d}T083000Z.dump").write_bytes(b"old")
    env_file = tmp_path / "env"
    env_file.write_text(f'DEMO_DATABASE_URL="{pg_url}"\n')
    bash = shutil.which("bash")
    assert bash
    run = subprocess.run(  # noqa: S603  (our own script, against the embedded database)
        [bash, str(SCRIPT)],
        env={
            **os.environ,
            "ENV_FILE": str(env_file),
            "BACKUP_DIR": str(backups),
            "PG_DUMP": str(tool("pg_dump")),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr[-400:]
    assert run.stdout.strip() == "backup ok: 14 kept" and pg_url not in run.stdout + run.stderr
    kept = sorted(p.name for p in backups.glob("db-*.dump"))
    assert len(kept) == 14 and "db-2026-11-01T083000Z.dump" not in kept
    newest = backups / kept[-1]
    assert oct(newest.stat().st_mode & 0o777) == "0o600"

    restored = pg_url.replace("/t_", "/r_", 1)
    name = restored.split("/")[-1].split("?")[0]
    admin = pg_url.split("/t_")[0] + "/postgres?" + pg_url.split("?", 1)[1]
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f"create database {name}")
    try:
        with psycopg.connect(restored, autocommit=True) as conn:
            conn.execute("drop schema public cascade")  # the dump brings its own (runbook step)
        done = subprocess.run(  # noqa: S603
            [str(tool("pg_restore")), "--no-owner", "--dbname", restored, str(newest)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr[-400:]
        with psycopg.connect(restored) as conn:
            row = conn.execute("select display_name from accounts where id = 'student_made_up'")
            assert row.fetchone() == ("Made Up",)
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(f"drop database if exists {name} with (force)")
