"""A paused or unreachable Postgres at start-up: a few retries, then plain words (no URL, no driver
text). Fakes only: no database is contacted."""

from typing import Any

import psycopg
import pytest

from demo_server import migrate
from demo_server.store import (
    CONNECT_WAITS,
    DATABASE_UNAVAILABLE,
    DATABASE_URL_UNREADABLE,
    DatabaseUnavailableError,
    Store,
)

URL = "postgresql://demo:made-up-password@db.example.org:5432/postgres"


class FakeConn:
    def __enter__(self) -> "FakeConn":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def test_unreachable_database_retries_then_says_so_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    def refuse(url: str) -> Any:
        raise psycopg.OperationalError(f"connection to {url} failed: password authentication")

    with pytest.raises(DatabaseUnavailableError) as caught:
        Store._check_schema(URL, sleep=waits.append, connect=refuse)
    assert waits == list(CONNECT_WAITS)
    message = str(caught.value)
    assert message == DATABASE_UNAVAILABLE
    assert "made-up-password" not in message and "db.example.org" not in message


def test_a_database_that_wakes_up_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    tries = iter([psycopg.OperationalError("down"), psycopg.OperationalError("down"), None])

    def wakes(url: str) -> Any:
        error = next(tries)
        if error is not None:
            raise error
        return FakeConn()

    monkeypatch.setattr(migrate, "current_version", lambda conn: migrate.newest_version())
    Store._check_schema(URL, sleep=waits.append, connect=wakes)
    assert waits == [1, 2]


def test_cli_prints_the_plain_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from demo_server import app, cli

    def unavailable(*_: object, **__: object) -> Any:
        raise DatabaseUnavailableError(DATABASE_UNAVAILABLE)

    monkeypatch.setattr(app, "create_app", unavailable)
    assert cli.main(["serve"]) == 1
    assert capsys.readouterr().out.strip() == DATABASE_UNAVAILABLE


def test_a_malformed_url_is_refused_without_quoting_any_of_it() -> None:
    """psycopg quotes the bad part of the URL, which can be the password: never pass it on."""
    malformed = "postgresql://demo:made%up%%secret@db.example.org:5432/postgres"
    with pytest.raises(DatabaseUnavailableError) as caught:
        Store._check_schema(malformed, sleep=lambda _: None)
    assert str(caught.value) == DATABASE_URL_UNREADABLE
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert "secret" not in str(caught.value) and "db.example.org" not in str(caught.value)
