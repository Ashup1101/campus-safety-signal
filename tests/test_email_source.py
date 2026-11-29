"""The inbox source with a fake IMAP client: baseline, relay, mark seen, count rejections."""

import asyncio
import imaplib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from campus_safety import fetch
from campus_safety.official import email_source
from campus_safety.official.common import MissingSecretError

RAW = (Path(__file__).parent / "fixtures" / "official" / "alert.eml").read_bytes()
NOON = datetime(2026, 3, 3, 17, tzinfo=UTC)
MAIL_VAR = "ESU_MAIL_PASSWORD"
MAILBOX: dict[str, Any] = {
    "host": "imap.example.org",
    "username": "alerts-reader",
    "password_env": MAIL_VAR,
    "allowed_senders": ["notify@alerts.example.edu"],
    "trusted_results_host": "mx.example.edu",
}


def mail(n: int, spoofed: bool = False) -> bytes:
    raw = RAW.replace(b"esu-mail-0042", f"esu-mail-{n}".encode())
    return raw.replace(b"<notify@", b"<notify@evil.") if spoofed else raw


class FakeImap:
    def __init__(self) -> None:
        self.messages: dict[str, bytes] = {}
        self.seen: set[str] = set()
        self.marks: list[list[str]] = []

    def unseen(self) -> list[tuple[str, bytes]]:
        return [(uid, raw) for uid, raw in self.messages.items() if uid not in self.seen]

    def mark_seen(self, uids: Sequence[str]) -> None:
        self.marks.append(list(uids))
        self.seen.update(uids)


def source(client: FakeImap) -> email_source.EmailSource:
    return email_source.EmailSource(
        "esu_mail",
        **MAILBOX,
        client=client,
        now=lambda: NOON,
    )


def test_baseline_relay_then_mark_seen() -> None:
    imap = FakeImap()
    imap.messages = {"1": mail(1), "2": mail(2, spoofed=True)}
    inbox = source(imap)
    assert asyncio.run(inbox.poll()) == []  # existing mail is the baseline
    assert imap.seen == {"1", "2"} and not inbox.rejected  # baseline spoofs are not counted
    imap.messages.update({"3": mail(3), "4": mail(4, spoofed=True)})
    (alert,) = asyncio.run(inbox.poll())
    assert (alert.source, alert.kind, alert.external_id) == (
        "esu_mail",
        "email",
        "esu-mail-3@alerts.example.edu",
    )
    assert alert.text.startswith("ESU Alert: Made-up fire alarm") and not alert.test_only
    assert imap.seen == {"1", "2", "3", "4"}
    assert inbox.rejected == {"sender": 1}
    assert asyncio.run(inbox.poll()) == []  # nothing unseen left
    assert inbox.health.last_changed == NOON


def test_a_mailbox_without_its_password_reports_missing_secret() -> None:
    inbox = email_source.EmailSource(
        "esu_mail",
        **MAILBOX,
        env={},
    )
    with pytest.raises(MissingSecretError, match="ESU_MAIL_PASSWORD"):
        asyncio.run(inbox.poll())


def test_the_real_client_is_imap_over_tls(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[tuple[object, ...]] = []

    class NoNetwork:
        def __init__(self, host: str, port: int, **kwargs: object) -> None:
            opened.append((host, port, kwargs.get("ssl_context") is not None))
            raise OSError("no network in tests")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", NoNetwork)
    inbox = email_source.EmailSource(
        "esu_mail",
        **MAILBOX,
        env={MAIL_VAR: "made-up"},
    )
    with pytest.raises(fetch.FetchError):
        asyncio.run(inbox.poll())
    assert opened == [("imap.example.org", 993, True)]
